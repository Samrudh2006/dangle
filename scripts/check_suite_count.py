#!/usr/bin/env python3
"""The suite's size at this tree, against the suite's size at the commit before it.

On 2026-12-31 another lane wrote a new test file with a shell redirect over a path that already existed,
and thirteen tests of a boundary disappeared. Nothing failed. The suite ran, the count guard ran, and both
agreed with the tree, because the tree was self-consistent. The number the count was compared against was
one somebody had worked out in their head, so the gap of thirteen read as a gap of three.

So the count is taken per file at HEAD~1 and at the working tree, and a file that loses tests has to say
why in the same landing: bench/data/suite-count-reasons.json maps the file to the reason. A reason for a
file that is not losing tests is a claim with nothing behind it and fails as well, so the record cannot
rot into a list of excuses.

What this counts is test definitions, read from the source, not the number the runner reports: the runner
is the sweep's own count and it is compared to itself. This one answers a different question - did a file
that had tests still have them - and it answers it against the previous commit rather than against a
number anybody remembered.

    python3 scripts/check_suite_count.py
    python3 scripts/check_suite_count.py --rev HEAD~3
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REASONS = "bench/data/suite-count-reasons.json"


class Undecidable(Exception):
    """The question could not be asked: there is no previous commit to compare against."""


def git(root, *args):
    return subprocess.run(["git"] + list(args), cwd=root, capture_output=True, text=True)


def count_source(text):
    """Test definitions in one file, or None when the file does not parse."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    return sum(1 for node in ast.walk(tree)
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
               and node.name.startswith("test_"))


def at_rev(root, rev):
    """({path: count}, "") for the test files at a commit, read out of git."""
    listing = git(root, "ls-tree", "-r", "--name-only", rev, "--", "tests")
    if listing.returncode != 0:
        return None, (listing.stderr.strip() or "git could not read %s" % rev)
    counts = {}
    for path in listing.stdout.splitlines():
        if not path.endswith(".py"):
            continue
        blob = git(root, "show", "%s:%s" % (rev, path))
        if blob.returncode != 0:
            return None, "git could not read %s:%s" % (rev, path)
        counts[path] = count_source(blob.stdout) or 0
    return counts, ""


def at_worktree(root):
    """({path: count or None}, [paths that do not parse]) for the test files on disk."""
    counts, broken = {}, []
    tests = os.path.join(root, "tests")
    for name in sorted(os.listdir(tests)):
        if not name.endswith(".py"):
            continue
        path = "tests/" + name
        with open(os.path.join(tests, name), encoding="utf-8") as fh:
            counted = count_source(fh.read())
        if counted is None:
            broken.append(path)
            counted = 0
        counts[path] = counted
    return counts, broken


def load_reasons(root):
    path = os.path.join(root, REASONS)
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict):
        return {}
    return {str(key): str(value) for key, value in doc.items()}


def compare(root, rev="HEAD~1"):
    """(problems, deltas, before_total, after_total). Raises Undecidable with no history."""
    before, why = at_rev(root, rev)
    if before is None:
        raise Undecidable(why)
    after, broken = at_worktree(root)
    reasons = load_reasons(root)
    problems = ["%s does not parse, so its tests cannot be counted" % path for path in broken]
    deltas = []
    for path in sorted(set(before) | set(after)):
        delta = after.get(path, 0) - before.get(path, 0)
        if delta:
            deltas.append((path, delta))
    lost = {path: -delta for path, delta in deltas if delta < 0}
    for path, count in sorted(lost.items()):
        if path not in reasons:
            problems.append("%s lost %d test definition(s) since %s and no reason is recorded: name "
                            "it in %s, or put the tests back" % (path, count, rev, REASONS))
    for path in sorted(reasons):
        if path not in lost:
            problems.append("%s has a reason recorded in %s and is not losing tests at this commit, "
                            "so the note is a claim with nothing behind it" % (path, REASONS))
    return problems, deltas, sum(before.values()), sum(after.values())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rev", default="HEAD~1", help="the commit to compare against (default HEAD~1)")
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    try:
        problems, deltas, before, after = compare(args.root, args.rev)
    except Undecidable as exc:
        print("cannot decide: %s" % exc)
        return 3
    if problems:
        for line in problems:
            print("FAIL " + line)
        return 1
    moved = ", ".join("%s %+d" % (path, delta) for path, delta in sorted(deltas)) or "no file changed"
    print("%d test definitions at this tree against %d at %s: %s"
          % (after, before, args.rev, moved))
    return 0


if __name__ == "__main__":
    sys.exit(main())
