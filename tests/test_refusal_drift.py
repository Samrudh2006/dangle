#!/usr/bin/env python3
"""The refusal list on the page is re-checked, and the re-check covers the list.

The page says N providers cannot be decided because their zone answers a name
nobody registered with nothing. That sentence is read from the census and the
name-level signal, and both are measurements of a moment. This test pins three
things that do not need the network:

  * the classifier reads a probe's answers the way the census does,
  * the drift record covers every refusal row in the census, so a census that grows
    a zone cannot leave that zone unchecked while the page still counts it,
  * the drift record's own counts agree with its rows.

A zone that changed is not a test failure: it is the finding, and the page states
the number.
"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "bench"))

from refusal_drift import classify  # noqa: E402

DATA = os.path.join(ROOT, "bench", "data")


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        return json.load(fh)


class ClassifyTest(unittest.TestCase):
    def test_two_silent_answers_is_a_refusal(self):
        self.assertEqual(classify({"status": "one_page_for_any_name",
                                   "answers": [{"status": None}, {"status": None}]}),
                         "still_refuses")

    def test_one_page_for_any_name_that_answers_is_not_a_refusal(self):
        self.assertEqual(classify({"status": "one_page_for_any_name",
                                   "answers": [{"status": 404}, {"status": 404}]}),
                         "answers_one_page")

    def test_answers_per_name_is_not_a_refusal(self):
        self.assertEqual(classify({"status": "answers_per_name",
                                   "answers": [{"status": 200}, {"status": 404}]}),
                         "answers_per_name")

    def test_one_silent_and_one_answering_is_not_a_refusal(self):
        # The census calls a zone a refusal only when neither name answers. One
        # answering name is enough to decide a host by name, so it is drift.
        self.assertEqual(classify({"status": "answers_per_name",
                                   "answers": [{"status": None}, {"status": 200}]}),
                         "answers_per_name")


class RecordCoversTheListTest(unittest.TestCase):
    def setUp(self):
        self.census = load("refusal-census.json")
        self.drift = load("refusal-drift.json")

    def test_every_refusal_zone_was_rechecked(self):
        want = sorted(r["zone"] for r in self.census["rows"] if r.get("kind") == "no_answer")
        got = sorted(r["zone"] for r in self.drift["rows"])
        self.assertEqual(got, want)

    def test_the_counts_agree_with_the_rows(self):
        changed = [r for r in self.drift["rows"] if r.get("changed")]
        self.assertEqual(self.drift["changed"], len(changed))
        self.assertEqual(self.drift["still_refuses"], len(self.drift["rows"]) - len(changed))
        self.assertEqual(self.drift["zones"], len(self.drift["rows"]))

    def test_a_changed_row_says_what_it_is_now(self):
        for row in self.drift["rows"]:
            if row.get("changed"):
                self.assertNotEqual(row.get("now"), "still_refuses")
            else:
                self.assertEqual(row.get("now"), "still_refuses")

    def test_every_row_says_what_it_was(self):
        for row in self.drift["rows"]:
            self.assertEqual(row.get("was"), "no_answer")


if __name__ == "__main__":
    unittest.main()
