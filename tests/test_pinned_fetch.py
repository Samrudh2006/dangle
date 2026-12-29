#!/usr/bin/env python3
"""The pinned fetch keeps the name in SNI and Host, and the record says what stopped it.

D-30 left an open question: should the tool fetch through its own resolver instead of the machine's?
The mechanism was measured before it was wired in, and it settled the question for these rows: none of
them could be reached, so the verdict does not change either way.
"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))
sys.path.insert(0, ROOT)

import fetch_via_doh  # noqa: E402


class PinnedFetchTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "bench", "data", "fetch-via-doh.json"), encoding="utf-8") as fh:
            self.doc = json.load(fh)

    def test_it_keeps_the_name_for_the_certificate_check(self):
        conn = fetch_via_doh.PinnedConnection("example.com", "203.0.113.7")
        self.assertEqual(conn.host, "example.com")
        self.assertEqual(conn._address, "203.0.113.7")

    def test_every_row_says_what_the_tool_resolver_answered(self):
        for row in self.doc["rows"]:
            self.assertIn("doh_status", row)
            self.assertIn("doh_addresses", row)
            self.assertIn("doh_again", row)

    def test_the_counts_add_up_to_the_rows(self):
        self.assertEqual(self.doc["certificate_failures"] + self.doc["no_address_at_all"], self.doc["row_count"])

    def test_a_row_that_was_never_attempted_is_not_counted_as_reached(self):
        for row in self.doc["rows"]:
            if not row.get("doh_addresses"):
                self.assertNotIn("pinned", row)
                self.assertNotEqual((row.get("pinned") or {}).get("status"), 200)


if __name__ == "__main__":
    unittest.main()
