"""The tool has to answer the way CI runs it, and the guard has to say so.

check_cli_smoke.py exists because CI runs `dangle check example.com --no-http` on every push, on ubuntu,
windows, macos and inside Termux, and the local runner ran the guards and the tests and none of those -
the gap this repository's parity guard exists to find.

The cases fake the CLI call rather than making it: a live check against example.com has no place in a unit
test, and a case that needed the network would fail for reasons that are not the guard's. What they prove is
the guard's reading of what the CLI answered - a good answer accepted, a wrong verdict refused, a result
missing a field refused, a bad input that exits the wrong way refused, and a refusal that does not say why
refused.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import unittest
import unittest.mock as mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_cli_smoke  # noqa: E402

ROW = {"host": "example.com", "checked_at": "2026-12-31T00:00:00Z", "verdict": "not_a_candidate",
       "reason": "no chain into a provider", "dns": {}}


class Answer:
    """What subprocess.run returns, as far as this guard reads it."""

    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def fake(row=None, junk=None):
    """A run() that answers the check with `row` and the bad input with `junk`."""
    document = json.dumps({"results": [row if row is not None else ROW]})

    def run(*args):
        if "nonsense" in args:
            return junk if junk is not None else Answer(2, "", "needs a dot in the hostname\n")
        return Answer(0, document, "")
    return run


def go(guard, run):
    out = io.StringIO()
    with mock.patch.object(guard, "run", side_effect=run):
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = guard.main()
    return code, out.getvalue()


class CliSmoke(unittest.TestCase):
    def test_the_answer_ci_expects_is_accepted(self):
        code, printed = go(check_cli_smoke, fake())
        self.assertEqual(code, 0, printed)

    def test_a_verdict_that_is_not_the_expected_one_is_refused(self):
        code, printed = go(check_cli_smoke, fake(row=dict(ROW, verdict="dangling")))
        self.assertNotEqual(code, 0, "a wrong verdict was accepted: %s" % printed)
        self.assertIn("dangling", printed)

    def test_a_result_missing_a_field_is_refused(self):
        row = {k: v for k, v in ROW.items() if k != "dns"}
        code, printed = go(check_cli_smoke, fake(row=row))
        self.assertNotEqual(code, 0, "a result missing a field was accepted: %s" % printed)
        self.assertIn("dns", printed)

    def test_a_bad_input_that_exits_the_wrong_way_is_refused(self):
        code, printed = go(check_cli_smoke, fake(junk=Answer(1, "", "needs a dot in the hostname\n")))
        self.assertNotEqual(code, 0, "a bad input exiting 1 instead of 2 was accepted: %s" % printed)

    def test_a_refusal_that_does_not_say_why_is_refused(self):
        code, printed = go(check_cli_smoke, fake(junk=Answer(2, "", "error\n")))
        self.assertNotEqual(code, 0, "a refusal that did not say why was accepted: %s" % printed)


if __name__ == "__main__":
    unittest.main()
