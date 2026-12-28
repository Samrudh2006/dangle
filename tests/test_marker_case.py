"""Body markers match exactly, and that is a decision (D-15).

Case-insensitive matching would widen a provider's marker to every page that says the same words
in any casing. Exact matching fails safe: a provider that changes capitalisation makes its hosts
undecided, not wrongly reported, and the nightly verify reports the drift because it compares the
same markers. Measured 2026-12-29.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import engine  # noqa: E402

ENTRY = {"id": "fake", "match": {"body_all": ["No such app"]}}


class MarkerCaseTest(unittest.TestCase):
    def test_the_exact_string_matches(self):
        hit, missing = engine._body_markers(ENTRY, "<html>No such app</html>")
        self.assertEqual(hit, ["No such app"])
        self.assertEqual(missing, [])

    def test_a_lowercased_body_does_not_match(self):
        hit, missing = engine._body_markers(ENTRY, "<html>no such app</html>")
        self.assertEqual(hit, [])
        self.assertEqual(missing, ["No such app"])


if __name__ == "__main__":
    unittest.main()
