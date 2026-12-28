#!/usr/bin/env python3
"""results/figures.json has to be able to disagree with its records, or the guard is decoration.

The failure this proves is the one that matters: a published value that its own record contradicts.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import render_figures  # noqa: E402


class Figures(unittest.TestCase):
    def check(self, path):
        original = render_figures.OUT
        render_figures.OUT = path
        try:
            return render_figures.main(["--check"])
        finally:
            render_figures.OUT = original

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
            self.assertEqual(self.check(path), 1)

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
