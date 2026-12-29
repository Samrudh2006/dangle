#!/usr/bin/env python3
"""The nightly's drift count is annotated with what is the tool's blind spot and what is not."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))
sys.path.insert(0, ROOT)

import vantage_annotate  # noqa: E402


class AnnotateTest(unittest.TestCase):
    def run_it(self, results):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump({"results": results}, fh)
            path = fh.name
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                vantage_annotate.main([path])
        finally:
            os.unlink(path)
        return out.getvalue()

    def test_a_drift_on_the_vantage_list_is_explained(self):
        text = self.run_it([{"id": "zendesk", "result": "drift"},
                            {"id": "thinkific", "result": "drift"},
                            {"id": "heroku", "result": "match"}])
        self.assertIn("2 drifted", text)
        self.assertIn("2 of them are entries that answer differently by vantage", text)
        self.assertIn("0 unclassified", text)

    def test_a_drift_off_the_list_is_named(self):
        text = self.run_it([{"id": "heroku", "result": "drift"}])
        self.assertIn("0 of them are entries that answer differently by vantage", text)
        self.assertIn("1 unclassified: heroku", text)

    def test_a_missing_record_is_not_an_error(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = vantage_annotate.main(["/nonexistent/record.json"])
        self.assertEqual(code, 0)
        self.assertIn("no record to annotate", out.getvalue())


if __name__ == "__main__":
    unittest.main()
