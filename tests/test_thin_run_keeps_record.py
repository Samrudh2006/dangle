#!/usr/bin/env python3
"""A run that enumerated nothing must leave the record exactly as it was.

On 2026-12-28 a second adobe run found zero hosts - both certificate sources answered
nothing - and the record it wrote kept the scan block but rebuilt the examples list as
empty and moved measured_at forward. Both are the same failure: the record claimed a
measurement that did not happen. This drives the script with a stub enumerator and
requires what is on disk to stay put.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))
SPEC = importlib.util.spec_from_file_location("field_cnames",
                                              os.path.join(ROOT, "bench", "field_cnames.py"))
field_cnames = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(field_cnames)


class ThinRunTest(unittest.TestCase):
    def setUp(self):
        self.dir = mkcase()
        self.out = os.path.join(self.dir, "field-cnames.json")
        self.before = {
            "measured_at": "2026-12-28T02:56:30Z",
            "domains": [{"domain": "example.com", "hosts": 100, "hosts_with_a_cname": 10,
                         "hosts_into_a_provider": 2, "providers": ["fastly"], "sources": []}],
            "hosts": 100, "hosts_with_a_cname": 10, "hosts_into_a_provider": 2,
            "per_thousand": 20.0, "providers": ["fastly"],
            "examples": [{"host": "a.example.com", "targets": ["x.fastly.net"],
                          "provider": "fastly", "answered": True}],
            "seconds": 1.0,
        }
        with open(self.out, "w", encoding="utf-8") as fh:
            json.dump(self.before, fh, indent=1)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_with(self, hosts):
        stub = {"hosts": hosts, "sources": [{"source": "crt.sh", "ok": not hosts, "count": len(hosts)}]}
        with mock.patch.object(field_cnames.enum_mod, "enumerate_domain", return_value=stub):
            field_cnames.main(["--domain", "example.com", "--out", self.out])

    def test_a_refusal_does_not_relabel_a_domain_that_was_measured(self):
        # verywellfamily.com was refused twice, enumerated on the third attempt, and then
        # appeared both as a measured company and as an undecided one.
        before = json.load(open(self.out, encoding="utf-8"))
        before["domains"][0]["domain"] = "measured.example"
        before["attempted"] = [{"domain": "measured.example", "at": "2026-12-28T00:00:00Z",
                                "why": "every certificate source refused: crt.sh http_502"}]
        with open(self.out, "w", encoding="utf-8") as fh:
            json.dump(before, fh, indent=1)
        stub = {"hosts": [], "sources": [{"source": "crt.sh", "ok": False, "error": "http_429"}]}
        with mock.patch.object(field_cnames.enum_mod, "enumerate_domain", return_value=stub):
            field_cnames.main(["--domain", "measured.example", "--out", self.out])
        with open(self.out, encoding="utf-8") as fh:
            after = json.load(fh)
        self.assertEqual(after["attempted"], [])
        self.assertEqual([b["domain"] for b in after["domains"]], ["measured.example"])

    def test_a_run_without_scan_keeps_the_scan_block(self):
        # Measured 2026-12-28: a two-domain enumeration run without --scan rewrote the
        # record with no scan block, taking 654 scanned rows, their verdicts and the
        # withheld finding with it. Enumeration and scanning are separate questions.
        before = json.load(open(self.out, encoding="utf-8"))
        before["scan"] = {"hosts": 3, "candidates": 3, "unscanned": 0,
                          "rows": [{"host": "a.example.com", "verdict": "claimed"}],
                          "verdicts": {"claimed": 1}}
        with open(self.out, "w", encoding="utf-8") as fh:
            json.dump(before, fh, indent=1)
        stub = {"hosts": ["a.example.com", "b.example.com"],
                "sources": [{"source": "crt.sh", "ok": True, "count": 2}]}
        with mock.patch.object(field_cnames.enum_mod, "enumerate_domain", return_value=stub), \
                mock.patch.object(field_cnames, "cname_of",
                                  return_value={"host": "h", "targets": [], "provider": None}):
            field_cnames.main(["--domain", "example.com", "--out", self.out])
        with open(self.out, encoding="utf-8") as fh:
            after = json.load(fh)
        self.assertEqual(after["scan"]["rows"], before["scan"]["rows"])
        self.assertEqual(after["scan"]["hosts"], 3)

    def test_a_refused_domain_is_recorded_as_undecided_not_as_a_zero_host_company(self):
        # A domain whose enumeration the sources refused is not a company with no
        # hostnames. Recorded as an empty block it would enter the company count and
        # dilute a rate over a population nothing measured there.
        stub = {"hosts": [], "sources": [
            {"source": "certspotter", "ok": False, "error": "http_403", "count": 0},
            {"source": "crt.sh", "ok": False, "error": "http_502", "count": 0}]}
        with mock.patch.object(field_cnames.enum_mod, "enumerate_domain", return_value=stub):
            field_cnames.main(["--domain", "refused.example", "--out", self.out])
        with open(self.out, encoding="utf-8") as fh:
            after = json.load(fh)
        self.assertEqual([a["domain"] for a in after["attempted"]], ["refused.example"])
        self.assertIn("http_403", after["attempted"][0]["why"])
        self.assertIn("http_502", after["attempted"][0]["why"])
        self.assertEqual(after["domains"], self.before["domains"])
        self.assertEqual(after["measured_at"], self.before["measured_at"])

    def test_a_run_with_no_hosts_keeps_the_timestamp_and_the_examples(self):
        self.run_with([])
        with open(self.out, encoding="utf-8") as fh:
            after = json.load(fh)
        self.assertEqual(after["measured_at"], self.before["measured_at"])
        self.assertEqual(after["examples"], self.before["examples"])
        self.assertEqual(after["domains"], self.before["domains"])

    def test_a_partial_scan_asks_about_hosts_it_has_not_asked_about(self):
        # Two runs with a small --max-scan used to re-scan the same candidates and never
        # reach the rest, so a domain's coverage never grew past the first slice.
        stub_hosts = ["a.example.com", "b.example.com", "c.example.com"]
        asked = []

        def fake_scan(hosts, fpdb, concurrency=8, timeout=10.0, discover=False):
            asked.extend(hosts)
            return [{"host": h, "verdict": "claimed", "reason": "test", "decided_by": "test"}
                    for h in hosts]

        stub = {"hosts": stub_hosts, "sources": [{"source": "crt.sh", "ok": True, "count": 3}]}

        def fake_cname(host, fpdb, timeout):
            return {"host": host, "targets": ["x.fastly.net"], "provider": "fastly", "answered": True}

        with mock.patch.object(field_cnames.enum_mod, "enumerate_domain", return_value=stub), \
                mock.patch.object(field_cnames, "cname_of", side_effect=fake_cname), \
                mock.patch.object(field_cnames.engine, "scan", side_effect=fake_scan):
            field_cnames.main(["--domain", "example.com", "--out", self.out, "--scan", "--max-scan", "2"])
            field_cnames.main(["--domain", "example.com", "--out", self.out, "--scan", "--max-scan", "2"])
        self.assertEqual(asked, stub_hosts)

    def test_a_run_that_did_measure_moves_the_timestamp(self):
        self.run_with(["one.example.com"])
        with open(self.out, encoding="utf-8") as fh:
            after = json.load(fh)
        self.assertNotEqual(after["measured_at"], self.before["measured_at"])


if __name__ == "__main__":
    unittest.main()
