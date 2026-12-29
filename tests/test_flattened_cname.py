#!/usr/bin/env python3
"""A resolver that flattens a CNAME must not turn a dangling record into "no CNAME".

A resolver is allowed to answer a CNAME query with the final name's addresses and no CNAME record.
Read as "the chain ends here", that becomes not_a_candidate - a decided verdict about a host whose
chain the run never saw. The addresses carry the final name as their owner, which is the evidence.
"""
from __future__ import annotations

import unittest
from unittest import mock

from dangle import dns, engine


def answer(name, rrtype, records, status="NOERROR"):
    return {"name": name, "type": dns.TYPE_NAMES.get(rrtype, str(rrtype)), "answered": True,
            "status": status, "records": records, "resolver": "test", "attempts": [],
            "raw_answer_count": len(records)}


def rec(name, data):
    return {"name": name, "data": data, "ttl": 60}


class FlattenedCname(unittest.TestCase):
    def fake_query(self, flatten_at, table):
        def query(name, rrtype=1, timeout=8.0, resolver=None, **kwargs):
            key = (name.lower(), rrtype)
            if key in table:
                return answer(name, rrtype, table[key])
            if rrtype == 5:
                return answer(name, 5, [])
            if rrtype == 1 and name == flatten_at:
                # The flattening: an A answer owned by another name, and no CNAME served.
                return answer(name, 1, [rec("acme.github.io", "185.199.108.153")])
            if rrtype in (1, 28):
                return answer(name, rrtype, [])
            return answer(name, rrtype, [], status="NXDOMAIN")
        return query

    def test_a_flattened_chain_finds_its_target(self):
        table = {("dangling.example.com", 5): []}
        with mock.patch.object(dns, "query", self.fake_query("dangling.example.com", table)):
            doc = dns.cname_chain("dangling.example.com")
        self.assertEqual(doc["hops"][0]["status"], "CNAME_NOT_SERVED")
        self.assertEqual(doc["hops"][0]["target"], "acme.github.io")
        self.assertEqual(doc["target"], "acme.github.io")

    def test_the_engine_asks_the_provider_it_found(self):
        table = {("dangling.example.com", 5): []}
        fpdb = engine.load_fingerprints()
        with mock.patch.object(dns, "query", self.fake_query("dangling.example.com", table)), \
             mock.patch.object(engine.dns, "query", self.fake_query("dangling.example.com", table)):
            record = engine.check_host("dangling.example.com", fpdb, do_http=False)
        # The provider is recognised, so the verdict is about the provider's answer, not about
        # a chain the run never saw.
        self.assertIn("github-pages", str(record.get("provider") or record.get("reason")))
        self.assertNotEqual(record.get("reason"), "no_cname_into_a_takeover_prone_provider")

    def test_an_ordinary_chain_is_unchanged(self):
        table = {("host.example.com", 5): [rec("host.example.com", "acme.github.io")],
                 ("acme.github.io", 5): [],
                 ("acme.github.io", 1): [rec("acme.github.io", "185.199.108.153")]}
        with mock.patch.object(dns, "query", self.fake_query("nothing.example.com", table)):
            doc = dns.cname_chain("host.example.com")
        self.assertEqual([h["status"] for h in doc["hops"]], ["CNAME", "NOERROR"])
        self.assertEqual(doc["target"], "acme.github.io")


if __name__ == "__main__":
    unittest.main()
