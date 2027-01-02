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
import shutil
import subprocess
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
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
            # The environment is inherited and one variable is overridden, not replaced. A stripped
            # env is what CI caught on 2026-12-31: windows-latest / python 3.9 died at startup with
            # "Fatal Python error: _Py_HashRandomization_Init", because a Windows interpreter needs
            # SYSTEMROOT and more to initialise at all. The case is about the seed, so the seed is
            # the only thing it is allowed to change.
            env = dict(os.environ, PYTHONHASHSEED=seed)
            run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                                 env=env, cwd=ROOT)
            self.assertEqual(run.returncode, 0, run.stderr[-400:])
            digests.append(hashlib.sha256(run.stdout.encode("utf-8")).hexdigest())
        self.assertEqual(digests[0], digests[1],
                         "the metrics differ across PYTHONHASHSEED values: dict ordering reaches the "
                         "bytes, so two builds over the same inputs can disagree")

    def test_a_pin_newer_than_the_inputs_is_honoured(self):
        before = os.environ.get("SOURCE_DATE_EPOCH")
        os.environ["SOURCE_DATE_EPOCH"] = "4102444800"  # 2100-01-01, after any input
        try:
            value = stamp.stamp(ROOT, ["bench/results/runner.json"])
        finally:
            if before is None:
                del os.environ["SOURCE_DATE_EPOCH"]
            else:
                os.environ["SOURCE_DATE_EPOCH"] = before
        self.assertEqual(value["time"], "2100-01-01T00:00:00Z")
        self.assertEqual(value["source"], "SOURCE_DATE_EPOCH")

    def test_a_pin_older_than_the_inputs_is_refused_and_named(self):
        # This box sets SOURCE_DATE_EPOCH to 2022-01-01. Honouring it blindly published a 2022 stamp
        # over December 2026 data: reproducible, and false. A pin that predates every input is a
        # property of the checkout, so the inputs decide and the stamp says so.
        before = os.environ.get("SOURCE_DATE_EPOCH")
        os.environ["SOURCE_DATE_EPOCH"] = "1640995200"  # 2022-01-01
        try:
            value = stamp.stamp(ROOT, ["bench/results/runner.json"])
        finally:
            if before is None:
                del os.environ["SOURCE_DATE_EPOCH"]
            else:
                os.environ["SOURCE_DATE_EPOCH"] = before
        self.assertNotEqual(value["time"], "2022-01-01T00:00:00Z",
                            "a checkout pin older than the inputs was published as the data's time")
        self.assertIn("commit time", value["source"])

    def test_a_measurement_stamp_is_never_taken_from_the_epoch(self):
        # A build variable dates a build; it cannot know when a measurement was taken. Dating
        # December 2026 figures as 2022 would be the fault this file exists to remove, wearing a
        # reproducibility badge.
        before = os.environ.get("SOURCE_DATE_EPOCH")
        os.environ["SOURCE_DATE_EPOCH"] = "4102444800"  # 2100-01-01
        try:
            value = stamp.measurement_stamp(ROOT, ["bench/results.json"])
        finally:
            if before is None:
                del os.environ["SOURCE_DATE_EPOCH"]
            else:
                os.environ["SOURCE_DATE_EPOCH"] = before
        self.assertNotEqual(value["time"], "2100-01-01T00:00:00Z")
        self.assertIn("measurement's own time", value["source"])

    def test_two_clones_of_the_same_commit_produce_the_same_metrics(self):
        # The property a modification-time stamp could never hold. Two clones of this commit, built
        # independently, must agree byte for byte: that is what makes the stamp meaningful outside
        # the checkout it was produced in. Clones are shared-object copies, so this costs a working
        # tree each, not a repository each.
        digests = []
        for _ in range(2):
            clone = mkcase()
            try:
                # autocrlf off: the metrics hash the input files' bytes, so a checkout that
                # rewrites line endings measures different files and the two clones disagree for a
                # reason that has nothing to do with reproducibility.
                subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.eol=lf",
                                "clone", "-q", "--shared", ROOT, clone], check=True)
                # The clone is brought up to the working tree, because the subject is the code under
                # test and not whatever happens to be committed: a clone of HEAD while this change
                # is uncommitted builds with the old stamp and fails for the right reason at the
                # wrong time. A changed file is copied; the clone's history stays HEAD's.
                changed = subprocess.run(["git", "-C", ROOT, "diff", "--name-only", "HEAD"],
                                         capture_output=True, text=True).stdout.split()
                for rel in changed:
                    source = os.path.join(ROOT, rel)
                    target = os.path.join(clone, rel)
                    if os.path.exists(source):
                        os.makedirs(os.path.dirname(target), exist_ok=True)
                        shutil.copy2(source, target)
                built = subprocess.run([sys.executable, "bench/build_metrics.py"], cwd=clone,
                                       capture_output=True, text=True,
                                       env=dict(os.environ))
                self.assertEqual(built.returncode, 0, built.stderr[-400:])
                with open(os.path.join(clone, "bench", "metrics.json"), "rb") as fh:
                    digests.append(hashlib.sha256(fh.read()).hexdigest())
            finally:
                shutil.rmtree(clone, ignore_errors=True)
        self.assertEqual(digests[0], digests[1],
                         "two clones of the same commit produced different metrics")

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
