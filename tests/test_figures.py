#!/usr/bin/env python3
"""results/figures.json has to be able to disagree with its records, or the guard is decoration.

The failure this proves is the one that matters: a published value that its own record contradicts.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import render_figures  # noqa: E402


class Figures(unittest.TestCase):
    def check(self, path, expect_refusal=False):
        """Run the guard, and keep its output out of the suite's stdout unless it is asked for.

        The guard prints its refusal in the same words a real drift prints, so a test that let it
        through made a test run read like a page fault: on 29 December the line
        "FAIL figures: 'Hostnames enumerated' publishes 15,275" was taken for a live drift by the
        person who wrote the test. An expected refusal is captured and, when a test wants to show
        it, labelled as expected.
        """
        original = render_figures.OUT
        render_figures.OUT = path
        buffer = io.StringIO()
        try:
            with contextlib.redirect_stdout(buffer):
                code = render_figures.main(["--check"])
        finally:
            render_figures.OUT = original
        if expect_refusal:
            self.assertNotEqual(code, 0, "the guard was expected to refuse and did not")
            # Quoted as data, not printed as a bare line: on 2026-12-30 a person reading this run
            # took the refusal for a live page fault, which is the same confusion the docstring of
            # check() records from 29 December. A line that starts with FAIL is a fault; a repr of a
            # line is evidence.
            print("expected refusal, quoted as data (this test proves the guard can fail): %r"
                  % buffer.getvalue().strip().splitlines()[0])
        return code

    def test_a_wrong_value_is_red(self):
        def wrong(doc):
            for figure in doc["figures"]:
                if figure["name"] == "Hostnames enumerated":
                    figure["value"] = "15,275"
        doc = render_figures.build()
        wrong(doc)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "figures.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            self.check(path, expect_refusal=True)

    def test_the_gate_runs_this_comparison(self):
        """A comparison that runs only in a self-test someone has to read is not a guard.

        The figures guard is a renderer, so check_all enumerates it from its name and runs it with
        --check. This asserts that rather than trusting the enumeration: if render_figures stopped
        accepting --check, or the gate stopped running renderers that verify without writing, the
        page's numbers would stop being compared to their records and nothing would say so.
        """
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import check_all  # noqa: E402
        found = [(path, extra) for path, extra in check_all.guards()
                 if path.endswith("render_figures.py")]
        self.assertTrue(found, "the gate does not run render_figures at all")
        self.assertIn("--check", found[0][1],
                      "the gate runs render_figures without --check, so it writes instead of verifying")

    def test_the_real_file_passes(self):
        self.assertEqual(self.check(render_figures.OUT), 0)

    def test_a_figure_that_stops_resolving_is_red(self):
        doc = render_figures.build()
        doc["figures"].append({"name": "A figure with no record", "value": "1",
                               "file": "bench/data/field-cnames.json", "keys": ["nope"]})
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "figures.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            self.assertEqual(self.check(path), 1)


if __name__ == "__main__":
    unittest.main()
