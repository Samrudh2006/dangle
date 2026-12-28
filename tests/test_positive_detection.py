"""The cited "37 of 66" must be the count its own rows produce.

The hub publishes this figure and the repository was its only witness: results.json carries the
number without the rows it was counted over. bench/data/positive-detection.json carries both, so a
reader can open a file that says 37 of 66 and see which 66.
"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PositiveDetectionTest(unittest.TestCase):
    def load(self, name):
        with open(os.path.join(ROOT, "bench", "data", name), encoding="utf-8") as fh:
            return json.load(fh)

    def test_the_count_matches_the_rows_and_the_source(self):
        doc = self.load("positive-detection.json")
        rows = doc["rows"]
        self.assertEqual(len(rows), doc["denominator"])
        self.assertEqual(sum(1 for r in rows if r["verdict"] == "dangling"), doc["numerator"])
        source = self.load("dangle-positive.json")["results"]
        self.assertEqual([r["host"] for r in rows], [r["host"] for r in source])

    def test_it_says_it_is_not_the_corpus_count(self):
        doc = self.load("positive-detection.json")
        self.assertIn("not_the_corpus_walk", doc)
        self.assertIn("481", doc["not_the_corpus_walk"])


if __name__ == "__main__":
    unittest.main()
