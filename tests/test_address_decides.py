#!/usr/bin/env python3
"""No provider may declare the address rule without a measurement that says it holds.

D-9 allows a provider to declare that its target's own address decides, but only after that is
measured for it. This holds the table to it: every entry carrying `address_decides` must point at a
record that was taken, and that record must say the rule is sound for that provider. On 2026-12-28
the same measurement said yes to ELB and no to Zendesk, which is why one entry declares it and the
other does not.
"""
from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def entries():
    with open(os.path.join(ROOT, "dangle", "fingerprints.json"), encoding="utf-8") as fh:
        return json.load(fh)["entries"]


class AddressDecidesTest(unittest.TestCase):
    def test_every_declaring_entry_names_a_record(self):
        for entry in entries():
            if entry.get("address_decides"):
                self.assertTrue(entry.get("address_decides_record"),
                                "%s declares the address rule without a record" % entry["id"])

    def test_the_record_it_names_says_the_rule_holds(self):
        for entry in entries():
            if not entry.get("address_decides"):
                continue
            path = os.path.join(ROOT, entry["address_decides_record"])
            self.assertTrue(os.path.exists(path), path)
            with open(path, encoding="utf-8") as fh:
                record = json.load(fh)
            self.assertTrue(record.get("rule_sound"),
                            "%s declares a rule its record does not support" % entry["id"])
            # The CloudFront record predates the per-provider script and names no provider field;
            # a record that does name one has to name this entry.
            if record.get("provider") is not None:
                self.assertEqual(record["provider"], entry["id"])

    def test_a_provider_whose_zone_answers_for_anything_does_not_declare_it(self):
        for entry in entries():
            if not entry.get("address_decides"):
                continue
            with open(os.path.join(ROOT, entry["address_decides_record"]), encoding="utf-8") as fh:
                record = json.load(fh)
            if "unregistered_with_an_address" in record:
                self.assertEqual(record["unregistered_with_an_address"], 0)


if __name__ == "__main__":
    unittest.main()
