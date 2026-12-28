#!/usr/bin/env python3
"""The table-on record covers exactly the hosts the table-off run could not decide.

The page uses this record to tell a reader that "no page to compare" is a limit of one
channel rather than of the tool. That sentence is only true if the record measured the
same hosts: a record that silently measured fewer, or easier, hosts would make the tool
look better than the measurement supports.

No network here. The two records are the evidence.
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


class TableOnUndecidableTest(unittest.TestCase):
    def setUp(self):
        self.discover = load("discover.json")
        self.record = load("table-on-undecidable.json")

    def undecided(self):
        return sorted(r["host"] for r in self.discover["rows"]
                      if r.get("corpus") == "positive"
                      and r.get("discovery") == "no_unowned_page_measured")

    def test_it_measured_the_hosts_the_channel_could_not_decide(self):
        self.assertEqual(sorted(r["host"] for r in self.record["rows"]), self.undecided())

    def test_the_counts_agree_with_the_rows(self):
        self.assertEqual(self.record["hosts"], len(self.record["rows"]))
        verdicts = {}
        for row in self.record["rows"]:
            verdicts[row["verdict"]] = verdicts.get(row["verdict"], 0) + 1
        self.assertEqual(self.record["verdicts"], verdicts)

    def test_no_host_is_counted_as_both_matched_and_missing(self):
        matched = [r for r in self.record["rows"] if r.get("provider")]
        missing = [r for r in self.record["rows"] if not r.get("provider")]
        self.assertEqual(self.record["provider_match"]["matched"], len(matched))
        self.assertEqual(self.record["provider_match"]["no_entry"], len(missing))
        self.assertEqual(len(matched) + len(missing), self.record["hosts"])

    def test_the_hosts_that_come_back_not_a_candidate_have_no_cname(self):
        # The page says so, so it is measured: not_a_candidate here means the chain
        # target is the host itself, which is what a name at a provider's own zone
        # looks like, not a missing table entry.
        no_cname = [r for r in self.record["rows"] if r.get("target") == r["host"]]
        self.assertEqual(self.record["provider_match"]["no_cname"], len(no_cname))
        for row in no_cname:
            self.assertEqual(row["verdict"], "not_a_candidate")

    def test_a_host_the_table_does_not_know_is_not_reported_as_a_finding(self):
        # The point of the record: a name whose chain carries no provider the table
        # knows is "not a candidate", and that is a table gap, not a verdict about the
        # provider. A finding without an entry would mean the two disagree.
        for row in self.record["rows"]:
            if not row.get("provider"):
                self.assertNotEqual(row["verdict"], "dangling")


if __name__ == "__main__":
    unittest.main()
