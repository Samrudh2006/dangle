"""No test writes into the repository it runs in.

A test that edits a tracked file has to put it back byte-exactly, and on Windows open(..., "w") does
not: it turns every LF into a CRLF, so the restore is not a restore. chainfish's Windows leg went red
on exactly that - its suite finished at 06:41:43.22 and the checkout-bytes guard failed at
06:41:43.95, because the suite left the tree wrong and the guard was the first thing to look.

This repository's answer is structural rather than a careful restore: no test writes into the
repository at all. Every mutation case builds its own repository in a temporary directory, passes
broken data in process, or reads the real files and never writes them. This case keeps that true by
reading the test sources for a write opened against a path built from ROOT.

Measured 2026-12-31 before writing it: the full suite (458 tests) leaves `git status` clean and
check_worktree_matches_index says every tracked file is still the blob in the index.

What this proves: no test source opens a ROOT-relative path for writing. What it does not prove: that
nothing writes by another route - a helper that takes a path and writes it, called with a ROOT path,
would pass here. The empirical check is the one that settles it, and it is in the docstring.
"""
from __future__ import annotations

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "tests")

# open(os.path.join(ROOT, ...), "w") and its siblings. Reading the sources is crude, and it is the
# check that would have caught chainfish's case before the Windows leg did.
# The mode has to belong to the same open() call: an earlier version of this pattern used a greedy
# gap and flagged a read whose line happened to be followed by a write somewhere else in the file.
WRITE_AT_ROOT = re.compile(
    r"open\(\s*os\.path\.join\(\s*ROOT\s*,[^)]*\)\s*,\s*[\"'](w|a|wb|ab)[\"']")


class TestsDoNotWriteTheTree(unittest.TestCase):
    def test_no_test_opens_a_repository_path_for_writing(self):
        offenders = []
        for name in sorted(os.listdir(TESTS)):
            if not name.endswith(".py"):
                continue
            if name == os.path.basename(__file__):
                # This file has to contain the pattern it looks for, including an example of a write,
                # so it cannot also be scanned by it. Named rather than pattern-shaped: a skip that
                # matches a family of files would hide the next one.
                continue
            with open(os.path.join(TESTS, name), encoding="utf-8") as fh:
                source = fh.read()
            for match in WRITE_AT_ROOT.finditer(source):
                offenders.append("%s: %s" % (name, match.group(0)[:60].replace("\n", " ")))
        self.assertEqual(offenders, [],
                         "these tests write into the repository, and a text-mode write on Windows "
                         "does not restore the file it edited")

    def test_the_scan_can_find_something(self):
        # A scan that matches nothing is indistinguishable from a scan whose pattern is wrong.
        self.assertTrue(WRITE_AT_ROOT.search('open(os.path.join(ROOT, "README.md"), "w")'))
        self.assertFalse(WRITE_AT_ROOT.search('open(os.path.join(ROOT, "README.md"), "r")'))


if __name__ == "__main__":
    unittest.main()
