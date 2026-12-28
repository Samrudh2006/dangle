#!/usr/bin/env python3
"""The second draw is the same 66 providers, and it is not thinner than the first.

The page states that a fresh label per provider reached the same decision on every
one of them. That sentence is only worth anything if the second run really covers
the same providers: a second draw that lost half its rows would still say "the same
decision on 33 of 33" and read like agreement.

No network here. The records are the evidence.
"""
from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "bench", "data")


def positives(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        record = json.load(fh)
    return record, [r for r in record["rows"] if r.get("corpus") == "positive"]


def zones(rows):
    out = {}
    for row in rows:
        zone = row.get("zone") or row["host"].split(".", 1)[1]
        out[zone] = row.get("discovery")
    return out


class SecondDrawTest(unittest.TestCase):
    def setUp(self):
        self.first, self.first_rows = positives("discover.json")
        self.second, self.second_rows = positives("discover-draw2.json")

    def test_the_two_draws_cover_the_same_providers(self):
        self.assertEqual(sorted(zones(self.first_rows)), sorted(zones(self.second_rows)))

    def test_the_second_draw_is_not_thinner(self):
        self.assertGreaterEqual(len(self.second_rows), len(self.first_rows))

    def test_the_counts_agree_with_the_rows(self):
        for record, rows in ((self.first, self.first_rows), (self.second, self.second_rows)):
            self.assertEqual(record["positives"]["hosts"], len(rows))
            decisions = {}
            for row in rows:
                decisions[row["discovery"]] = decisions.get(row["discovery"], 0) + 1
            self.assertEqual(record["positives"]["decisions"], decisions)

    def test_the_two_draws_used_different_labels(self):
        # Same zone, different label: if the hosts were identical the second run
        # would be a re-read of the first rather than an independent draw.
        first = {row["host"] for row in self.first_rows}
        second = {row["host"] for row in self.second_rows}
        self.assertEqual(first & second, set())


if __name__ == "__main__":
    unittest.main()
