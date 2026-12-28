#!/usr/bin/env python3
"""A dangling verdict is not a finding until a public resolver agrees.

On 2026-12-28 the scan called a booking.com host dangling while both Google and Cloudflare found
an address for its target. The record was about to carry a stranger's host as a takeover finding on
the strength of one resolver answering oddly, so every dangling verdict is now asked again.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "bench"))

import field_cnames  # noqa: E402
import verify_finding  # noqa: E402


def block(host="dangle.example.test"):
    return {"rows": [{"host": host, "verdict": "dangling"},
                     {"host": "plain.example.test", "verdict": "claimed"}],
            "findings": [{"host": host, "reason": "cname_target_missing_and_name_is_claimable"}],
            "verdicts": {"dangling": 1, "claimed": 1},
            "hosts": 2}


class SecondOpinionTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.answer = "not_confirmed"

    def stub(self, host, label, timeout, labels):
        self.calls.append(host)
        return {"verdict": self.answer}

    def run_pass(self, monkey, hashes=None):
        original = verify_finding.verify
        verify_finding.verify = monkey
        try:
            return field_cnames.second_opinion(block(), hashes or set())
        finally:
            verify_finding.verify = original

    def test_an_unconfirmed_dangling_verdict_is_downgraded(self):
        redacted, report = self.run_pass(self.stub)
        self.assertEqual(report["downgraded"][0]["host"], "dangle.example.test")
        self.assertEqual(redacted["rows"][0]["verdict"], "unverifiable")
        self.assertEqual(redacted["verdicts"], {"unverifiable": 1, "claimed": 1})
        self.assertEqual(redacted["findings"], [])

    def test_a_confirmed_one_stays_a_finding(self):
        self.answer = "dangling_confirmed"
        redacted, report = self.run_pass(self.stub)
        self.assertEqual(report["confirmed"], 1)
        self.assertEqual(redacted["rows"][0]["verdict"], "dangling")
        self.assertEqual(len(redacted["findings"]), 1)

    def test_an_already_verified_host_is_not_asked_again(self):
        hashes = {field_cnames._host_hash("dangle.example.test")}
        redacted, report = self.run_pass(self.stub, hashes)
        self.assertEqual(report["checked"], 0)
        self.assertEqual(self.calls, [])

    def test_the_withheld_label_is_never_asked_about(self):
        """A label is not a hostname: asking about it downgraded the finding being protected."""
        original = verify_finding.verify
        verify_finding.verify = self.stub
        try:
            redacted, report = field_cnames.second_opinion(
                {"rows": [{"host": field_cnames.PLACEHOLDER, "verdict": "dangling"}],
                 "findings": [{"host": field_cnames.PLACEHOLDER}],
                 "verdicts": {"dangling": 1}, "hosts": 1}, set())
        finally:
            verify_finding.verify = original
        self.assertEqual(report["checked"], 0)
        self.assertEqual(redacted["rows"][0]["verdict"], "dangling")

    def test_a_resolver_that_cannot_be_asked_is_not_an_agreement(self):
        def boom(*a, **k):
            raise RuntimeError("resolver down")
        redacted, report = self.run_pass(boom)
        self.assertEqual(redacted["rows"][0]["verdict"], "unverifiable")


class UnheldTest(unittest.TestCase):
    def test_the_withheld_label_is_not_an_unheld_finding(self):
        rows = [{"host": field_cnames.PLACEHOLDER, "verdict": "dangling"}]
        self.assertEqual(field_cnames.unheld_findings(rows, set()), [])

    def test_a_named_finding_without_a_hash_is(self):
        rows = [{"host": "dangle.example.test", "verdict": "dangling"}]
        self.assertEqual(field_cnames.unheld_findings(rows, set()), ["dangle.example.test"])

    def test_a_verified_finding_is_not_unheld(self):
        rows = [{"host": "dangle.example.test", "verdict": "dangling"}]
        hashes = {field_cnames._host_hash("dangle.example.test")}
        self.assertEqual(field_cnames.unheld_findings(rows, hashes), [])


if __name__ == "__main__":
    unittest.main()
