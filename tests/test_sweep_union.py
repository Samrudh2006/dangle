"""A landing is proved by a sweep that finished on the tree it is about to commit.

Three questions, and each one has been a real fault: does a record exist, did the sweep reach the
end of the guard list, and was it measured on this tree. The third is the quiet one - regeneration
after the sweep, or a file edited by hand, leaves green verdicts about a tree that no longer exists.

What these cases prove: the check refuses in each of the three shapes and names what is wrong.
What they deliberately do not prove: that a sweep runs the guards correctly. That is the sweep's
own business; this only asks whether its record is about the thing being landed.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import land  # noqa: E402


class SweepUnion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "guards.json")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, doc):
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)

    def test_no_record_is_refused_and_the_path_is_named(self):
        problems = land.sweep_record_problems(self.path)
        self.assertTrue(problems)
        self.assertIn(self.path, problems[0])

    def test_an_unreadable_record_is_not_treated_as_an_empty_one(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("not json")
        problems = land.sweep_record_problems(self.path)
        self.assertTrue(problems)
        self.assertIn("unreadable", problems[0])

    def test_a_cut_batch_is_refused_and_says_to_run_again(self):
        self.write({"tree": "abc", "green": ["scripts/check_a.py"], "complete": False})
        with mock.patch.object(land.check_all, "tree_key", lambda: "abc"):
            problems = land.sweep_record_problems(self.path)
        self.assertTrue(problems)
        self.assertTrue(any("not marked complete" in p for p in problems))
        self.assertTrue(any("run the same command again" in p for p in problems))

    def test_a_record_for_another_tree_is_refused_and_both_keys_are_named(self):
        self.write({"tree": "tree-one", "green": [], "complete": True})
        with mock.patch.object(land.check_all, "tree_key", lambda: "tree-two"):
            problems = land.sweep_record_problems(self.path)
        self.assertTrue(problems)
        joined = " ".join(problems)
        self.assertIn("tree-one", joined)
        self.assertIn("tree-two", joined)

    def test_a_complete_record_for_this_tree_passes(self):
        self.write({"tree": "abc", "green": ["scripts/check_a.py"], "complete": True})
        with mock.patch.object(land.check_all, "tree_key", lambda: "abc"):
            self.assertEqual(land.sweep_record_problems(self.path), [])


if __name__ == "__main__":
    unittest.main()
