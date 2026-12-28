#!/usr/bin/env python3
"""A scan that re-discovers a withheld host must not write its name.

On 2026-12-28 an adobe.com run found the withheld host again and wrote its real name into
scan.rows and scan.findings. The guard caught it because someone looked; this makes the scan
redact by itself, using the hash bench/data/finding-verification.json already keeps.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "bench"))

import field_cnames  # noqa: E402

SECRET = "secret.example.test"
HASHES = {field_cnames._host_hash(SECRET)}


def block():
    return {
        "rows": [{"host": SECRET, "verdict": "dangling"},
                 {"host": "withheld-until-the-owner-is-told", "verdict": "dangling"},
                 {"host": "plain.example.test", "verdict": "claimed"}],
        "findings": [{"host": SECRET, "reason": "cname_target_missing_and_name_is_claimable"},
                     {"host": "withheld-until-the-owner-is-told",
                      "reason": "cname_target_missing_and_name_is_claimable"}],
        "queue": [SECRET, "other.example.test"],
        "hosts": 3,
        "verdicts": {"dangling": 2, "claimed": 1},
    }


class RedactScanTest(unittest.TestCase):
    def test_the_name_is_gone_from_rows_findings_and_queue(self):
        redacted, count = field_cnames.redact_known_findings(block(), HASHES)
        self.assertNotIn(SECRET, repr(redacted))
        self.assertGreaterEqual(count, 2)

    def test_the_duplicate_row_and_finding_collapse(self):
        redacted, _ = field_cnames.redact_known_findings(block(), HASHES)
        self.assertEqual(len(redacted["rows"]), 2)
        self.assertEqual(len(redacted["findings"]), 1)
        self.assertEqual(redacted["hosts"], 2)

    def test_the_counts_are_recounted_from_the_rows_that_are_left(self):
        redacted, _ = field_cnames.redact_known_findings(block(), HASHES)
        self.assertEqual(redacted["verdicts"], {"dangling": 1, "claimed": 1})

    def test_nothing_changes_when_no_hash_matches(self):
        redacted, count = field_cnames.redact_known_findings(block(), {"0" * 16})
        self.assertEqual(count, 0)
        self.assertEqual(len(redacted["rows"]), 3)

    def test_the_hash_ignores_case_and_a_trailing_dot(self):
        self.assertEqual(field_cnames._host_hash(SECRET.upper() + "."),
                         field_cnames._host_hash(SECRET))

    def test_the_record_has_a_hash_to_redact_against(self):
        hashes = field_cnames.withheld_hashes()
        self.assertTrue(hashes, "finding-verification.json must keep the withheld host's hash")


if __name__ == "__main__":
    unittest.main()
