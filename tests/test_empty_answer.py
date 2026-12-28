#!/usr/bin/env python3
"""The empty-answer rule is only sound if no live name answers empty.

The engine calls a CNAME target that answers NOERROR with no address a dead record. The
record behind that rule has to keep the property that makes it true: every name known to
serve a real site answers with at least one address. If one ever does not, the rule is
wrong and this fails instead of the tool quietly calling a live record dead.
"""
from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "bench", "data")


class EmptyAnswerTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(DATA, "empty-answer-signal.json"), encoding="utf-8") as fh:
            self.record = json.load(fh)

    def test_no_live_name_answers_empty(self):
        for row in self.record["rows"]:
            if row["kind"] == "live":
                self.assertGreater(row["addresses"], 0, "%s serves a site but answered empty" % row["name"])

    def test_the_rule_is_recorded_as_sound_only_when_it_is(self):
        live = [r for r in self.record["rows"] if r["kind"] == "live"]
        self.assertEqual(self.record["rule_sound"], all(r["addresses"] for r in live))

    def test_the_three_kinds_are_all_present(self):
        kinds = {row["kind"] for row in self.record["rows"]}
        self.assertEqual(kinds, {"live", "deleted", "random"})


if __name__ == "__main__":
    unittest.main()
