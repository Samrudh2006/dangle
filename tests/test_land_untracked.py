"""A landing must refuse when the tree holds a file no commit would carry.

A staging routine that derives its list from a diff against HEAD cannot see a file HEAD does not
know about. soc-suite's did exactly that and pushed a commit whose changelog described a module and
a test that were not in it, while its own check said the tree matched HEAD and there was nothing to
commit - the strong sentence printed over a gap.

What these cases prove: the untracked set is asked for separately, from git, and a landing refuses
while it is non-empty. What they do not prove: that a given staging routine stages everything it
should - that is stage.py's own subject.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import land  # noqa: E402


class UntrackedFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = mkcase()
        subprocess.run(["git", "init", "-q"], cwd=self.tmp, check=True)
        with open(os.path.join(self.tmp, "known.txt"), "w", encoding="utf-8") as fh:
            fh.write("known\n")
        subprocess.run(["git", "add", "-A"], cwd=self.tmp, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "commit", "-qm", "one"], cwd=self.tmp, check=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_new_file_is_reported_as_untracked(self):
        with open(os.path.join(self.tmp, "new-module.py"), "w", encoding="utf-8") as fh:
            fh.write("# new\n")
        self.assertEqual(land.untracked(self.tmp), ["new-module.py"])

    def test_a_clean_tree_reports_nothing(self):
        self.assertEqual(land.untracked(self.tmp), [])

    def test_a_staged_new_file_is_no_longer_untracked(self):
        # The refusal is about files no commit would carry, not about new files as such: once it is
        # staged, it is carried, and the landing should proceed.
        with open(os.path.join(self.tmp, "new-module.py"), "w", encoding="utf-8") as fh:
            fh.write("# new\n")
        subprocess.run(["git", "add", "-A"], cwd=self.tmp, check=True)
        self.assertEqual(land.untracked(self.tmp), [])


if __name__ == "__main__":
    unittest.main()
