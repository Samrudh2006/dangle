#!/usr/bin/env python3
"""A host that is itself a provider name is a candidate only when the zone answers absent names normally.

Measured 2027-01-02: 19 of the 29 positives dangle missed were hosts that are themselves a name inside
a provider's zone, with no CNAME to follow, so the CNAME path cannot see them at all. The evidence
available for that shape is DNS-level - the name is absent in a live zone - and it is only sound when
the zone also answers a label nobody registered with the same absence. Without that control a
wildcarded zone produces the signal for every name inside it.

So there are three answers here, not two, and the cases pin all of them:
  control absent too and the apex answers  -> candidate, with the DNS evidence recorded
  control resolves                          -> not a candidate; the zone is wildcarded
  control did not answer                    -> unverifiable, because cannot-decide is not a no
  provider entry not claimable              -> not a candidate, whatever the DNS says
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import engine  # noqa: E402

ZONE = "provider-example.com"
HOST = "nobody-here.provider-example.com"

FPDB = {"entries": [{
    "id": "provider-example", "service": "Example", "suffixes": [ZONE], "suffix_contains": [],
    "class": "nxdomain", "claimable": True, "claim_note": "anyone can register a name here",
    "match": {"status": [404], "body_all": ["not found"]},
}]}


def nxdomain(name):
    return {"name": name, "answered": True, "status": "NXDOMAIN", "records": [],
            "resolvers_asked": ["cloudflare"], "agreeing_resolvers": ["cloudflare"]}


def noerror(name, addresses=("1.2.3.4",)):
    return {"name": name, "answered": True, "status": "NOERROR",
            "records": [{"data": a, "type": 1} for a in addresses],
            "resolvers_asked": ["cloudflare"], "agreeing_resolvers": ["cloudflare"]}


def unanswered(name):
    return {"name": name, "answered": False, "status": None, "records": [],
            "resolvers_asked": ["cloudflare", "google"], "agreeing_resolvers": []}


class DirectNameInAProviderZone(unittest.TestCase):
    def setUp(self):
        self.original = engine.dns.query
        self.saved_sleep = engine.SECOND_ATTEMPT_DELAY
        engine.SECOND_ATTEMPT_DELAY = 0

    def tearDown(self):
        engine.dns.query = self.original
        engine.SECOND_ATTEMPT_DELAY = self.saved_sleep

    def stub(self, control, apex="NOERROR", fpdb=None):
        """Answer every query by name: the host is absent, the control and the apex as given."""
        original_chain = engine.dns.cname_chain

        def chain(name, timeout=8.0):
            return {"answered": True, "hops": [{"name": name, "status": "NXDOMAIN",
                                                "resolver": "cloudflare"}],
                    "target": None, "target_status": None, "addresses": []}

        def fake(name, rrtype=1, timeout=8.0, resolver=None, fresh=False):
            if name == HOST:
                return nxdomain(name)  # the second attempt at the host's own name
            if name == ZONE:
                return noerror(name) if apex == "NOERROR" else nxdomain(name)
            return control(name)

        engine.dns.cname_chain = chain
        engine.dns.query = fake
        try:
            return engine.check_host(HOST, fpdb or FPDB, do_http=False, timeout=2)
        finally:
            engine.dns.cname_chain = original_chain

    def test_the_control_being_absent_too_makes_it_a_candidate(self):
        record = self.stub(nxdomain)
        self.assertEqual(record["verdict"], engine.CANDIDATE, record)
        self.assertIn("absent in a live provider zone", record["reason"])
        control = record["evidence"]["direct_name_control"]
        self.assertTrue(control["absent_too"])
        self.assertEqual(control["status"], "NXDOMAIN")
        self.assertTrue(control["queried"].endswith("." + ZONE),
                        "the control has to be a label inside the same zone: %s" % control["queried"])
        self.assertIn("DNS-level evidence only", record["evidence"]["dns_note"])

    def test_a_wildcarded_zone_is_not_a_candidate(self):
        record = self.stub(lambda name: noerror(name))
        self.assertEqual(record["verdict"], engine.NOT_A_CANDIDATE, record)
        self.assertEqual(record["reason"], "host_does_not_exist")
        self.assertFalse(record["evidence"]["direct_name_control"]["absent_too"])

    def test_a_control_that_did_not_answer_is_not_a_no(self):
        record = self.stub(unanswered)
        self.assertEqual(record["verdict"], engine.UNVERIFIABLE, record)
        self.assertIn("did not answer", record["reason"])
        self.assertNotEqual(record["verdict"], engine.NOT_A_CANDIDATE)

    def test_a_provider_that_does_not_hand_out_names_is_not_a_candidate(self):
        closed = {"entries": [dict(FPDB["entries"][0], claimable=False)]}
        record = self.stub(nxdomain, fpdb=closed)
        self.assertEqual(record["verdict"], engine.NOT_A_CANDIDATE, record)
        self.assertEqual(record["reason"], "host_does_not_exist")


if __name__ == "__main__":
    unittest.main()
