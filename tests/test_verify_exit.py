"""What the nightly verify exits on, held by a test rather than by a number.

Marking zendesk unprobeable on 2026-12-29 - because it redirects unregistered names to its own site
and the tool refuses to follow that - would have turned the nightly red every night if the exit code
counted unprobeable entries as mismatches. A guard that fails for a condition accepted on purpose is
a guard people learn to ignore, which is worse than no guard.

The three states the parent asked for, each held here: a record with one drifted exits 1, a record
with one unreachable exits 1, a record with one unprobeable exits 0 and still reports it.
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import verify  # noqa: E402

FP = {"probed_at": "2026-12-29", "entries": [
    {"id": "a", "service": "A", "class": "confirming", "suffixes": ["a.example"]},
    {"id": "b", "service": "B", "class": "confirming", "suffixes": ["b.example"]},
]}


def run_with(results):
    with mock.patch.object(verify, "verify_entry",
                           side_effect=[{"id": i, "result": r, "detail": {}} for i, r in results]):
        return verify.verify_all(FP)


class VerifyExitTest(unittest.TestCase):
    def test_a_drifted_entry_exits_one(self):
        doc = run_with([("a", "drift"), ("b", "match")])
        self.assertEqual(verify.exit_code(doc), 1)

    def test_an_unreachable_provider_exits_one(self):
        doc = run_with([("a", "unreachable"), ("b", "match")])
        self.assertEqual(verify.exit_code(doc), 1)

    def test_an_unprobeable_entry_exits_zero_and_is_still_reported(self):
        doc = run_with([("a", "unprobeable"), ("b", "match")])
        self.assertEqual(doc["summary"]["unprobeable"], 1)
        self.assertEqual(doc["summary"]["mismatched"], 0)
        self.assertEqual(verify.exit_code(doc), 0)
        self.assertIn("1 unprobeable", verify.render_text(doc))

    def test_everything_matching_exits_zero(self):
        doc = run_with([("a", "match"), ("b", "match")])
        self.assertEqual(verify.exit_code(doc), 0)


if __name__ == "__main__":
    unittest.main()
