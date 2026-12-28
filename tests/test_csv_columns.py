"""The CSV's cname_target column means a CNAME target, or it means nothing.

It held the end of the chain, and for a host with no CNAME that end is the host itself, so every
clean host came out of the CSV as a CNAME pointing at itself - the very shape the engine reports as
a defect when it sees it in DNS. Measured 2026-12-28 on a three-host run: example.com, which has no
CNAME, was written with cname_target=example.com.
"""
from __future__ import annotations

import csv
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import report  # noqa: E402


def doc_with(results):
    return {"results": results}


def row(host, verdict, hops, target):
    return {"host": host, "verdict": verdict, "reason": "r", "checked_at": "t",
            "provider": {}, "http": {},
            "dns": {"hops": hops, "target": target}}


class CsvColumnsTest(unittest.TestCase):
    def parse(self, doc):
        text = report.render_csv(doc)
        rows = list(csv.DictReader(io.StringIO(text)))
        return rows

    def test_a_host_with_no_cname_has_no_cname_target(self):
        rows = self.parse(doc_with([row("example.com", "not_a_candidate",
                                        [{"name": "example.com", "status": "NOERROR"}], "example.com")]))
        self.assertEqual(rows[0]["cname_target"], "")
        self.assertEqual(rows[0]["chain_target"], "example.com")

    def test_a_chain_keeps_its_last_cname_and_its_end(self):
        hops = [{"name": "a.example.com", "status": "CNAME", "target": "b.example.net"},
                {"name": "b.example.net", "status": "CNAME", "target": "c.example.org"},
                {"name": "c.example.org", "status": "NOERROR"}]
        rows = self.parse(doc_with([row("a.example.com", "dangling", hops, "c.example.org")]))
        self.assertEqual(rows[0]["cname_target"], "c.example.org")
        self.assertEqual(rows[0]["chain_target"], "c.example.org")

    def test_every_row_has_the_same_columns(self):
        rows = self.parse(doc_with([
            row("a.example.com", "dangling", [{"status": "CNAME", "target": "b.example.net"}], "b.example.net"),
            row("example.com", "not_a_candidate", [], "example.com")]))
        self.assertEqual(len(rows), 2)
        self.assertEqual(set(rows[0].keys()), set(rows[1].keys()))
        self.assertIn("chain_target", rows[0])


if __name__ == "__main__":
    unittest.main()
