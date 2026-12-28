#!/usr/bin/env python3
"""The distribution on the page is computed from the record, not typed beside it.

Main asked for it because a per-thousand rate over a corpus with long tails invites the
wrong inference. A sentence that says "the median is 305" and drifts from the record
would be worse than no sentence, so the figures are checked against the record's own
per-company blocks here.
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


class HostDistributionTest(unittest.TestCase):
    def setUp(self):
        self.dist = load("host-distribution.json")
        self.field = load("field-cnames.json")

    def test_it_counts_the_record_it_names(self):
        blocks = [b for b in self.field["domains"] if isinstance(b, dict)]
        self.assertEqual(self.dist["companies"], len(blocks))
        self.assertEqual(self.dist["hosts"], sum(b.get("hosts") or 0 for b in blocks))
        self.assertEqual(self.dist["hosts_into_a_provider"],
                         sum(b.get("hosts_into_a_provider") or 0 for b in blocks))

    def test_the_quantiles_are_in_order_and_inside_the_range(self):
        d = self.dist
        self.assertLessEqual(d["hosts_min"], d["hosts_decile_1"])
        self.assertLessEqual(d["hosts_decile_1"], d["hosts_quartile_1"])
        self.assertLessEqual(d["hosts_quartile_1"], d["hosts_median"])
        self.assertLessEqual(d["hosts_median"], d["hosts_quartile_3"])
        self.assertLessEqual(d["hosts_quartile_3"], d["hosts_decile_9"])
        self.assertLessEqual(d["hosts_decile_9"], d["hosts_max"])

    def test_the_tail_is_counted_rather_than_dropped(self):
        blocks = [b for b in self.field["domains"] if isinstance(b, dict)]
        under_ten = sum(1 for b in blocks if (b.get("hosts") or 0) < 10)
        self.assertEqual(self.dist["companies_under_10_hosts"], under_ten)
        self.assertGreaterEqual(self.dist["companies_under_10_hosts"], 1)

    def test_the_largest_three_are_the_largest_three(self):
        blocks = [b for b in self.field["domains"] if isinstance(b, dict)]
        top = sorted(blocks, key=lambda b: -(b.get("hosts") or 0))[:3]
        self.assertEqual([b["domain"] for b in top], [t["domain"] for t in self.dist["top3"]])


if __name__ == "__main__":
    unittest.main()
