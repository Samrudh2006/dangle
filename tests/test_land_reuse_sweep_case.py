"""land.py may skip its preamble only on a complete sweep record for the exact key - and says so.

The preamble is the generator chain plus the sweep check, about a hundred seconds. On 2027-01-02 six
land calls in one window were killed between the last guard and the commit, every one of them after
"48 passed, 0 failed": the gate was green and the commit never happened. Skipping the preamble when
the sweep is already complete for this key is what makes the commit reachable.

The three conditions are what keeps it honest, so each has a case: a complete record for this tree
permits and prints its line, an incomplete record does not, and a record for another tree does not.
"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from temp_root import mkcase  # noqa: E402  one root per run, one directory per case

import check_all  # noqa: E402
import land  # noqa: E402


def record(directory, *, complete=True, tree=None, green=None):
    path = os.path.join(directory, "guards.json")
    doc = {"tree": tree if tree is not None else check_all.tree_key(),
           "parts": check_all.tree_parts(),
           "green": (green if green is not None
                     else [os.path.relpath(p, ROOT) for p, _ in check_all.guards()]),
           "complete": complete}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    return path


class ReuseSweep(unittest.TestCase):
    def setUp(self):
        self.dir = mkcase()

    def test_a_complete_record_for_this_tree_permits_and_says_so(self):
        reuse, lines = land.preamble_decision(record(self.dir))
        self.assertTrue(reuse, lines)
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("preamble skipped", lines[0])
        self.assertIn("%d decided" % len(check_all.guards()), lines[0])
        self.assertIn("undecided", lines[0])
        self.assertIn("0 not green", lines[0])
        self.assertIn(check_all.tree_key()[:12], lines[0])

    def test_an_incomplete_record_does_not_permit(self):
        reuse, lines = land.preamble_decision(record(self.dir, complete=False))
        self.assertFalse(reuse, "a cut sweep permitted a landing")
        self.assertIn("preamble runs", " ".join(lines))
        self.assertIn("not marked complete", " ".join(lines))

    def test_a_record_for_another_tree_does_not_permit(self):
        reuse, lines = land.preamble_decision(record(self.dir, tree="0" * 64))
        self.assertFalse(reuse, "verdicts about another tree permitted a landing")
        self.assertIn("different tree", " ".join(lines))

    def test_no_record_does_not_permit(self):
        reuse, lines = land.preamble_decision(os.path.join(self.dir, "absent.json"))
        self.assertFalse(reuse, "a missing record permitted a landing")
        self.assertIn("no sweep record", " ".join(lines))


if __name__ == "__main__":
    unittest.main()
