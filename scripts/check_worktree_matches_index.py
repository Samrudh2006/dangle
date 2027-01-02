#!/usr/bin/env python3
"""Git says these files are clean. Are they the files git would commit?

On 2026-12-28 a lane edited a guard and committed with `git add -A`. Git answered
"unmodified" from its stat cache - the index already held that path with the same size,
ctime and mtime - so it never re-hashed the file and the edit was not in the commit. The
commit message described a change the pushed commit did not contain, and nothing in the
working tree could show it, because the working tree was correct.

This guard hashes every tracked file itself and compares it with the blob the index holds.
A file git calls clean whose bytes hash differently is a FAIL: the next `git add` would
either pick it up (a commit that says more than its message) or miss it (a commit that
says less), and this guard is what makes that visible before the commit instead of after
the push.

It needs a git worktree and reads nothing else; it makes no network calls.

Line endings are normalised before hashing, on both sides. A Windows checkout with
core.autocrlf writes CRLF for blobs that hold LF, git is right to call those files clean,
and a raw byte comparison called two CSVs an edit on a windows-latest job that had done
nothing wrong (found by chainfish on 2026-12-28). The cost of the normalisation is exact
and worth stating: a change to line endings alone is not caught by this guard, a change to
content is.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def index_blobs() -> dict:
    """path -> blob sha, as the index holds it."""
    result = subprocess.run(["git", "-C", ROOT, "ls-files", "-s", "-z"],
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit("not a git worktree: %s" % result.stderr.strip())
    blobs = {}
    for record in result.stdout.split("\0"):
        if not record:
            continue
        meta, path = record.split("\t", 1)
        blobs[path] = meta.split()[1]
    return blobs


def git_calls_changed() -> set:
    """The paths git itself reports as modified or staged, which are meant to differ."""
    result = subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "-z"],
                            capture_output=True, text=True)
    changed = set()
    for record in result.stdout.split("\0"):
        if len(record) > 3:
            changed.add(record[3:])
    return changed


def normalise(data: bytes) -> bytes:
    """CRLF to LF, so a Windows checkout is not read as an edit."""
    return data.replace(b"\r\n", b"\n")


def blob_sha(data: bytes) -> str:
    header = b"blob %d\0" % len(data)
    return hashlib.sha1(header + data).hexdigest()


def worktree_blob(path: str) -> str:
    with open(os.path.join(ROOT, path), "rb") as fh:
        return blob_sha(normalise(fh.read()))


# What git says when the object store itself is short, rather than a file being changed. These strings
# come from git, not from this repository: a truncated loose object, a pack that is not a pack, a
# decompressor that cannot finish. From pramana, 2026-12-30: a README guard printed "does not resolve"
# when the real cause was an object that would not inflate, and the wrong message sent the reader looking
# for a missing file while the fault was a short object on disk.
CORRUPT_OBJECT_MARKERS = ("corrupt", "inflate", "unable to unpack", "not a GIT packfile",
                          "bad object", "invalid object", "loose object", "packfile")


def corrupt_object_line(stderr: str) -> str:
    """The first line of git's stderr that names a corrupt object, or "" when there is none."""
    for line in (stderr or "").splitlines():
        low = line.lower()
        if any(marker.lower() in low for marker in CORRUPT_OBJECT_MARKERS):
            return line.strip()
    return ""


def index_blobs_normalised(shas) -> dict:
    """sha -> normalised blob sha, fetched in one batch (bytes: blobs can be binary)."""
    shas = [s for s in shas if s]
    if not shas:
        return {}
    corrupt = ""
    for attempt in (1, 2):
        result = subprocess.run(["git", "-C", ROOT, "cat-file", "--batch"],
                                input=("\n".join(shas) + "\n").encode(),
                                capture_output=True)
        corrupt = corrupt_object_line(result.stderr.decode("utf-8", "replace"))
        if not corrupt:
            break
        if attempt == 1:
            # git rewrites a pack while it fetches, and a read that lands in the middle of that
            # reports a file that is not a packfile at all. On 2026-12-30 a land died on exactly
            # that while its own fetch was rewriting the pack, and the message told the reader to
            # suspect the object store. Read it again before calling the store corrupt: the first
            # read is not a verdict, the second one is.
            time.sleep(2.0)
    if corrupt:
        raise CorruptObject(corrupt + " (read twice, two seconds apart)")
    out = result.stdout
    mapping = {}
    pos = 0
    for sha in shas:
        end = out.index(b"\n", pos)
        header = out[pos:end].split()
        if len(header) < 3 or header[1] == b"missing":
            pos = end + 1
            continue
        size = int(header[2])
        body = out[end + 1:end + 1 + size]
        mapping[sha] = blob_sha(normalise(body))
        pos = end + 1 + size + 1
    return mapping


class CorruptObject(Exception):
    """A git object on disk could not be read: a different fault from a file that changed."""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true",
                    help="kept for the scripts that call it; every mode now compares every "
                         "tracked file, because the split this flag used to make was the defect")
    args = ap.parse_args(argv)
    blobs = index_blobs()
    # Every tracked path is compared, including the ones git reports as modified. This guard used
    # to skip those, on the reasoning that a file git is complaining about is visible and therefore
    # not its business. That reasoning is wrong for the state it runs in: the build record is
    # generated from the worktree and the commit carries the index, so a worktree edit at landing
    # time produces a record describing bytes the commit does not contain. Measured 2027-01-02: an
    # edit git reports left this guard green, which is the hazard it exists for.
    changed = git_calls_changed()
    missing = []
    differ = []
    suspects = {}
    for path, blob in blobs.items():
        try:
            here = worktree_blob(path)
            if here != blob:
                suspects[path] = blob
        except OSError:
            # A tracked file missing from the worktree is a deletion, which git reports
            # itself; it is not this guard's finding.
            missing.append(path)
    if suspects:
        # A raw mismatch can be a line-ending checkout rather than an edit, so compare
        # the normalised blob before calling it a lie.
        try:
            normalised = index_blobs_normalised(set(suspects.values()))
        except CorruptObject as exc:
            print("FAIL a git object on disk is corrupt or short: %s" % exc)
            print("     this is not a changed file and not a missing one - the object store cannot be "
                  "read. Re-run git fetch origin, which rewrites the object, then run this again. Do "
                  "not reset, re-clone over the worktree, or prune: none of those is needed for a "
                  "short object, and a prune is irreversible.")
            return 1
        for path, blob in suspects.items():
            if normalised.get(blob) != worktree_blob(path):
                differ.append(path)
    if differ:
        reported = sorted(set(differ) & changed)
        if reported:
            print("FAIL the worktree differs from the index at %d path(s); this guard runs on a "
                  "clean tree at landing time" % len(reported))
            for path in reported[:20]:
                print("     %s (git reports it modified; the index still holds the old bytes)"
                      % path)
            print("     to satisfy it: commit the edit (git add <path> and commit), or revert it "
                  "(git checkout -- <path>), then run this again. A landing needs the worktree "
                  "and the index to be the same bytes.", file=sys.stderr)
        hidden = sorted(set(differ) - changed)
        if hidden:
            print("FAIL git calls these files clean but their content is not the blob in the index:")
            for path in hidden[:20]:
                print("     %s" % path)
            print("     the stat cache skipped them; run git update-index --refresh and commit again",
                  file=sys.stderr)
        return 1
    if missing:
        # A path the index lists and the worktree does not is a file that cannot be read, so the
        # population does not balance: the commit would delete it and nothing here verified that
        # is what was meant. This used to pass, which made "could not read" read as "fine".
        print("FAIL %d path(s) are in the index and not in the worktree: %s - a commit now would "
              "delete them" % (len(missing), ", ".join(missing[:10])))
        return 1
    print("%d tracked files hashed; every one is the blob in the index" % len(blobs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
