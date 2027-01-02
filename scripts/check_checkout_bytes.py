#!/usr/bin/env python3
"""The checkout keeps the bytes the commit holds, on every platform.

`.gitattributes` carries `* -text`, so git does not rewrite line endings on checkout and a byte
comparison between a file and a blob is a content comparison everywhere. This guard keeps that
decision true: it refuses a `.gitattributes` that no longer says so, and refuses a tracked text file
that carries a CRLF.

Two guards here had already grown a normalising helper for the Windows shape - check_live compares
content rather than bytes, and check_worktree_matches_index normalises both sides. Both are correct and
both can be forgotten by the next guard someone writes; pinning the bytes is one decision in one file.

A file is text when its first 8 KB hold no NUL and it decodes as UTF-8. Anything else is compared as it
will be downloaded and is never inspected for line endings, because normalising a binary is a false
pass and worse than the false red this exists to remove.

It reads git when git can answer and walks the tree otherwise: the mutation harness copies the
repository without a `.git`, and a guard that exited 3 there would look red on an unmodified copy.
"""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPECTED = "* -text"
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".pytest_cache"}


def tracked(root: str = None) -> list:
    root = root or ROOT
    """Every file the repository carries, or every file in the tree when there is no repository."""
    result = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, text=True)
    if result.returncode == 0 and result.stdout:
        return sorted(p for p in result.stdout.split("\0") if p)
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            found.append(os.path.relpath(os.path.join(dirpath, name), root))
    return sorted(found)


def is_text(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            head = fh.read(8192)
            rest = fh.read()
    except OSError:
        return False
    if b"\0" in head:
        return False
    try:
        (head + rest).decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def problems(root: str = None) -> list:
    root = root or ROOT
    found = []
    attributes = os.path.join(root, ".gitattributes")
    try:
        with open(attributes, encoding="utf-8") as fh:
            lines = [line.strip() for line in fh]
    except OSError:
        lines = []
    if EXPECTED not in lines:
        found.append(".gitattributes does not carry `%s`, so a checkout may rewrite line endings and "
                     "every byte comparison in this repository is comparing what the platform wrote "
                     "rather than what the commit holds" % EXPECTED)
    crlf = []
    for rel in tracked(root):
        path = os.path.join(root, rel)
        if not os.path.isfile(path) or not is_text(path):
            continue
        try:
            with open(path, "rb") as fh:
                if b"\r\n" in fh.read():
                    crlf.append(rel)
        except OSError:
            continue
    for rel in crlf[:10]:
        found.append("%s carries a CRLF, so this checkout is not the commit's bytes" % rel)
    if len(crlf) > 10:
        found.append("and %d more file(s) carrying a CRLF" % (len(crlf) - 10))
    return found


def main() -> int:
    found = problems()
    if found:
        for line in found:
            print("FAIL %s" % line)
        return 1
    print("ok   %d tracked file(s): `.gitattributes` pins `%s` and no text file carries a CRLF"
          % (len(tracked()), EXPECTED))
    return 0


if __name__ == "__main__":
    sys.exit(main())
