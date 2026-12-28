#!/usr/bin/env python3
"""The claimable flag is compared with the list, and the comparison is the rows.

The page states how many entries agree with can-i-take-over-xyz, how many claim claimable
where the list says not vulnerable, and how many are not on the list. Those are the sort of
numbers that go stale silently, so they are counted from the rows here rather than trusted.
"""
from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "bench", "data")


class ClaimSourcesTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(DATA, "claim-sources.json"), encoding="utf-8") as fh:
            self.record = json.load(fh)

    def test_the_counts_are_the_rows(self):
        counted = {}
        for row in self.record["rows"]:
            counted[row["agreement"]] = counted.get(row["agreement"], 0) + 1
        self.assertEqual(self.record["counts"], counted)

    def test_every_entry_is_compared_once(self):
        ids = [row["id"] for row in self.record["rows"]]
        self.assertEqual(len(ids), self.record["entries"])
        self.assertEqual(len(ids), len(set(ids)))

    def test_open_disputes_is_the_count_of_entries_still_carrying_a_note(self):
        """The page's sentence is generated from this, so it is measured against the table."""
        with open(os.path.join(ROOT, "dangle", "fingerprints.json"), encoding="utf-8") as fh:
            entries = json.load(fh)["entries"]
        self.assertEqual(self.record["open_disputes"],
                         len([e for e in entries if e.get("claim_disputed")]))

    def test_a_disagreement_names_the_status_it_disagrees_with(self):
        for row in self.record["rows"]:
            if row["agreement"] == "table_claims_claimable_list_says_no":
                self.assertEqual(row["list_status"], "not vulnerable")
            if row["agreement"] == "table_refuses_list_says_yes":
                self.assertEqual(row["list_status"], "vulnerable")
            if row["agreement"] == "agree":
                self.assertIsNotNone(row["list_status"])


if __name__ == "__main__":
    unittest.main()
