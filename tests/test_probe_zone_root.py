"""The provider's own zone root is not a name inside its zone.

`dangle probe herokuapp.com` reported Heroku's own apex as a dangling finding: Heroku answers
"No such app" for it because the apex is not an app, and the tool read that reply as a claimable
name. The measured channel made it worse - the apex gets the unregistered-name page because that is
what the apex is, so the differential matched by construction and confirmed the finding.

Measured 2026-12-28: `dangle probe herokuapp.com` said "1 dangling", and a name inside the same zone
must still say so.
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import engine  # noqa: E402

FP = {"entries": [{"id": "fakeapp", "service": "Fake App", "suffixes": ["fakeapp.com"],
                   "suffix_contains": [], "class": "confirming", "claimable": True,
                   "claim_note": "names are first-come", "reference": "https://example.invalid",
                   "match": {"status": 404, "body_all": ["No such app"]}}]}


class ZoneRootTest(unittest.TestCase):
    def test_the_zone_root_is_flagged(self):
        match = engine._match_host_as_target("fakeapp.com", FP)
        self.assertTrue(match.get("matched_the_zone_itself"))

    def test_a_name_inside_the_zone_is_not_flagged(self):
        match = engine._match_host_as_target("thing.fakeapp.com", FP)
        self.assertFalse(match.get("matched_the_zone_itself"))
        self.assertEqual(match.get("matched_target"), "thing.fakeapp.com")

    def test_the_measured_channel_is_not_asked_about_the_zone_root(self):
        called = []

        def fetch(*args, **kwargs):
            called.append(args)
            raise AssertionError("the measured channel was asked about the provider's own name")

        record = {"host": "fakeapp.com", "verdict": engine.NOT_A_CANDIDATE, "reason": "zone root",
                  "decided_by": "fingerprint", "evidence": {"zone_root": True},
                  "dns": {"answered": True, "target": "fakeapp.com"}, "provider": {"id": "fakeapp"}}
        with mock.patch.object(engine, "_fingerprint_check", return_value=dict(record)):
            out = engine.check_host("fakeapp.com", FP, discover=True, discover_fetch=fetch)
        self.assertEqual(called, [])
        self.assertEqual(out["verdict"], engine.NOT_A_CANDIDATE)


if __name__ == "__main__":
    unittest.main()
