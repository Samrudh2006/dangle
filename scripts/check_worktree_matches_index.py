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
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys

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


def worktree_blob(path: str) -> str:
    full = os.path.join(ROOT, path)
    with open(full, "rb") as fh:
        data = fh.read()
    header = b"blob %d\0" % len(data)
    return hashlib.sha1(header + data).hexdigest()


def main() -> int:
    blobs = index_blobs()
    # A file git reports as modified is expected to differ: that is the normal state
    # between an edit and the commit. The lie this guard looks for is the opposite - a
    # file git calls clean whose bytes are not the blob it holds.
    changed = git_calls_changed()
    missing = []
    differ = []
    for path, blob in blobs.items():
        if path in changed:
            continue
        try:
            if worktree_blob(path) != blob:
                differ.append(path)
        except OSError:
            # A tracked file missing from the worktree is a deletion, which git reports
            # itself; it is not this guard's finding.
            missing.append(path)
    if differ:
        print("FAIL git calls these files clean but their content is not the blob in the index:")
        for path in differ[:20]:
            print("     %s" % path)
        print("     the stat cache skipped them; run git update-index --refresh and commit again")
        return 1
    print("%d tracked files hashed; every one git calls clean is the blob in the index"
          % (len(blobs) - len(missing) - len(changed & set(blobs))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
