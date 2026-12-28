#!/usr/bin/env python3
"""A chain that never ends is unverifiable, not "no CNAME into a provider".

Before this, a CNAME loop fell through to "not_a_candidate, no_cname_into_a_takeover_
prone_provider": a decided verdict, and a false statement about a host that has two
CNAMEs and a loop between them. The engine said the tool had looked and found nothing,
when what it had found was a broken record.
"""
from __future__ import annotations

import unittest
from unittest import mock

from dangle import engine


def chain(hops, target, status):
    return {"name": hops[0]["name"], "hops": hops, "target": target, "target_status": status,
            "addresses": [], "resolver": "test", "answered": True}


class ChainEndTests(unittest.TestCase):
    def setUp(self):
        self.fpdb = engine.load_fingerprints()

    def run_chain(self, doc):
        with mock.patch.object(engine.dns, "cname_chain", return_value=doc):
            return engine.check_host(doc["name"], self.fpdb, do_http=False)

    def test_a_loop_is_unverifiable_and_says_so(self):
        hops = [{"name": "a.example.com", "status": "CNAME", "target": "b.example.com", "resolver": "t"},
                {"name": "b.example.com", "status": "CNAME", "target": "a.example.com", "resolver": "t"},
                {"name": "a.example.com", "note": "loop"}]
        record = self.run_chain(chain(hops, "a.example.com", None))
        self.assertEqual(record["verdict"], engine.UNVERIFIABLE)
        self.assertIn("loops back on itself", record["reason"])
        self.assertIn("a.example.com", record["reason"])

    def test_a_chain_that_runs_out_of_hops_is_unverifiable(self):
        hops = [{"name": "a.example.com", "status": "CNAME", "target": "b.example.com", "resolver": "t"}]
        record = self.run_chain(chain(hops, "b.example.com", "TOO_MANY_HOPS"))
        self.assertEqual(record["verdict"], engine.UNVERIFIABLE)
        self.assertIn("did not end", record["reason"])

    def test_a_cname_that_points_at_itself_is_unverifiable(self):
        # Broken, and still a CNAME: "no CNAME into a provider" is false about it.
        hops = [{"name": "a.example.com", "status": "CNAME", "target": "a.example.com", "resolver": "t"}]
        record = self.run_chain(chain(hops, "a.example.com", "NOERROR"))
        self.assertEqual(record["verdict"], engine.UNVERIFIABLE)
        self.assertIn("points at the name itself", record["reason"])

    def test_a_host_with_no_cname_is_still_not_a_candidate(self):
        hops = [{"name": "www.example.com", "status": "NOERROR", "addresses": ["203.0.113.1"],
                 "resolver": "t"}]
        record = self.run_chain(chain(hops, "www.example.com", "NOERROR"))
        self.assertEqual(record["verdict"], engine.NOT_A_CANDIDATE)
        self.assertEqual(record["reason"], "no_cname_into_a_takeover_prone_provider")


if __name__ == "__main__":
    unittest.main()
