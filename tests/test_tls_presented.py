#!/usr/bin/env python3
"""The certificate is read, not trusted, and the reading is held to its own record.

The measurement exists because 84 rows the scan block could not decide left a question the page
could not answer: is the provider configured for the name at all? The answer comes from the
certificate the provider presents, which is a fact about its configuration and not about the page
behind it.

Two things here are easy to get wrong and are pinned: the wildcard rule (a leading-dot suffix makes
a one-label wildcard look like a two-label one, which is how the first pass counted 4 nytimes rows
as named by a certificate that does not name them), and the classifier's order (a chain that
verifies in this pass is not a certificate failure at all).
"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))
DATA = os.path.join(ROOT, "bench", "data")

import tls_presented  # noqa: E402


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        return json.load(fh)


class WildcardTest(unittest.TestCase):
    def test_a_wildcard_covers_one_label(self):
        self.assertTrue(tls_presented.names_the_host("www.example.com", ["*.example.com"]))

    def test_a_wildcard_does_not_cover_two_labels(self):
        # *.sbx.nytimes.com does not name www.asterix.sbx.nytimes.com, and the standard library's
        # hostname check agrees with this test.
        self.assertFalse(tls_presented.names_the_host(
            "www.asterix.sbx.nytimes.com", ["*.sbx.nytimes.com"]))

    def test_an_exact_name_is_covered(self):
        self.assertTrue(tls_presented.names_the_host("api.example.com", ["api.example.com"]))

    def test_the_apex_is_not_covered_by_its_wildcard(self):
        self.assertFalse(tls_presented.names_the_host("example.com", ["*.example.com"]))

    def test_a_different_zone_is_not_covered(self):
        self.assertFalse(tls_presented.names_the_host(
            "busfcaue3.buclusters.m-files.com", ["*.cloudvault.m-files.com"]))


class ClassifyTest(unittest.TestCase):
    def row(self, **kw):
        base = {"certificate": {"dns_names": ["*.example.com"]}, "verify_message": "Hostname mismatch"}
        base.update(kw)
        return base

    def test_a_certificate_that_does_not_name_the_host(self):
        self.assertEqual(tls_presented.classify(
            self.row(host_named_by_the_certificate=False)), "the certificate does not name the host")

    def test_a_chain_that_verifies_is_not_a_certificate_failure(self):
        self.assertEqual(tls_presented.classify(
            self.row(verify_message=None, host_named_by_the_certificate=True)),
            "the chain verifies in this pass; the obstacle is something else")

    def test_a_handshake_that_never_happened(self):
        self.assertEqual(tls_presented.classify({"host": "x", "error": "gaierror: no address"}),
                         "the provider did not complete a handshake")

    def test_an_expired_certificate_that_names_the_host_is_its_own_cause(self):
        self.assertEqual(tls_presented.classify(
            self.row(verify_message="certificate has expired", host_named_by_the_certificate=True)),
            "the certificate names the host but has expired")


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.doc = load("tls-presented.json")

    def test_the_groups_add_up_to_the_rows(self):
        self.assertEqual(sum(g["count"] for g in self.doc["groups"].values()), self.doc["rows"])

    def test_every_group_count_is_the_examples_and_the_providers_added_up(self):
        for label, group in self.doc["groups"].items():
            self.assertEqual(group["count"], sum(group["providers"].values()), label)

    def test_the_presented_names_are_the_rows_that_do_not_name_the_host(self):
        self.assertEqual(sum(self.doc["presented_names"].values()),
                         self.doc["groups"]["the certificate does not name the host"]["count"])

    def test_every_row_that_does_not_name_the_host_says_why(self):
        for host, row in self.doc["hosts"].items():
            if row.get("host_named_by_the_certificate") is False:
                self.assertIn("Hostname mismatch", row.get("verify_message") or "", host)
                self.assertTrue((row.get("certificate") or {}).get("dns_names"), host)

    def test_the_page_sentences_name_keys_the_record_has(self):
        for name in ("*.cloudvault.m-files.com", "*.testcloud.m-files.com"):
            self.assertIn(name, self.doc["presented_names"])

    def test_the_verdicts_did_not_move(self):
        # The measurement reads the handshake; it must not re-decide a row.
        field = load("field-cnames.json")
        unverifiable = {r["host"] for r in field["scan"]["rows"] if r.get("verdict") == "unverifiable"}
        self.assertEqual(set(self.doc["hosts"]), unverifiable)


if __name__ == "__main__":
    unittest.main()
