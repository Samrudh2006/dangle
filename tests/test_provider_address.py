#!/usr/bin/env python3
"""Two providers measured for the address rule, with opposite answers.

D-9 allows a provider to declare that its target's address decides, but only after that is measured
for that provider. These records are that measurement: ELB passes (ten live names answered with an
address, no unregistered name did) and Zendesk fails (its zone answers with an address for names
nobody registered, so an address there means nothing).
"""
from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "bench", "data")


def load(provider):
    with open(os.path.join(DATA, "provider-address-%s.json" % provider), encoding="utf-8") as fh:
        return json.load(fh)


class ProviderAddressTest(unittest.TestCase):
    def test_each_record_has_a_conclusion_and_a_verdict(self):
        for provider in ("elb", "zendesk"):
            record = load(provider)
            self.assertIn("rule_sound", record)
            self.assertTrue(record.get("conclusion"))

    def test_the_counts_are_the_names(self):
        for provider in ("elb", "zendesk"):
            record = load(provider)
            self.assertEqual(record["live_names"], len(record["live"]))
            self.assertEqual(record["unregistered_names"], len(record["unregistered"]))
            self.assertEqual(record["live_with_an_address"],
                             len([r for r in record["live"] if r["addresses"]]))
            self.assertEqual(record["unregistered_with_an_address"],
                             len([r for r in record["unregistered"] if r["addresses"]]))

    def test_the_verdict_follows_the_measurement(self):
        for provider in ("elb", "zendesk"):
            record = load(provider)
            sound = (record["live_names"] > 0
                     and record["live_with_an_address"] == record["live_names"]
                     and record["unregistered_with_an_address"] == 0)
            self.assertEqual(record["rule_sound"], sound, provider)

    def test_a_zone_that_answers_for_anything_is_not_sound(self):
        record = load("zendesk")
        if record["unregistered_with_an_address"]:
            self.assertFalse(record["rule_sound"])


if __name__ == "__main__":
    unittest.main()
