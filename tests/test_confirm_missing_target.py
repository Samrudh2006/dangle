#!/usr/bin/env python3
"""The second opinion a finding needs, tested against resolvers that answer on cue.

D-12: a finding is what the verification step would confirm. The function that asks the
second resolver is the one place that decides whether a single observation becomes a
finding, so its three questions and its three outcomes are pinned here - both resolvers
agreeing, one disagreeing, and only one being askable (which is where a browser lands,
because one of the two DoH endpoints sends no CORS header).
"""
from __future__ import annotations

import unittest
from unittest import mock

from dangle import dns, verify


def answers(table):
    """A fake dns.query: the table maps (name, rrtype, resolver) to an answer."""
    def fake(name, rrtype=1, timeout=8.0, resolver=None):
        key = (name.lower(), rrtype, resolver)
        if key in table:
            return table[key]
        return {"name": name, "answered": True, "status": "NXDOMAIN", "records": [], "resolver": resolver}
    return fake


def cname_answer(target, resolver):
    return {"name": "x", "answered": True, "status": "NOERROR",
            "records": [{"name": "x", "data": target, "ttl": 60}], "resolver": resolver}


def empty_answer(resolver):
    return {"name": "x", "answered": True, "status": "NOERROR", "records": [], "resolver": resolver}


def address_answer(resolver):
    return {"name": "x", "answered": True, "status": "NOERROR",
            "records": [{"name": "x", "data": "203.0.113.9", "ttl": 60}], "resolver": resolver}


HOST = "app.example.com"
TARGET = "acme-app.azurewebsites.net"


class SecondOpinionTests(unittest.TestCase):
    def run_confirm(self, table, resolvers=("google", "cloudflare")):
        with mock.patch.object(dns, "query", answers(table)):
            return verify.confirm_missing_target(HOST, TARGET, resolvers=list(resolvers))

    def test_two_resolvers_agreeing_confirm_it(self):
        table = {}
        for r in ("google", "cloudflare"):
            table[(HOST, 5, r)] = cname_answer(TARGET, r)
            table[(TARGET, 1, r)] = empty_answer(r)
        got = self.run_confirm(table)
        self.assertEqual(got["verdict"], "confirmed", got["why"])
        self.assertEqual(set(got["resolvers"]), {"google", "cloudflare"})

    def test_a_target_that_still_has_an_address_is_not_confirmed(self):
        table = {}
        for r in ("google", "cloudflare"):
            table[(HOST, 5, r)] = cname_answer(TARGET, r)
            table[(TARGET, 1, r)] = address_answer(r)
        got = self.run_confirm(table)
        self.assertEqual(got["verdict"], "not_confirmed")
        self.assertIn("did not confirm", got["why"])

    def test_a_zone_that_answers_its_unregistered_names_is_not_confirmed(self):
        # The control question: if names nobody registered answer too, the zone is not
        # telling us anything about this name.
        table = {}
        for r in ("google", "cloudflare"):
            table[(HOST, 5, r)] = cname_answer(TARGET, r)
            table[(TARGET, 1, r)] = empty_answer(r)
        fake = answers(table)

        def zone_answers_everything(name, rrtype=1, timeout=8.0, resolver=None):
            if name.startswith("dangle-confirm-"):
                return {"name": name, "answered": True, "status": "NOERROR", "records": [], "resolver": resolver}
            return fake(name, rrtype, timeout, resolver)

        with mock.patch.object(dns, "query", zone_answers_everything):
            got = verify.confirm_missing_target(HOST, TARGET, resolvers=["google", "cloudflare"])
        self.assertEqual(got["verdict"], "not_confirmed")

    def test_one_resolver_is_single_source_not_a_finding(self):
        table = {}
        for r in ("google", "cloudflare"):
            table[(HOST, 5, r)] = cname_answer(TARGET, r)
            table[(TARGET, 1, r)] = empty_answer(r)
        fake = answers(table)

        def only_google(name, rrtype=1, timeout=8.0, resolver=None):
            if resolver == "cloudflare":
                return {"name": name, "answered": False, "status": "UNANSWERED", "records": [],
                        "resolver": None}
            return fake(name, rrtype, timeout, resolver)

        with mock.patch.object(dns, "query", only_google):
            got = verify.confirm_missing_target(HOST, TARGET, resolvers=["google", "cloudflare"])
        self.assertEqual(got["verdict"], "single_source")
        self.assertIn("never put twice", got["why"])

    def test_a_host_that_no_longer_points_at_the_target_is_not_confirmed(self):
        table = {}
        for r in ("google", "cloudflare"):
            table[(HOST, 5, r)] = cname_answer("something-else.example.net", r)
            table[(TARGET, 1, r)] = empty_answer(r)
        got = self.run_confirm(table)
        self.assertEqual(got["verdict"], "not_confirmed")

    def test_no_separate_target_cannot_be_confirmed(self):
        got = verify.confirm_missing_target(HOST, HOST, resolvers=["google", "cloudflare"])
        self.assertEqual(got["verdict"], "not_confirmed")


if __name__ == "__main__":
    unittest.main()
