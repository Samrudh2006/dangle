#!/usr/bin/env python3
"""A name that does not exist is not "no CNAME into a takeover-prone provider".

Both sentences are true of an NXDOMAIN host, and only one of them is useful: the old one made a
reader think a check had been made against a name that was there. Found 2026-12-29 by typing
not-a-real-host.invalid into the live console as a stranger.
"""
from __future__ import annotations

import unittest
from unittest import mock

from dangle import engine


def chain(host, hops, target, status):
    return {"name": host, "hops": hops, "target": target, "target_status": status,
            "addresses": [], "resolver": "test", "answered": True}


class ApexNxdomain(unittest.TestCase):
    def setUp(self):
        self.fpdb = engine.load_fingerprints()

    def check(self, doc):
        # A negative verdict now needs a second attempt that agrees (D-29); these tests are about
        # what the engine does once the negative is confirmed, so the second attempt stands here
        # and tests/test_second_attempt.py covers what happens when it does not.
        with mock.patch.object(engine.dns, "cname_chain", return_value=doc), \
                mock.patch.object(engine, "_second_attempt",
                                  return_value={"stands": True, "status": "NXDOMAIN"}):
            return engine.check_host(doc["name"], self.fpdb, do_http=False)

    def test_a_name_that_is_not_there_says_so(self):
        doc = chain("gone.example.com",
                    [{"name": "gone.example.com", "status": "NXDOMAIN", "resolver": "t"}],
                    "gone.example.com", "NXDOMAIN")
        record = self.check(doc)
        self.assertEqual(record["verdict"], engine.NOT_A_CANDIDATE)
        self.assertEqual(record["reason"], "host_does_not_exist")
        self.assertIn("NXDOMAIN", record["evidence"]["dns_note"])

    def test_a_missing_target_after_a_real_cname_is_not_the_same_answer(self):
        # The host exists as a CNAME into a provider zone whose target is gone: that is the
        # finding path, and it must not be relabelled as a host that was never there.
        doc = chain("live.example.com",
                    [{"name": "live.example.com", "status": "CNAME", "target": "acme.github.io",
                      "resolver": "t"},
                     {"name": "acme.github.io", "status": "NXDOMAIN", "resolver": "t"}],
                    "acme.github.io", "NXDOMAIN")
        record = self.check(doc)
        self.assertNotEqual(record.get("reason"), "host_does_not_exist")

    def test_a_plain_host_keeps_the_old_sentence(self):
        doc = chain("example.com",
                    [{"name": "example.com", "status": "NOERROR", "addresses": ["1.2.3.4"],
                      "resolver": "t"}],
                    "example.com", "NOERROR")
        record = self.check(doc)
        self.assertEqual(record["verdict"], engine.NOT_A_CANDIDATE)
        self.assertEqual(record["reason"], "no_cname_into_a_takeover_prone_provider")


if __name__ == "__main__":
    unittest.main()
