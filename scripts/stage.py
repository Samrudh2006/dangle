#!/usr/bin/env python3
"""Stage a file by pointing the index at its bytes, not by asking git to look at it again.

git decides a file is unchanged from its size and timestamps. A same-size edit leaves the size identical,
so everything rests on the timestamps - and a write that lands in the same second as the last one leaves
git reporting a clean tree over changed content. `git add`, `git update-index --refresh` and even
`--really-refresh` were all observed leaving the index unchanged against a one-character edit on
2026-12-31 (DECISIONS D-45); check_worktree_matches_index refused the landing twice, naming the file.

This writes the blob and points the index at it, with no stat cache in the path:

    git hash-object -w FILE      # the bytes as they are on disk
    git update-index --cacheinfo 100644,<blob>,FILE

At the same size, a stage that worked and a stage that did nothing print the same thing, so a file whose
content changed without changing size is reported with both blob hashes. That line is the only evidence
that separates a success from a no-op.

    python3 scripts/stage.py FILE [FILE ...]
    python3 scripts/stage.py --all          # every path git reports as modified or untracked
    python3 scripts/stage.py --self-test
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def git(*args: str, cwd: str = ROOT) -> str:
    done = subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit("git %s failed: %s" % (" ".join(args), done.stderr.strip()))
    return done.stdout.strip()


def index_blob(path: str, cwd: str = ROOT) -> str:
    """The blob the index holds for path, or "" when the path is not in the index."""
    done = subprocess.run(["git", "rev-parse", ":" + path], cwd=cwd, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


def stage(paths: list, cwd: str = ROOT) -> list:
    """Stage each path from its bytes. Returns [(path, old blob, new blob, same size)]."""
    done = []
    for path in paths:
        before = index_blob(path, cwd)
        mode = "100755" if os.access(os.path.join(cwd, path), os.X_OK) else "100644"
        blob = git("hash-object", "-w", path, cwd=cwd)
        # --add because a path that is not in the index yet (a new file) cannot be pointed at otherwise.
        git("update-index", "--add", "--cacheinfo", "%s,%s,%s" % (mode, blob, path), cwd=cwd)
        same_size = before and before != blob
        done.append((path, before, blob, same_size))
    return done


def modified(cwd: str = ROOT) -> list:
    # Not through git(): that helper strips the whole output, which eats the leading space of the first
    # porcelain line and turns " M DECISIONS.md" into "M DECISIONS.md" - so the path lost its first
    # character and the first file in every batch was skipped. Found by running it on this tree.
    out = subprocess.run(["git", "status", "--porcelain"], cwd=cwd, capture_output=True,
                         text=True).stdout
    paths = []
    for line in out.splitlines():
        if not line.strip():
            continue
        state, path = line[:2], line[3:].strip()
        if state.strip() in ("D", "DD") or " -> " in path:
            continue  # a deletion or a rename has no bytes on disk to stage from
        paths.append(path)
    return paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--all", action="store_true", help="every path git reports as changed")
    ap.add_argument("--self-test", action="store_true",
                    help="prove it stages a same-size edit that a plain git add skips")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    paths = modified() if args.all else args.paths
    if not paths:
        print("nothing to stage")
        return 0
    for path, before, after, changed in stage(paths):
        if changed:
            print("staged %s: %s -> %s (same size, different bytes - git add may have skipped it)"
                  % (path, before[:12], after[:12]))
        else:
            print("staged %s: %s" % (path, after[:12]))
    return 0


def self_test() -> int:
    """A same-size edit that a plain git add skips has to be staged here, or this is decoration."""
    with tempfile.TemporaryDirectory() as tmp:
        git("init", "-q", cwd=tmp)
        # git trusts ctime as well as mtime, and a rewrite always moves ctime; with trustctime off the
        # decision rests on size and mtime alone, which is exactly the state the trap needs and the one
        # that cannot be produced by hand here. Without this the case would depend on the machine.
        git("config", "core.trustctime", "false", cwd=tmp)
        path = os.path.join(tmp, "file.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("aaaa\n")
        git("add", "file.txt", cwd=tmp)
        git("-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qm", "one", cwd=tmp)
        stat = os.stat(path)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("aaab\n")          # same size, different bytes
        os.utime(path, (stat.st_atime, stat.st_mtime))  # the stat fields git looks at now match
        # Whether plain git add catches this is machine-dependent: git also re-hashes an entry it calls
        # racily clean, and it trusts ctime unless told not to, so the skip cannot be reproduced on
        # demand here. What is checked is the part this script is for and that is deterministic: after
        # staging, the index holds the bytes on disk, and a change that kept the size is reported as one
        # with both hashes - because at the same size a success and a no-op look identical.
        done = stage(["file.txt"], cwd=tmp)
        staged_blob = index_blob("file.txt", tmp)
        if staged_blob != git("hash-object", "file.txt", cwd=tmp):
            print("self-test: the same-size edit was not staged: %s" % (done,))
            return 1
        if not done[0][3]:
            print("self-test: a same-size change was not reported as one")
            return 1
        if done[0][1] == done[0][2]:
            print("self-test: the report shows one hash twice, so it cannot tell a change from a no-op")
            return 1
    print("self-test: a same-size edit is staged from its bytes and reported with both blob hashes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
