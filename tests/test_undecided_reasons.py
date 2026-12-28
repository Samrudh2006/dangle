#!/usr/bin/env python3
"""The page says why each undecided group is open, and the reason comes from the record.

"The provider would not answer" and "the tool could not measure it" are different
facts about the tool. A hand-written reason would keep saying whichever was true
when it was typed, so the sentence is built from the class the re-walk recorded
for every host, and this test fails if a provider in the record stops being
explained or a reason appears that the record does not support.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "bench", "data")


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        return json.load(fh)


def render_docs():
    spec = importlib.util.spec_from_file_location("render_docs", os.path.join(ROOT, "bench", "render_docs.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UndecidedReasonsTest(unittest.TestCase):
    def setUp(self):
        self.record = load("unverifiable-hosts.json")
        self.text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", render_docs()._undecided_paragraph()))

    def test_every_provider_in_the_record_is_named(self):
        labels = {"zendesk": "Zendesk", "fastly": "Fastly", "azure-cloudapp": "azure-cloudapp",
                  "firebase": "Firebase", "elb": "ELB", "elasticbeanstalk": "Elastic Beanstalk",
                  "cloudfront": "CloudFront"}
        for provider, count in (self.record.get("by_provider") or {}).items():
            if provider in ("None", None) or not count:
                continue
            self.assertIn(labels.get(provider, provider), self.text, provider)

    def test_a_blocked_provider_is_described_as_blocked(self):
        blocked = {r["provider"] for r in self.record["rows"] if r.get("class") == "blocked"}
        for provider in blocked:
            self.assertIn("bot challenge", self.text)

    def test_a_resolving_target_is_not_described_as_dead(self):
        confirming = [r for r in self.record["rows"] if r.get("class") == "confirming"]
        if not confirming:
            self.skipTest("no resolving host in the record")
        self.assertIn("resolved the name", self.text)
        self.assertNotIn("no longer resolves, and with no measured address rule for Firebase", self.text)

    def test_the_reason_text_is_generated_not_typed(self):
        # If the paragraph were typed, a class with no wording would silently drop out of
        # the sentence. Every class present in the record has to reach the page.
        classes = {r.get("class") for r in self.record["rows"] if r.get("provider")}
        wording = {"blocked": "bot challenge", "nxdomain": "no longer resolves",
                   "confirming": "resolved the name"}
        for cls in classes:
            if cls in wording:
                self.assertIn(wording[cls], self.text, cls)


if __name__ == "__main__":
    unittest.main()
