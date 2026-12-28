#!/usr/bin/env python3
"""The reproduction record never names a host the record does not already call decided.

bench/agree_with_record.py re-checks a sample of the field record. If a re-check
reaches a finding the record does not hold, publishing that row would disclose a
finding whose owner has not been told - so the script withholds the name and writes it
to a private file instead. This test is the guard on that: the committed record must
carry the fact (a row that disagrees) and not the name.
"""
from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "bench", "data")


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        return json.load(fh)


class ReproductionRecordTest(unittest.TestCase):
    def setUp(self):
        self.record = load("verdict-reproduction.json")
        self.field = load("field-cnames.json")

    def test_the_counts_match_the_rows(self):
        rows = self.record["rows"]
        self.assertEqual(self.record["sampled"], len(rows))
        self.assertEqual(self.record["agreed"], sum(1 for r in rows if r["agrees"]))
        self.assertEqual(self.record["disagreed"], sum(1 for r in rows if not r["agrees"]))

    def test_a_finding_reached_by_the_recheck_is_not_named(self):
        # The row stays, with the fact that it changed; the name does not.
        for row in self.record["rows"]:
            if row["now"] == "dangling" and not row["agrees"]:
                self.assertEqual(row["host"], "withheld-pending-owner")
        self.assertNotIn("dangling", self.record.get("verdicts_sampled") or [])

    def test_every_named_host_is_one_the_record_already_holds(self):
        decided = {r["host"]: r["verdict"] for r in self.field["scan"]["rows"]}
        for row in self.record["rows"]:
            if row["host"] == "withheld-pending-owner":
                continue
            self.assertIn(row["host"], decided)
            self.assertEqual(row["recorded"], decided[row["host"]])

    def test_it_says_which_record_it_compared_against(self):
        self.assertEqual(self.record["record_measured_at"], self.field["measured_at"])


if __name__ == "__main__":
    unittest.main()
