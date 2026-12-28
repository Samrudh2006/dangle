#!/usr/bin/env python3
"""A finding is confirmed by two resolvers, and the public record names nobody.

The page says a dangling record was verified against two public resolvers and that its
host is withheld. Both halves are checkable here, and the second one is the half that
matters: a public repository that names a third party's dangling host has disclosed it.

No network. The record is the evidence.
"""
from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "bench", "data")


class FindingVerificationTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(DATA, "finding-verification.json"), encoding="utf-8") as fh:
            self.record = json.load(fh)

    def test_every_finding_was_asked_of_more_than_one_resolver(self):
        for finding in self.record["findings"]:
            self.assertGreaterEqual(len(finding["resolvers"]), 2)

    def test_a_confirmed_verdict_means_every_resolver_saw_the_same_thing(self):
        for finding in self.record["findings"]:
            every = all(r["host_points_at_target"] and r["target_is_empty"] and r["controls_are_absent"]
                        for r in finding["resolvers"].values())
            self.assertEqual(finding["verdict"] == "dangling_confirmed", every)

    def test_the_public_record_carries_no_hostname(self):
        for finding in self.record["findings"]:
            self.assertEqual(finding["host_label"], "withheld-until-the-owner-is-told")
            self.assertNotIn(".", json.dumps(finding["resolvers"]))
            self.assertNotIn(".", json.dumps(finding["chain"]))


if __name__ == "__main__":
    unittest.main()
