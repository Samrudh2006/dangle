#!/usr/bin/env python3
"""The HTTP layer's resolver is not the resolver the verdicts rest on.

dangle decides by DNS over HTTPS and then fetches the page with urllib, which resolves through the
machine's own resolver. Measured 2026-12-29 (D-30): 2 of the 84 undecidable rows have addresses over
DoH and none from the machine, so the page was never fetched. Reported as "no_http_answer" that reads
as a host that did not answer, which is a statement about the host and not about this machine.
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import engine  # noqa: E402

CHAIN = {"name": "blog.example.com",
         "hops": [{"name": "blog.example.com", "status": "CNAME", "target": "someone.github.io",
                   "resolver": "test"},
                  {"name": "someone.github.io", "status": "NOERROR",
                   "addresses": ["185.199.108.153"], "resolver": "test"}],
         "target": "someone.github.io", "target_status": "NOERROR",
         "addresses": ["185.199.108.153"], "answered": True}


class LocalResolutionTest(unittest.TestCase):
    def setUp(self):
        self.fpdb = engine.load_fingerprints()

    def check(self, error, addresses=("185.199.108.153",)):
        chain = dict(CHAIN, addresses=list(addresses))
        payload = {"attempts": [{"url": "https://blog.example.com/", "status": None, "error": error}],
                   "chosen": {"url": "https://blog.example.com/", "status": None, "final_url": None,
                              "headers": {}, "body": "", "body_sha256": None, "body_bytes": 0,
                              "elapsed_ms": 1, "error": error, "error_class": "transport"},
                   "tls_error": None}
        with mock.patch.object(engine.dns, "cname_chain", return_value=chain), \
                mock.patch.object(engine, "_second_attempt",
                                  return_value={"stands": True, "status": "NXDOMAIN"}), \
                mock.patch.object(engine.http, "fetch_site", return_value=payload):
            return engine.check_host("blog.example.com", self.fpdb, do_http=True)

    # A host with no DoH address never reaches the fetch at all - the empty answer decides it first -
    # so the only case this branch can see is a name that resolves over DoH and not on this machine.

    def test_a_local_resolution_failure_says_the_name_resolves(self):
        record = self.check("URLError: <urlopen error [Errno -2] Name or service not known>")
        self.assertEqual(record["verdict"], engine.UNVERIFIABLE)
        self.assertIn("resolves over DoH", record["reason"])
        self.assertIn("machine's own resolver", record["reason"])
        self.assertIn("Name or service not known", record["evidence"]["local_resolution_failed"])

    def test_another_transport_error_keeps_the_old_wording(self):
        record = self.check("URLError: <urlopen error [Errno 111] Connection refused>")
        self.assertTrue(record["reason"].startswith("no_http_answer:"))
        self.assertNotIn("local_resolution_failed", record["evidence"])


if __name__ == "__main__":
    unittest.main()
