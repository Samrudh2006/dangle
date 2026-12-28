#!/usr/bin/env python3
"""The ten undecided hosts are at providers the address rule was never measured for.

D-9 allows a provider to declare that its target's address decides, but only after that is
measured for that provider. The record this test guards says which providers the ten hosts
actually sit at, so the next change cannot apply a CloudFront measurement to an ELB.
"""
from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "bench", "data")


class UnverifiableHostsTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(DATA, "unverifiable-hosts.json"), encoding="utf-8") as fh:
            self.record = json.load(fh)
        with open(os.path.join(DATA, "field-cnames.json"), encoding="utf-8") as fh:
            self.scan = json.load(fh)["scan"]

    def test_every_undecided_host_is_in_the_record(self):
        undecided = sorted(r["host"] for r in self.scan["rows"] if r["verdict"] == "unverifiable")
        self.assertEqual(sorted(r["host"] for r in self.record["rows"]), undecided)

    def test_the_counts_are_the_rows(self):
        self.assertEqual(self.record["hosts"], len(self.record["rows"]))
        self.assertEqual(self.record["with_an_address"],
                         len([r for r in self.record["rows"] if r["target_addresses"]]))
        self.assertEqual(self.record["address_would_decide"],
                         len([r for r in self.record["rows"] if r["address_would_decide"]]))

    def test_the_address_rule_is_only_claimed_where_it_was_measured(self):
        with open(os.path.join(DATA, "empty-answer-signal.json"), encoding="utf-8") as fh:
            measured = json.load(fh)
        if not measured.get("rule_sound"):
            self.assertEqual(self.record["address_would_decide"], 0)
        for row in self.record["rows"]:
            if row["address_would_decide"]:
                self.assertIn(row["provider"], self.record["address_signal_covers"])

    def test_a_disagreement_is_one_of_this_records_own_rows(self):
        """A re-walk that decides differently is reported, not silently overwritten."""
        hosts = {r["host"] for r in self.record["rows"]}
        for row in self.record["disagrees_with_the_scan"]:
            self.assertIn(row["host"], hosts)
            self.assertNotEqual(row["scan_verdict"], row["rewalk_verdict"])

    def test_no_row_is_a_withheld_host(self):
        for row in self.record["rows"]:
            self.assertNotIn("withheld", row["host"])


if __name__ == "__main__":
    unittest.main()
