"""A page that no longer matches the record has to be refused by render_docs --check.

render_docs.py writes README.md, facts.html, site/index.html and docs/facts.html from
bench/results.json, and `--check` is the branch CI runs: it fails when a page on disk is not what the
record renders. Its only case read the shipped page and compared it with the record, which proves the
pages agree and says nothing about whether --check can refuse a page that does not.

Two cases: the shipped pages pass --check, and a renderer whose output differs from what is committed
is refused with the file named. The second replaces the renderer's text function, so what is being
proved is the comparison and the refusal - not that the record produces today's page, which the first
case and the guards on the page already cover.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))
sys.path.insert(0, ROOT)

import render_docs  # noqa: E402


def check():
    """main() in --check mode, with its output captured."""
    out = io.StringIO()
    with mock.patch.object(sys, "argv", ["render_docs.py", "--check"]), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = render_docs.main()
    return code, out.getvalue()


class DocsCheck(unittest.TestCase):
    def test_the_shipped_pages_match_the_record(self):
        code, printed = check()
        self.assertEqual(code, 0, printed)
        self.assertIn("docs match", printed)

    def test_a_page_that_no_longer_matches_the_record_is_refused(self):
        real = render_docs.readme

        def moved(results):
            return real(results) + "\nA sentence the committed page does not carry.\n"

        with mock.patch.object(render_docs, "readme", moved):
            code, printed = check()
        self.assertNotEqual(code, 0, "a page the record no longer renders was accepted: %s" % printed)
        self.assertIn("out of date", printed)
        self.assertIn("README.md", printed)


if __name__ == "__main__":
    unittest.main()
