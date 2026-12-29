#!/usr/bin/env python3
"""The rows that never reach a certificate are followed one step past the host.

A timeout and an unresolvable target are different facts about a name, and the page states them
separately. This holds the record to its own arithmetic and the classifier to its order, because the
one thing that must not happen is a row with no addresses being counted as a machine that answered.
"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))
DATA = os.path.join(ROOT, "bench", "data")

import unreached_targets  # noqa: E402


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        return json.load(fh)


class ClassifyTest(unittest.TestCase):
    def test_no_addresses_is_a_target_that_does_not_resolve(self):
        self.assertEqual(unreached_targets.classify({"target_addresses": []}),
                         "the CNAME target does not resolve")

    def test_addresses_without_an_answer_is_its_own_cause(self):
        self.assertEqual(unreached_targets.classify(
            {"target_addresses": ["1.2.3.4"], "target_answers_on_443": False}),
            "the target resolves and nothing answers on 443")

    def test_an_answering_target_puts_the_failure_above_it(self):
        self.assertEqual(unreached_targets.classify(
            {"target_addresses": ["1.2.3.4"], "target_answers_on_443": True}),
            "the target resolves and answers; the failure is above it")


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.doc = load("unreached-targets.json")
        self.presented = load("tls-presented.json")

    def test_it_is_the_rows_with_no_certificate(self):
        self.assertEqual(self.doc["rows"], self.presented["no_handshake"])
        self.assertEqual(set(self.doc["hosts"]),
                         {h for h, r in self.presented["hosts"].items() if not r.get("certificate")})

    def test_the_groups_add_up(self):
        self.assertEqual(sum(g["count"] for g in self.doc["groups"].values()), self.doc["rows"])

    def test_every_row_carries_its_target(self):
        for host, row in self.doc["hosts"].items():
            self.assertTrue(row.get("target"), host)

    def test_no_row_without_addresses_claims_an_answer(self):
        for host, row in self.doc["hosts"].items():
            if not row.get("target_addresses"):
                self.assertIsNone(row.get("target_answers_on_443"), host)


if __name__ == "__main__":
    unittest.main()
