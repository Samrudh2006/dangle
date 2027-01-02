"""A check CI runs and the local runner does not is a guard that stops being a guard.

check_ci_parity.py exists because three repositories were found on 2026-12-29 with a check their CI ran
and their local runner did not - one of them printing "all guards pass" while checking 21 of the 23 things
CI checked.

The fixture is this repository's own workflows copied into a temporary folder, plus one extra workflow
carrying the command under test. Copying them rather than inventing one is deliberate: the guard checks
both directions, so a fixture that omitted the real commands would fail on the declarations rather than on
the thing the case is about, and a case that fails for the wrong reason proves nothing.
"""
from __future__ import annotations

import contextlib
import glob
import io
import os
import shutil
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_ci_parity  # noqa: E402

WORKFLOW = """name: fixture
on: push
jobs:
  test:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - name: %s
        run: %s
"""


def fixture(extra_command=None, step="a step"):
    """The real workflows, plus a workflow carrying one command under test."""
    folder = mkcase()
    for path in glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml")):
        shutil.copy(path, os.path.join(folder, os.path.basename(path)))
    if extra_command:
        with open(os.path.join(folder, "extra.yml"), "w", encoding="utf-8", newline="") as fh:
            fh.write(WORKFLOW % (step, extra_command))
    return folder


def run(guard, folder):
    """Run the guard as a command. The module is passed in so every case names what it is testing."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = guard.main(["--workflows", folder])
    return code, out.getvalue()


class CiParity(unittest.TestCase):
    def test_the_real_workflows_are_accepted(self):
        code, printed = run(check_ci_parity, fixture())
        self.assertEqual(code, 0, printed)

    def test_a_command_the_runner_does_not_run_is_refused(self):
        code, printed = run(check_ci_parity, fixture("python scripts/not_a_guard_at_all.py"))
        self.assertNotEqual(code, 0, "a CI command the runner never runs was accepted: %s" % printed)
        self.assertIn("not_a_guard_at_all", printed)

    def test_the_test_suite_is_accounted_for(self):
        code, printed = run(check_ci_parity, fixture("python -m unittest discover -s tests -v"))
        self.assertEqual(code, 0, printed)

    def test_no_workflow_at_all_is_a_refusal_not_a_pass(self):
        code, printed = run(check_ci_parity, mkcase())
        self.assertNotEqual(code, 0, "a folder with no workflows was accepted: %s" % printed)


if __name__ == "__main__":
    unittest.main()
