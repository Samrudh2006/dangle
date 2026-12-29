"""The freshness guard has to answer two different questions and say which one it answered.

Did the scheduled run fire? That needs the API. How old is the committed record? That needs the file.
The guard fails a scheduled run older than 26 hours, fails a record older than 26 hours, and fails when
the schedule has never started a run at all - and each of those messages says what it examined.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "check_nightly_freshness.py")


def run_guard(*args):
    return subprocess.run([sys.executable, SCRIPT] + list(args),
                          capture_output=True, text=True)


def runs_file(created_at):
    fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump({"workflow_runs": ([{"created_at": created_at, "id": 7}] if created_at else [])}, fh)
    fh.close()
    return fh.name


class NightlyFreshness(unittest.TestCase):
    def check(self, created_at, now, expect_code, expect_text):
        path = runs_file(created_at)
        self.addCleanup(os.unlink, path)
        out = run_guard("--runs-json", path, "--now", now)
        self.assertEqual(out.returncode, expect_code, out.stdout + out.stderr)
        self.assertIn(expect_text, out.stdout)

    def test_a_scheduled_run_inside_the_window_passes(self):
        self.check("2026-12-29T03:45:00Z", "2026-12-29T12:00:00Z", 0, "inside the 26-hour window")

    def test_a_scheduled_run_older_than_a_night_fails_and_says_how_stale(self):
        self.check("2026-12-27T03:45:00Z", "2026-12-29T12:00:00Z", 1,
                   "the nightly has not fired since then")

    def test_a_schedule_that_never_fired_fails(self):
        self.check(None, "2026-12-29T12:00:00Z", 1, "has never started a run")

    def test_the_record_mode_says_it_is_not_answering_the_schedule_question(self):
        out = run_guard()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("not whether the scheduled run fired", out.stdout)


if __name__ == "__main__":
    unittest.main()
