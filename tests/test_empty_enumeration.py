"""Zero names from the certificate sources is two different facts.

A source that answered and returned nothing measured a domain with no certificates. A source that
refused measured nothing at all. The first is a zero, the second is undecided, and writing one as
the other is a claim about the domain the run never made - measured 2026-12-28, when amzndns.com
came back labelled "every certificate source refused:" with an empty list of refusals.

This is a standing rule of the record, and it lives in a function so it can be tested instead of
being a paragraph inside a loop.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "bench"))

spec = importlib.util.spec_from_file_location("field_cnames", os.path.join(ROOT, "bench", "field_cnames.py"))
field = importlib.util.module_from_spec(spec)
spec.loader.exec_module(field)


class EmptyEnumerationTest(unittest.TestCase):
    def test_a_source_that_answered_and_found_nothing_is_a_measured_zero(self):
        kind, entry = field.classify_empty_enumeration(
            "quiet.example", [{"source": "crt.sh", "ok": True, "count": 0},
                              {"source": "certspotter", "ok": True, "count": 0}], "t")
        self.assertEqual(kind, "empty")
        self.assertEqual(entry["sources"], ["crt.sh", "certspotter"])
        self.assertNotIn("why", entry)

    def test_every_source_refusing_is_undecided_with_the_reason(self):
        kind, entry = field.classify_empty_enumeration(
            "refused.example", [{"source": "crt.sh", "ok": False, "status": 429},
                                {"source": "certspotter", "ok": False, "error": "timeout"}], "t")
        self.assertEqual(kind, "attempted")
        self.assertIn("every certificate source refused", entry["why"])
        self.assertIn("crt.sh 429", entry["why"])
        self.assertIn("certspotter timeout", entry["why"])

    def test_one_refusal_beside_one_answer_is_undecided(self):
        kind, _ = field.classify_empty_enumeration(
            "mixed.example", [{"source": "crt.sh", "ok": True, "count": 0},
                              {"source": "certspotter", "ok": False, "status": 503}], "t")
        self.assertEqual(kind, "attempted")


if __name__ == "__main__":
    unittest.main()
