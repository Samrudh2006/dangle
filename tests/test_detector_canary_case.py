"""A detector whose canaries stop being found is broken even if every negative test still passes.

check_detector_canary.py is the only guard here that checks the tool still says the true thing: a name
nobody has registered at a provider must still be found dangling. Every other guard checks that the tool
does not say something false, and a detector tested only on negatives can stop detecting and stay green.

The cases fake the measurement - a live probe has no place in a unit test, and a case that hit the network
would fail for reasons that are not the guard's - and drive the guard with a record of their own. What they
prove is the guard's decisions: a canary found is accepted, a canary not found is refused, a measurement
that moved away from the committed record is refused, and a run that could not produce a verdict is refused
rather than counted as agreement.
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
import unittest.mock as mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_detector_canary  # noqa: E402


def record_for(verdicts, path):
    """A committed record matching what the faked measurement will produce."""
    doc = {"measured_at": "2026-12-31T00:00:00Z",
           "note": "names nobody has registered at their provider; a detector that stops finding them "
                   "is broken even if every negative test still passes",
           "canaries": [{"host": host, "verdict": verdict, "decided_by": "differential",
                         "provider": "github-pages"}
                        for host, verdict in verdicts]}
    with open(path, "w", encoding="utf-8", newline="") as fh:
        json.dump(doc, fh, indent=1)
        fh.write("\n")


def run(guard, path, fake):
    out = io.StringIO()
    with mock.patch.object(guard, "check", side_effect=fake):
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = guard.main(["--record", path])
    return code, out.getvalue()


class DetectorCanary(unittest.TestCase):
    def setUp(self):
        self.record = os.path.join(mkcase(), "detector-canary.json")

    def test_a_canary_still_found_is_accepted(self):
        verdicts = [(host, "dangling") for host in check_detector_canary.CANARIES]
        record_for(verdicts, self.record)
        code, printed = run(check_detector_canary, self.record,
                            lambda host: ({"verdict": "dangling", "decided_by": "differential",
                                           "provider": {"service": "github-pages"}}, None))
        self.assertEqual(code, 0, printed)

    def test_a_canary_that_is_no_longer_found_is_refused(self):
        verdicts = [(host, "dangling") for host in check_detector_canary.CANARIES]
        record_for(verdicts, self.record)
        code, printed = run(check_detector_canary, self.record,
                            lambda host: ({"verdict": "candidate", "decided_by": "differential",
                                           "provider": {"service": "github-pages"}}, None))
        self.assertNotEqual(code, 0, "a canary the detector no longer finds was accepted: %s" % printed)
        self.assertIn("candidate", printed)

    def test_a_measurement_that_moved_away_from_the_record_is_refused(self):
        record_for([(host, "dangling") for host in check_detector_canary.CANARIES], self.record)
        code, printed = run(check_detector_canary, self.record,
                            lambda host: ({"verdict": "dangling", "decided_by": "fingerprint",
                                           "provider": {"service": "github-pages"}}, None))
        self.assertNotEqual(code, 0, "a measurement that no longer matches the record was accepted: %s"
                            % printed)

    def test_a_run_that_produced_no_verdict_is_refused(self):
        record_for([(host, "dangling") for host in check_detector_canary.CANARIES], self.record)
        code, printed = run(check_detector_canary, self.record,
                            lambda host: (None, "the run exited 2: no answer"))
        self.assertNotEqual(code, 0, "a run with no verdict was accepted: %s" % printed)
        self.assertIn("no answer", printed)


if __name__ == "__main__":
    unittest.main()
