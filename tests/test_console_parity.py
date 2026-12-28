#!/usr/bin/env python3
"""The console and the command line must refuse the same inputs with the same words.

The console carries its own copy of the hostname validator in JavaScript because it runs the
engine in a browser, and on 2026-12-28 the copy fell a rule behind: the command line began
refusing a label that starts or ends with a hyphen and the console still accepted it. A visitor
would never see that disagreement, and nobody would report it. This test requires every refusal
the command line can produce to appear in the console's source, so a rule added on one side
fails here until it is added on the other.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle.cli import hostname_problem  # noqa: E402

# One input per refusal the validator can produce. The empty input is deliberately absent: the
# command line says "empty" to a script and the console says "type a hostname first" to a person
# who has just opened the page, and that difference is phrasing, not a rule.
CASES = ("not a host", "münchen.de", "bad!host.com", "a..b", "localhost", "-dash.com",
         "x" * 250 + ".com", "_dmarc.example.com", "a" * 64 + ".com", "192.0.2.1")


class ConsoleParityTest(unittest.TestCase):
    def test_every_refusal_appears_in_the_console_source(self):
        with open(os.path.join(ROOT, "docs", "console.html"), encoding="utf-8") as fh:
            console = fh.read()
        missing = []
        for case in CASES:
            problem = hostname_problem(case)
            if problem and problem not in console:
                missing.append((case, problem))
        self.assertEqual(missing, [], "the console does not say: %r" % (missing,))


if __name__ == "__main__":
    unittest.main()
