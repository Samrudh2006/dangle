#!/usr/bin/env python3
"""A provider whose claimability is disputed says so in the report.

Eight entries are marked claimable by this table and "not vulnerable" by the community list.
A reader of a finding at one of those providers should not have to know that: the line is
printed with the evidence, so the claim arrives with its dispute attached.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import report  # noqa: E402


def record(disputed=True):
    provider = {"id": "firebase", "service": "Firebase", "class": "confirming", "claimable": True}
    if disputed:
        provider["claim_disputed"] = {
            "list_status": "not vulnerable",
            "list": "https://github.com/EdOverflow/can-i-take-over-xyz/blob/master/README.md",
        }
    return {"host": "x.example.test", "verdict": "dangling",
            "provider": provider,
            "evidence": {"discovery": {"zone": None, "decision": "no_unowned_page_measured",
                                       "reason": "test"}}}


class DisputedClaimTest(unittest.TestCase):
    def test_the_line_is_printed_when_the_flag_is_disputed(self):
        lines = report._discovery_lines(record(True))
        self.assertTrue(any("disputed" in line and "not vulnerable" in line for line in lines),
                        lines)

    def test_nothing_is_printed_when_it_is_not(self):
        lines = report._discovery_lines(record(False))
        self.assertFalse(any("disputed" in line for line in lines), lines)


if __name__ == "__main__":
    unittest.main()
