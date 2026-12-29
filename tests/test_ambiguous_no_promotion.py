#!/usr/bin/env python3
"""A differential that cannot tell an unclaimed page from a missing one is not a finding.

Measured 2026-12-29: partnerships.uniplaces.com CNAMEs to an unbounce page and returns 404 with
"The requested URL was not found on this server." A random unregistered label at unbouncepages.com
returns the same 404, byte for byte, from the same Cloudflare addresses. The fingerprint table had
already said so - its class is "ambiguous", with the reason "only a generic not-found page matched; a
live site with a missing page looks the same" - and the measured channel overrode it and called the
row dangling.

These tests pin the rule: the table's own warning outranks a match that cannot distinguish the cases.
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import discover, engine  # noqa: E402

HOST = "partnerships.example.com"
TARGET = "6de348d4903240ed9ead8b5104605653.unbouncepages.com"
CHAIN = {"name": HOST, "hops": [{"name": HOST, "status": "CNAME", "target": TARGET, "resolver": "t"},
                                {"name": TARGET, "status": "NOERROR",
                                 "addresses": ["104.18.34.21"], "resolver": "t"}],
         "target": TARGET, "target_status": "NOERROR", "addresses": ["104.18.34.21"], "answered": True}
BODY = "<html>The requested URL was not found on this server.</html>"


def http_404():
    return {"attempts": [{"url": "https://%s/" % HOST, "status": 404, "error": None}],
            "chosen": {"url": "https://%s/" % HOST, "status": 404, "final_url": "https://%s/" % HOST,
                       "headers": {}, "body": BODY, "body_sha256": "0" * 64, "body_bytes": len(BODY),
                       "elapsed_ms": 1, "error": None, "error_class": None},
            "tls_error": None}


class AmbiguousTest(unittest.TestCase):
    def setUp(self):
        self.fpdb = engine.load_fingerprints()

    def run_check(self, decision):
        measured = {"decision": decision, "unregistered": [{"status": 404, "body_sha256": "0" * 64}],
                    "control": [], "host": {"status": 404, "body_sha256": "0" * 64}}
        with mock.patch.object(engine.dns, "cname_chain", return_value=CHAIN), \
                mock.patch.object(engine.http, "fetch_site", return_value=http_404()), \
                mock.patch.object(discover, "measure", return_value=measured):
            return engine.check_host(HOST, self.fpdb, do_http=True, discover=True)

    def test_a_match_at_an_ambiguous_provider_stays_a_candidate(self):
        record = self.run_check(discover.MATCH)
        self.assertEqual(record["verdict"], engine.CANDIDATE)
        self.assertIn("ambiguous", record["reason"])
        self.assertEqual(record["evidence"]["table_answer"]["verdict"], engine.CANDIDATE)

    def test_the_table_answer_is_kept_in_the_evidence(self):
        record = self.run_check(discover.MATCH)
        self.assertEqual(record["evidence"]["discovery"]["decision"], discover.MATCH)


if __name__ == "__main__":
    unittest.main()
