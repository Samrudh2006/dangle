"""The defaults guard refuses a path bound at definition time, and leaves a sentinel alone.

A default is evaluated once, when the function is defined, so `def check(directory=TESTS)` can only
ever read the directory that existed at import: its case can assert that the repository passes and
nothing else. That is the untestable-guard shape the shared lane found in check_test_temp_root on
2027-01-02, and the cases here hand the guard both shapes - a real path default, which must be
refused, and a string sentinel, which must not be.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from temp_root import mkcase  # noqa: E402

import check_guard_defaults  # noqa: E402


class GuardDefaults(unittest.TestCase):
    def setUp(self):
        self.dir = mkcase()

    def write(self, name, body):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
        return path

    def test_a_path_default_is_refused(self):
        self.write("check_probe.py", "import os\nTESTS = os.path.join('/', 'tmp')\n"
                                     "def check(directory: str = TESTS) -> list:\n    return []\n")
        found = check_guard_defaults.problems(self.dir)
        self.assertEqual(len(found), 1, found)
        self.assertIn("check_probe.py", found[0])
        self.assertIn("directory=TESTS", found[0])

    def test_a_sentinel_default_is_not_a_path(self):
        """WORKTREE = "WORKTREE" binds nothing; flagging it would be the guard inventing a fault."""
        self.write("check_probe.py", 'WORKTREE = "WORKTREE"\n'
                                     'def check(ref: str = WORKTREE):\n    return ref\n')
        self.assertEqual(check_guard_defaults.problems(self.dir), [])

    def test_a_none_default_passes(self):
        self.write("check_probe.py", "TESTS = '/tmp'\n"
                                     "def check(directory: str = None):\n"
                                     "    return directory or TESTS\n")
        self.assertEqual(check_guard_defaults.problems(self.dir), [])

    def test_the_repositorys_guards_pass(self):
        self.assertEqual(check_guard_defaults.problems(), [])


if __name__ == "__main__":
    unittest.main()
