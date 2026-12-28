#!/usr/bin/env python3
"""The two shapes on the page add up to the corpus, and to the decisions it cites.

The page states how many labelled positives carry a CNAME, how many do not, and how many
of each the measured channel confirmed. Those numbers are easy to get subtly wrong in a
way nobody notices: a host counted twice, or a refusal counted as a confirmation. No
network here.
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


class PositiveShapeTest(unittest.TestCase):
    def setUp(self):
        self.shape = load("positive-shape.json")
        self.discover = load("discover.json")

    def test_the_two_shapes_are_the_whole_corpus(self):
        self.assertEqual(self.shape["with_a_cname"]["hosts"] + self.shape["no_cname"]["hosts"],
                         self.shape["hosts"])

    def test_every_labelled_positive_is_in_the_record_once(self):
        rows = [r for r in self.discover["rows"] if r.get("corpus") == "positive"]
        self.assertEqual(sorted(r["host"] for r in self.shape["rows"]),
                         sorted(r["host"] for r in rows))

    def test_a_confirmation_is_a_match_and_nothing_else(self):
        for key in ("with_a_cname", "no_cname"):
            matches = [r for r in self.shape["rows"]
                       if r["has_cname"] == (key == "with_a_cname")
                       and r["measured_decision"] == "host_matches_unowned_page"]
            self.assertEqual(self.shape[key]["confirmed"], len(matches))

    def test_the_shapes_agree_with_the_discover_run(self):
        measured = {r["host"]: r.get("discovery") for r in self.discover["rows"]
                    if r.get("corpus") == "positive"}
        for row in self.shape["rows"]:
            self.assertEqual(row["measured_decision"], measured[row["host"]])


if __name__ == "__main__":
    unittest.main()
