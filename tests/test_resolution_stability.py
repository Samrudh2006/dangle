#!/usr/bin/env python3
"""A verdict taken from one lookup is the run's luck, and the record has to show that plainly.

The measurement exists because three rows failed at a name whose CNAME target answered. Asked twenty
times, two of the three never gave an address and one gave one twice. These tests hold the record to
its own arithmetic and hold the page's two sentences to keys the record actually has.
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


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.doc = load("resolution-stability.json")

    def test_both_sides_asked_the_same_number_of_hosts(self):
        self.assertEqual(self.doc["undecided"]["hosts"], self.doc["control"]["hosts"])

    def test_the_counts_add_up_on_both_sides(self):
        for side in ("undecided", "control"):
            block = self.doc[side]
            self.assertEqual(block["stable"] + block["flapped"], block["hosts"], side)
            self.assertLessEqual(block["no_address_every_time"], block["no_address_at_least_once"])

    def test_the_reasked_rows_are_the_ones_that_failed_above_an_answering_target(self):
        unreached = load("unreached-targets.json")
        above = {h for h, row in unreached["hosts"].items()
                 if row.get("cause") == "the target resolves and answers; the failure is above it"}
        self.assertEqual({r["host"] for r in self.doc["reasked_above_the_target"]}, above)

    def test_every_reasked_row_says_which_way_it_went(self):
        for row in self.doc["reasked_above_the_target"]:
            self.assertEqual(row["with_an_address"] + row["no_address"], row["lookups"], row["host"])
            # A row can be neither: it answered sometimes, which is the case this measurement is
            # about. It cannot be both.
            self.assertFalse(row["resolves_every_time"] and row["never_resolves"], row["host"])

    def test_the_page_sentences_have_keys(self):
        for key in ("reasked_never_resolves", "lookups_per_host"):
            self.assertIn(key, self.doc)


if __name__ == "__main__":
    unittest.main()
