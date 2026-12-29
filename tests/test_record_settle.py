"""A check that writes its record is a renderer, and a renderer cannot be a check.

Four guards here rewrote tracked files on every run, so every gate left the repository dirty and
`git status` could no longer tell a real change from a guard that had merely run. On 2026-12-29 another
lane ran this repository's check_all and had to discard four files before it could commit.

These pin the rule: settle() writes only when asked, fails when the committed record differs, ignores the
timestamps that change on every run, and never touches the file in compare mode.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import _record  # noqa: E402


class Settle(unittest.TestCase):
    def setUp(self):
        fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        fh.close()
        self.path = fh.name
        self.addCleanup(lambda: os.path.exists(self.path) and os.unlink(self.path))
        self.doc = {"measured_at": "2026-12-29T00:00:00Z", "rows": [{"what": "page", "bytes": 10}]}
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.doc, f, indent=1)
            f.write("\n")

    def read(self):
        with open(self.path, encoding="utf-8") as f:
            return f.read()

    def test_a_matching_record_passes_and_is_not_rewritten(self):
        before = self.read()
        self.assertIsNone(_record.settle(dict(self.doc), self.path, False, "scripts/x.py"))
        self.assertEqual(self.read(), before, "compare mode rewrote the record")

    def test_a_new_timestamp_alone_is_not_a_difference(self):
        moved = dict(self.doc, measured_at="2026-12-30T09:09:09Z")
        self.assertIsNone(_record.settle(moved, self.path, False, "scripts/x.py"))

    def test_a_changed_number_fails_and_names_the_fix(self):
        changed = {"measured_at": self.doc["measured_at"], "rows": [{"what": "page", "bytes": 11}]}
        problem = _record.settle(changed, self.path, False, "scripts/check_page_weight.py")
        self.assertIsNotNone(problem)
        self.assertIn("--write", problem)
        self.assertIn("scripts/check_page_weight.py", problem)

    def test_write_rewrites_the_record_and_then_it_matches(self):
        changed = {"measured_at": self.doc["measured_at"], "rows": [{"what": "page", "bytes": 11}]}
        self.assertIsNone(_record.settle(changed, self.path, True, "scripts/x.py"))
        self.assertIn('"bytes": 11', self.read())
        self.assertIsNone(_record.settle(changed, self.path, False, "scripts/x.py"))

    def test_a_missing_record_fails_rather_than_being_created(self):
        os.unlink(self.path)
        problem = _record.settle(self.doc, self.path, False, "scripts/x.py")
        self.assertIn("no committed record", problem)
        self.assertFalse(os.path.exists(self.path), "compare mode created the record")


if __name__ == "__main__":
    unittest.main()
