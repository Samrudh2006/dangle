#!/usr/bin/env python3
"""The field scan's counts, and the one thing it must never publish by accident.

The record now carries a real dangling record found on a live company domain. Two rules
hold it together, and both are about not lying:

  * the verdict counts are the rows, so a partial scan cannot read as a complete one,
  * a finding's host is not in this public repository until its owner has been told.

No network here. The record is the evidence.
"""
from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "bench", "data")


class FieldScanRecordTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(DATA, "field-cnames.json"), encoding="utf-8") as fh:
            self.record = json.load(fh)
        self.scan = self.record.get("scan") or {}

    def test_the_verdict_counts_are_the_rows(self):
        counted = {}
        for row in self.scan.get("rows") or []:
            counted[row["verdict"]] = counted.get(row["verdict"], 0) + 1
        self.assertEqual(self.scan["verdicts"], counted)

    def test_the_scanned_count_is_the_rows(self):
        self.assertEqual(self.scan["hosts"], len(self.scan.get("rows") or []))

    def test_a_partial_scan_says_how_much_it_did_not_scan(self):
        if self.scan.get("candidates") is None:
            self.skipTest("no candidate count recorded")
        self.assertEqual(self.scan["unscanned"],
                         max(0, self.scan["candidates"] - len(self.scan.get("rows") or [])))

    def test_every_finding_is_withheld_until_the_owner_is_told(self):
        for finding in self.scan.get("findings") or []:
            self.assertEqual(finding["host"], "withheld-until-the-owner-is-told")

    def test_no_finding_is_listed_twice(self):
        # A re-scan re-discovers the same host from certificate transparency and writes its
        # real name again; after redaction it must not become a second withheld finding.
        hosts = [f["host"] for f in self.scan.get("findings") or []]
        self.assertEqual(len(hosts), len(set(hosts)))

    def test_a_withheld_finding_says_why(self):
        if not self.scan.get("findings"):
            self.skipTest("no findings in this record")
        held = self.scan.get("redacted") or []
        self.assertTrue(held, "a withheld host needs a recorded reason")
        self.assertIn("withheld", json.dumps(held).lower())


if __name__ == "__main__":
    unittest.main()
