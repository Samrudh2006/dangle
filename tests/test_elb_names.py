#!/usr/bin/env python3
"""The alternative route to an ELB name-release rule, and whether it is open.

The field corpus's largest undecidable group points at ELB. A credential would settle it; the public
alternative is a certificate-transparency sample of ELB names that no longer resolve. This test holds
the record of that attempt: it must say which zone was asked, whether the source answered, and what
that leaves.
"""
from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "bench", "data")


class ElbNamesTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(DATA, "elb-names.json"), encoding="utf-8") as fh:
            self.record = json.load(fh)

    def test_the_record_names_the_zone_it_asked(self):
        self.assertTrue(self.record["zone"].endswith("elb.amazonaws.com"))

    def test_it_says_what_the_source_did(self):
        self.assertIn("source_ok", self.record)
        if not self.record["source_ok"]:
            self.assertTrue(self.record.get("source_error"))

    def test_it_always_ends_with_a_conclusion(self):
        self.assertTrue(self.record.get("conclusion"))

    def test_a_closed_route_is_not_reported_as_evidence(self):
        if not self.record["source_ok"] or not self.record["names"]:
            self.assertIn("closed", self.record["conclusion"])

    def test_the_counts_are_the_sample(self):
        self.assertLessEqual(self.record["resolved"] + self.record["empty_answer"]
                             + self.record["absent"], self.record["sampled"])


if __name__ == "__main__":
    unittest.main()
