"""What each enumerator actually contributed, not just how much it returned.

A source that returns 400 names of which 400 are also in the other source's answer has
contributed nothing when both answer, and that is the case a fallback argument has to
survive. enumerate_domain now reports unique and shared per source, so the scan record
carries the number instead of a count that reads like a contribution.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import enumerate as enum_mod  # noqa: E402


def fake(names, source):
    def fn(domain, timeout):
        return {"source": source, "ok": True, "status": 200, "error": None,
                "names": set(names)}
    return fn


class SourceContributionTest(unittest.TestCase):
    def run_with(self, a, b):
        saved = dict(enum_mod.SOURCES)
        enum_mod.SOURCES.update({"a": fake(a, "a"), "b": fake(b, "b")})
        try:
            return enum_mod.enumerate_domain("example.com", ("a", "b"), timeout=1.0)
        finally:
            enum_mod.SOURCES.clear()
            enum_mod.SOURCES.update(saved)

    def test_overlap_is_counted_per_source(self):
        out = self.run_with(["x.example.com", "y.example.com"],
                            ["y.example.com", "z.example.com"])
        by = {r["source"]: r for r in out["sources"]}
        self.assertEqual(by["a"]["count"], 2)
        self.assertEqual(by["a"]["unique"], 1)
        self.assertEqual(by["a"]["shared"], 1)
        self.assertEqual(by["b"]["unique"], 1)
        self.assertEqual(out["hosts"], ["x.example.com", "y.example.com", "z.example.com"])

    def test_a_source_that_only_repeats_the_other_contributes_nothing(self):
        out = self.run_with(["x.example.com"], ["x.example.com"])
        by = {r["source"]: r for r in out["sources"]}
        self.assertEqual(by["a"]["unique"], 0)
        self.assertEqual(by["b"]["unique"], 0)
        self.assertEqual(by["a"]["shared"], 1)

    def test_each_source_reports_how_long_it_took(self):
        # With the sources asked together, the enumeration's wall time is the slowest of
        # these, so a record without them cannot say which source cost the run.
        out = self.run_with(["x.example.com"], ["x.example.com"])
        for report in out["sources"]:
            self.assertIn("seconds", report)
            self.assertIsInstance(report["seconds"], float)

    def test_a_silent_source_contributes_nothing_and_says_so(self):
        out = self.run_with([], ["x.example.com"])
        by = {r["source"]: r for r in out["sources"]}
        self.assertEqual(by["a"]["unique"], 0)
        self.assertEqual(by["b"]["unique"], 1)


if __name__ == "__main__":
    unittest.main()
