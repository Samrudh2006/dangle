#!/usr/bin/env python3
"""The count of inconclusive fingerprints has to be the list the page names, not a second opinion."""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))
sys.path.insert(0, ROOT)

import render_docs  # noqa: E402


class DecidableTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "bench", "data", "fingerprint-decidable.json"), encoding="utf-8") as fh:
            self.doc = json.load(fh)

    def test_the_count_is_the_list(self):
        self.assertEqual(self.doc["undecidable"],
                         len(self.doc["silent_zone"]) + len(self.doc["answers_any_name"]))

    def test_the_reasons_add_up_to_the_count(self):
        self.assertEqual(sum(self.doc["by_reason"].values()), self.doc["undecidable"])

    def test_the_page_names_the_same_providers_the_record_counts(self):
        # The facts page lists these providers one by one; if the two ever disagree, the count is
        # about a list nobody is reading.
        named = render_docs._refusal_providers()
        self.assertEqual(len(named), self.doc["undecidable"])
        self.assertEqual({zone for zone, _ in named},
                         set(self.doc["silent_zone"]) | set(self.doc["answers_any_name"]))


if __name__ == "__main__":
    unittest.main()
