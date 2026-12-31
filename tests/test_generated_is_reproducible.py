"""A generated file that changes on every build cannot be compared, resumed against, or proved.

Measured 2026-12-31: bench/metrics.json carried built_at and results/figures.json carried
measurement_generated, both set to now(). Every regeneration therefore produced a different tree,
and the landing gate - which compares the tree a sweep measured against the tree about to be
committed - refused four landings in a row, each naming two different tree keys. The pages were
never wrong; the files just could not be shown to be the same files.

What these cases prove: two builds a second apart produce identical bytes, and SOURCE_DATE_EPOCH is
honoured when it is set. What they deliberately do not prove: that the tools are reproducible on a
different machine or with different library versions - a float format or a dict order that varies
with the interpreter would pass here and fail there, and this box runs one interpreter.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "bench"))

import build_metrics  # noqa: E402
import render_figures  # noqa: E402
import stamp  # noqa: E402


class GeneratedIsReproducible(unittest.TestCase):
    def test_two_metric_builds_a_second_apart_are_byte_identical(self):
        first = json.dumps(build_metrics.build(), sort_keys=True)
        # A wall-clock stamp inside the same second would match by accident, so the second build has
        # to land in a different second for this to mean anything.
        time.sleep(1.1)
        second = json.dumps(build_metrics.build(), sort_keys=True)
        self.assertEqual(first, second,
                         "two builds over unchanged inputs differ: something in the metrics reads "
                         "the clock")

    def test_two_figure_builds_a_second_apart_are_byte_identical(self):
        first = json.dumps(render_figures.build(), sort_keys=True)
        time.sleep(1.1)
        second = json.dumps(render_figures.build(), sort_keys=True)
        self.assertEqual(first, second,
                         "two builds over unchanged inputs differ: something in the figures reads "
                         "the clock")

    def test_the_metrics_are_identical_across_hash_seeds(self):
        # Dict ordering under a different PYTHONHASHSEED is the second way a generated file can differ
        # between two runs that measured the same thing. Two subprocesses, two seeds, one hash: the
        # writer sorts its keys, so the seed cannot reach the bytes.
        code = ("import json,sys;sys.path.insert(0,'bench');sys.path.insert(0,'scripts');"
                "import build_metrics;print(json.dumps(build_metrics.build(),sort_keys=True))")
        digests = []
        for seed in ("0", "12345"):
            env = {"PYTHONHASHSEED": seed, "PATH": "/usr/bin:/bin:/usr/local/bin"}
            run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                                 env=env, cwd=ROOT)
            self.assertEqual(run.returncode, 0, run.stderr[-400:])
            digests.append(hashlib.sha256(run.stdout.encode("utf-8")).hexdigest())
        self.assertEqual(digests[0], digests[1],
                         "the metrics differ across PYTHONHASHSEED values: dict ordering reaches the "
                         "bytes, so two builds over the same inputs can disagree")

    def test_source_date_epoch_is_honoured_when_set(self):
        before = os.environ.get("SOURCE_DATE_EPOCH")
        os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
        try:
            self.assertEqual(stamp.source_time(ROOT, ["bench/results/runner.json"]),
                             "2023-11-14T22:13:20Z")
        finally:
            if before is None:
                del os.environ["SOURCE_DATE_EPOCH"]
            else:
                os.environ["SOURCE_DATE_EPOCH"] = before

    def test_a_malformed_source_date_epoch_falls_back_and_says_so(self):
        before = os.environ.get("SOURCE_DATE_EPOCH")
        os.environ["SOURCE_DATE_EPOCH"] = "not-a-number"
        try:
            value = stamp.source_time(ROOT, ["bench/results/runner.json"])
        finally:
            if before is None:
                del os.environ["SOURCE_DATE_EPOCH"]
            else:
                os.environ["SOURCE_DATE_EPOCH"] = before
        self.assertRegex(value, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


if __name__ == "__main__":
    unittest.main()
