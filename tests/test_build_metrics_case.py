"""A metrics file that no longer matches its sources has to be refused, by the figure.

bench/build_metrics.py --check is the branch that keeps the page's figures honest: it rebuilds from the
committed sources and fails when bench/metrics.json disagrees. Its cases were reproducibility - two
builds a second apart, two hash seeds, two clones - which prove the builder is deterministic and say
nothing about whether --check can refuse a stale file.

Two cases: the shipped metrics.json passes, and a build whose figures differ from the committed file is
refused with the figure named. The second replaces the builder, so what is proved is the comparison and
the refusal, not the sources - which the reproducibility cases and the page guards already cover.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))
sys.path.insert(0, ROOT)

import build_metrics  # noqa: E402


def check(guard=build_metrics):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = guard.main(["--check"])
    return code, out.getvalue()


class MetricsCheck(unittest.TestCase):
    def test_the_committed_file_matches_its_sources(self):
        code, printed = check()
        self.assertEqual(code, 0, printed)
        self.assertIn("all matching", printed)

    def test_a_figure_that_moved_is_refused_by_name(self):
        real = build_metrics.build

        def moved():
            fresh = real()
            group = next(iter(fresh["figures"]))
            key = next(iter(fresh["figures"][group]))
            fresh["figures"][group][key] = "moved-by-the-case"
            return fresh

        with mock.patch.object(build_metrics, "build", moved):
            code, printed = check()
        self.assertNotEqual(code, 0, "a metrics file whose figure moved was accepted: %s" % printed)
        self.assertIn("moved-by-the-case", printed)

    def test_a_missing_metrics_file_is_refused_with_the_command_to_run(self):
        missing = os.path.join(mkcase(), "metrics.json")
        with mock.patch.object(build_metrics, "OUT", missing):
            code, printed = check()
        self.assertNotEqual(code, 0, "a missing metrics file was accepted: %s" % printed)
        self.assertIn("does not exist", printed)


if __name__ == "__main__":
    unittest.main()
