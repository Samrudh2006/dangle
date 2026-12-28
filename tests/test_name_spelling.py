#!/usr/bin/env python3
"""A DNS name has more than one spelling, and the table has to match all of them.

DNS names are case-insensitive and the canonical form ends in a root dot, so a resolver
may answer `ACME.HerokuApp.COM.` for `acme.herokuapp.com`. Compared as raw strings, a
target spelled that way matched no provider entry, and a failed match reads downstream as
"not a candidate" - a real dangling host quietly filed as a working one. Measured
2026-12-28 against the fingerprint table: `X.GITHUB.IO` and `x.github.io.` both matched
nothing while `x.github.io` matched github-pages.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import engine  # noqa: E402


class NameSpellingTest(unittest.TestCase):
    def setUp(self):
        self.fpdb = engine.load_fingerprints()
        self.suffix = self.fpdb["entries"][0]["suffixes"][0]
        self.provider = self.fpdb["entries"][0]["id"]

    def test_case_and_root_dot_do_not_change_the_match(self):
        for spelling in ("x." + self.suffix,
                         ("x." + self.suffix).upper(),
                         "x." + self.suffix + ".",
                         ("X." + self.suffix.title()) + "."):
            with self.subTest(spelling=spelling):
                match = engine._first_match(spelling, self.fpdb)
                self.assertIsNotNone(match, "%r matched no provider" % spelling)
                self.assertEqual(match["id"], self.provider)

    def test_an_empty_name_matches_nothing_rather_than_everything(self):
        # "" endswith "." + suffix is False, but "" == "" would be True for an empty
        # suffix in the table: a blank target must not match the first entry.
        for blank in ("", "   ", ".", None):
            with self.subTest(blank=blank):
                self.assertIsNone(engine._first_match(blank, self.fpdb))

    def test_the_matched_target_is_normalised_for_the_reader(self):
        match = engine._first_match("X." + self.suffix.upper() + ".", self.fpdb)
        self.assertEqual(match["matched_target"], "x." + self.suffix)


if __name__ == "__main__":
    unittest.main()
