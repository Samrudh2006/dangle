"""A CNAME target that is the provider's own zone root is not a name inside the zone.

find.uniplaces.com CNAMEs to unbouncepages.com, Unbounce's own apex. Nobody can claim that name at
Unbounce - customers get <name>.unbouncepages.com - and the tool reported it as a dangling finding,
confirmed by the measured channel, because the apex serves the same 404 page an unregistered name
gets. The record already called it weak ("only a generic not-found page matched") and the live run
promoted it to a finding. Measured 2026-12-28.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import engine  # noqa: E402

FP = {"entries": [{"id": "fakeapp", "service": "Fake App", "suffixes": ["fakeapp.com"],
                   "suffix_contains": [], "class": "confirming", "claimable": True,
                   "match": {"status": 404, "body_all": ["No such app"]}}]}


def chain(target):
    return {"answered": True, "target": target,
            "hops": [{"name": "host.example.com", "status": "CNAME", "target": target},
                     {"name": target, "status": "NOERROR"}]}


class ApexTargetTest(unittest.TestCase):
    def test_a_target_at_the_zone_root_is_not_a_provider_match(self):
        self.assertIsNone(engine.match_provider(chain("fakeapp.com"), FP))

    def test_a_target_inside_the_zone_is_still_a_provider_match(self):
        match = engine.match_provider(chain("thing.fakeapp.com"), FP)
        self.assertIsNotNone(match)
        self.assertEqual(match.get("id"), "fakeapp")


if __name__ == "__main__":
    unittest.main()
