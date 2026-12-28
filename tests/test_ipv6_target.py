#!/usr/bin/env python3
"""A target that answers only over IPv6 is a live target, not a name with nothing.

Both the chain follower and the second opinion asked only for A records. An AAAA-only
target therefore looked exactly like the state a finding is built on - NoError, no
address - and both resolvers would have agreed, because both were asked the same narrow
question. That is the shape of a false positive this tool cannot afford.
"""
from __future__ import annotations

import unittest
from unittest import mock

from dangle import dns, engine, verify


def chain(hops, target, status, addresses):
    return {"name": hops[0]["name"], "hops": hops, "target": target, "target_status": status,
            "addresses": addresses, "resolver": "test", "answered": True}


class ChainAsksForBothFamilies(unittest.TestCase):
    def test_the_chain_follower_asks_for_aaaa_too(self):
        asked = []

        def fake_query(name, rrtype=1, timeout=8.0, resolver=None):
            asked.append(rrtype)
            if rrtype == 5 and name == "blog.example.com":
                return {"name": name, "answered": True, "status": "NOERROR",
                        "records": [{"name": name, "data": "acme.github.io", "ttl": 60}], "resolver": "t"}
            if rrtype == 28:
                return {"name": name, "answered": True, "status": "NOERROR",
                        "records": [{"name": name, "data": "2001:db8::1", "ttl": 60}], "resolver": "t"}
            return {"name": name, "answered": True, "status": "NOERROR", "records": [], "resolver": "t"}

        with mock.patch.object(dns, "query", fake_query):
            got = dns.cname_chain("blog.example.com", timeout=1.0)
        self.assertIn(28, asked)
        self.assertEqual(got["addresses"], ["2001:db8::1"])


class EngineTreatsAnIpv6TargetAsLive(unittest.TestCase):
    def test_an_aaaa_only_target_is_not_a_finding(self):
        fpdb = engine.load_fingerprints()
        hops = [{"name": "blog.example.com", "status": "CNAME", "target": "acme.github.io", "resolver": "t"},
                {"name": "acme.github.io", "status": "NOERROR", "addresses": ["2001:db8::1"], "resolver": "t"}]
        doc = chain(hops, "acme.github.io", "NOERROR", ["2001:db8::1"])
        with mock.patch.object(engine.dns, "cname_chain", return_value=doc):
            record = engine.check_host("blog.example.com", fpdb, do_http=False)
        self.assertNotEqual(record["verdict"], engine.FINDING)
        self.assertNotEqual(record["verdict"], engine.DEAD)


class SecondOpinionAsksForBothFamilies(unittest.TestCase):
    def test_an_aaaa_only_target_is_not_confirmed_empty(self):
        def fake_query(name, rrtype=1, timeout=8.0, resolver=None):
            if rrtype == 5:
                return {"name": name, "answered": True, "status": "NOERROR",
                        "records": [{"name": name, "data": "acme.github.io", "ttl": 60}], "resolver": resolver}
            if rrtype == 28:
                return {"name": name, "answered": True, "status": "NOERROR",
                        "records": [{"name": name, "data": "2001:db8::1", "ttl": 60}], "resolver": resolver}
            return {"name": name, "answered": True, "status": "NOERROR", "records": [], "resolver": resolver}

        with mock.patch.object(dns, "query", fake_query):
            got = verify.confirm_missing_target("blog.example.com", "acme.github.io",
                                                resolvers=["google", "cloudflare"])
        self.assertEqual(got["verdict"], "not_confirmed")
        for name, result in got["resolvers"].items():
            self.assertFalse(result["target_empty"], name)


if __name__ == "__main__":
    unittest.main()
