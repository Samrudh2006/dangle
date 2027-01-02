"""Three answers from the nightly-freshness check, and the one that used to be a false 0.

The check is named for a question - did the nightly fire - that it cannot answer without a token or
a saved runs response. It used to measure the record's age, print that it had not examined the
schedule, and exit 0: the strong sentence ("inside the window") standing in for an answer to a
question nobody asked. 3 is the fleet's code for "cannot decide", which the sweep bins as unexercised
and keeps out of the floor; 1 is a record that really is too
old; 0 is only for a run that examined the schedule itself.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_nightly_freshness  # noqa: E402


class NightlyFreshness(unittest.TestCase):
    def record(self, started):
        tmp = mkcase()
        path = os.path.join(tmp, "record.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"started_at": started}, fh)
        self.addCleanup(lambda: os.remove(path) if os.path.exists(path) else None)
        return path

    def test_a_fresh_record_without_a_token_is_unexercised_not_a_pass(self):
        path = self.record("2026-12-31T00:00:00Z")
        os.environ.pop("GITHUB_TOKEN", None)
        os.environ.pop("GH_TOKEN", None)
        # The guard's own words are captured: a case that expects a FAIL line and lets it reach the
        # log prints a production-looking failure into a CI job, and on 2026-12-31 two lanes read this
        # case's expected "the record was verified 726 hours ago" as a live freshness fault.
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = check_nightly_freshness.main(["--record", path, "--now", "2026-12-31T06:00:00Z"])
        self.assertEqual(code, 3)
        self.assertIn("unverified", out.getvalue())

    def test_a_stale_record_is_a_failure(self):
        path = self.record("2026-12-01T00:00:00Z")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = check_nightly_freshness.main(["--record", path, "--now", "2026-12-31T06:00:00Z"])
        self.assertEqual(code, 1)
        self.assertIn("726 hours", out.getvalue())

    def test_a_saved_runs_response_answers_the_question_and_passes(self):
        path = self.record("2026-12-31T00:00:00Z")
        tmp = mkcase()
        runs = os.path.join(tmp, "runs.json")
        with open(runs, "w", encoding="utf-8") as fh:
            json.dump({"workflow_runs": [{"created_at": "2026-12-31T02:00:00Z", "id": 1}]}, fh)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = check_nightly_freshness.main(["--record", path, "--runs-json", runs, "--now", "2026-12-31T06:00:00Z"])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
