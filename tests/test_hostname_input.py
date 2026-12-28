#!/usr/bin/env python3
"""A junk input must be refused with a reason, not handed to the resolver.

Found by feeding the CLI a file of junk on 2026-12-28: "not a host", "localhost", "a..b" were all
refused with a sentence, and "-dash.com" was accepted and went to the resolver, which answers "no
such name" for it - the same blame-DNS-for-a-typo problem the validator exists to prevent. A label
may not begin or end with a hyphen; that is the rule, and it is checked per label so a hyphen in
the middle still passes.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle.cli import hostname_problem  # noqa: E402


class HostnameInputTest(unittest.TestCase):
    def test_a_label_may_not_begin_or_end_with_a_hyphen(self):
        for bad in ("-dash.com", "dash-.com", "a.-b.com", "a.b-.com"):
            with self.subTest(bad=bad):
                self.assertEqual(hostname_problem(bad),
                                 "a hostname label cannot begin or end with a hyphen")

    def test_a_hyphen_inside_a_label_is_fine(self):
        for good in ("ok-dash.com", "a.b-c.de", "xn--mnchen-3ya.de", "my-site.example.co.uk"):
            with self.subTest(good=good):
                self.assertIsNone(hostname_problem(good))

    def test_the_other_refusals_still_say_what_is_wrong(self):
        self.assertEqual(hostname_problem("not a host"), "a hostname cannot contain a space")
        self.assertEqual(hostname_problem("a..b"), "a hostname cannot have two dots in a row")
        self.assertEqual(hostname_problem("localhost"),
                         "a hostname needs a dot, like blog.example.com")
        self.assertIn("punycode", hostname_problem("münchen.de"))


if __name__ == "__main__":
    unittest.main()
