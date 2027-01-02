"""A suite that shrinks has to say so, against the commit before it rather than against a memory.

check_suite_count.py was written after another lane's new test file was written with a shell redirect over
a path that already existed: thirteen tests went, nothing failed, and the number the count was compared
against was one somebody had worked out in their head.

Every case here builds its own repository with two commits, because the guard reads git: a case that used
this repository's own history would pass or fail on what the last landing did, which is the fault the guard
exists for one level up.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_suite_count  # noqa: E402

FIRST = "class T(unittest.TestCase):\n    def test_a(self):\n        pass\n" \
        "\n    def test_b(self):\n        pass\n" \
        "\n    def test_c(self):\n        pass\n"
SHRUNK = "class T(unittest.TestCase):\n    def test_a(self):\n        pass\n"


def git(root, *args):
    return subprocess.run(["git"] + list(args), cwd=root, capture_output=True, text=True)


class SuiteCount(unittest.TestCase):
    def repo(self, second=None, reasons=None):
        """A repository whose first commit has three tests and whose second commit is `second`."""
        root = mkcase()
        os.makedirs(os.path.join(root, "tests"))
        os.makedirs(os.path.join(root, "bench", "data"))
        git(root, "init", "-q")
        git(root, "config", "user.name", "A")
        git(root, "config", "user.email", "a@example.invalid")
        with open(os.path.join(root, "tests", "test_a.py"), "w", encoding="utf-8", newline="") as fh:
            fh.write(FIRST)
        git(root, "add", "-A")
        git(root, "commit", "-qm", "first")
        with open(os.path.join(root, "tests", "test_a.py"), "w", encoding="utf-8", newline="") as fh:
            fh.write(SHRUNK if second is None else second)
        # Committed, so HEAD~1 is the three-test commit and the working tree is this one: the guard
        # compares the tree it is about to land against the commit before it.
        git(root, "add", "-A")
        git(root, "commit", "-qm", "second", "--allow-empty")
        if reasons is not None:
            with open(os.path.join(root, "bench", "data", "suite-count-reasons.json"), "w",
                      encoding="utf-8", newline="") as fh:
                json.dump(reasons, fh)
        return root

    def test_a_file_that_loses_tests_with_no_reason_is_refused(self):
        problems, deltas, before, after = check_suite_count.compare(self.repo())
        self.assertTrue(problems, "a file that lost two tests was accepted")
        self.assertIn("tests/test_a.py", problems[0])
        self.assertIn("lost 2", problems[0])
        self.assertEqual((before, after), (3, 1))

    def test_a_loss_with_a_reason_recorded_in_the_same_landing_is_accepted(self):
        root = self.repo(reasons={"tests/test_a.py": "the two cases moved to test_b.py"})
        problems, deltas, before, after = check_suite_count.compare(root)
        self.assertEqual(problems, [])
        self.assertEqual(deltas, [("tests/test_a.py", -2)])

    def test_a_reason_for_a_file_that_is_not_losing_tests_is_refused(self):
        # The note has to be about this landing, or the record becomes a standing excuse.
        root = self.repo(second=FIRST, reasons={"tests/test_a.py": "an old explanation"})
        problems, _deltas, _before, _after = check_suite_count.compare(root)
        self.assertTrue(any("nothing behind it" in line for line in problems), problems)

    def test_a_file_that_grows_needs_no_reason(self):
        grown = FIRST + "\n    def test_d(self):\n        pass\n"
        problems, deltas, _before, _after = check_suite_count.compare(self.repo(second=grown))
        self.assertEqual(problems, [])
        self.assertEqual(deltas, [("tests/test_a.py", 1)])

    def test_no_history_is_cannot_decide_rather_than_a_pass(self):
        root = mkcase()
        os.makedirs(os.path.join(root, "tests"))
        git(root, "init", "-q")
        with self.assertRaises(check_suite_count.Undecidable):
            check_suite_count.compare(root)

    def test_the_guard_runs_as_a_command(self):
        done = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "check_suite_count.py")],
                              cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertIn(done.returncode, (0, 3), done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
