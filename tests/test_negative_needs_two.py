#!/usr/bin/env python3
"""A negative DNS answer has to survive a second resolver before it becomes a verdict.

Measured 2026-12-29: one undecidable row answered with an address 2 times in 20 and with nothing the
other 18, and the run that called it undecidable had asked once. The resolver used to return the first
answering resolver's NXDOMAIN, which made a verdict out of one observation.

These tests pin the shape of the fix: an answer with records costs one request and stands alone; a
negative answer is put to the next resolver; resolvers that disagree produce no answer at all rather
than the first one's.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import dns  # noqa: E402


def payload(status, answers=None):
    return {"Status": status, "Answer": answers or [], "_elapsed_ms": 1}


class QueryTest(unittest.TestCase):
    def setUp(self):
        dns._CACHE.clear()
        self.calls = []
        self.original = dns._query

    def tearDown(self):
        dns._query = self.original
        dns._CACHE.clear()

    def stub(self, by_resolver):
        def fake(name, rrtype, url, timeout):
            for resolver_name, resolver_url, _ in dns.RESOLVERS:
                if resolver_url == url:
                    self.calls.append(resolver_name)
                    return by_resolver(resolver_name)
            raise AssertionError("unknown resolver %s" % url)
        dns._query = fake

    def test_an_answer_with_records_costs_one_request(self):
        self.stub(lambda r: payload(0, [{"type": 1, "name": "example.com", "data": "1.2.3.4", "TTL": 60}]))
        result = dns.query("example.com", 1)
        self.assertEqual(result["status"], "NOERROR")
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(self.calls, ["cloudflare"])

    def test_a_negative_answer_is_put_to_a_second_resolver(self):
        self.stub(lambda r: payload(3))
        result = dns.query("nobody.example", 1)
        self.assertEqual(result["status"], "NXDOMAIN")
        self.assertEqual(result.get("agreeing_resolvers"), 2)
        self.assertEqual(result.get("resolvers_asked"), 2)
        self.assertEqual(self.calls, ["cloudflare", "google"])

    def test_a_resolver_that_disagrees_about_existence_produces_no_answer(self):
        self.stub(lambda r: payload(3) if r == "cloudflare" else payload(0))
        result = dns.query("flapping.example", 1)
        self.assertFalse(result["answered"])
        self.assertEqual(result["status"], "DISAGREEMENT")
        self.assertIn("disagree", result["reason"])

    def test_a_second_resolver_with_the_record_wins_over_a_negative(self):
        self.stub(lambda r: payload(3) if r == "cloudflare"
                  else payload(0, [{"type": 1, "name": "flapping.example", "data": "1.2.3.4", "TTL": 60}]))
        result = dns.query("flapping.example", 1)
        self.assertTrue(result["answered"])
        self.assertEqual(result["status"], "NOERROR")
        self.assertEqual(result["resolver"], "google")
        self.assertEqual(result["disagreement"], ["NXDOMAIN"])

    def test_the_one_resolver_form_still_asks_exactly_one(self):
        self.stub(lambda r: payload(3))
        result = dns.query("nobody.example", 1, resolver="google")
        self.assertEqual(self.calls, ["google"])
        self.assertEqual(result["status"], "NXDOMAIN")
        self.assertEqual(result["resolvers_asked"], 1)
        self.assertNotIn("agreeing_resolvers", result)


if __name__ == "__main__":
    unittest.main()
