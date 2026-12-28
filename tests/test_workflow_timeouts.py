#!/usr/bin/env python3
"""Every CI job must have a time limit, because a hung job reads as a healthy one.

On 2026-12-28 the termux job sat in progress for fifty minutes on a push whose other eight
jobs were green. Nothing in the repo said whether the code was fine: the job had no
timeout, so a container that never returned would hold the run open for hours and read, at a
glance, as "still running" rather than as a failure. A job without a limit can hide a
breakage indefinitely, which is worse than a red job.
"""
from __future__ import annotations

import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "ci.yml")


class NoAgentNamesTest(unittest.TestCase):
    """A reader must never be told an agent produced what they are reading."""

    def test_no_user_facing_surface_names_an_agent(self):
        import subprocess
        result = subprocess.run([sys.executable, os.path.join(ROOT, "scripts",
                                                             "check_no_agent_names.py")],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_the_guard_rejects_a_sentence_that_credits_an_agent(self):
        result = __import__("subprocess").run(
            [sys.executable, os.path.join(ROOT, "scripts", "check_no_agent_names.py"),
             "--self-test"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class WorkflowTimeoutTest(unittest.TestCase):
    def test_every_job_has_a_time_limit(self):
        with open(WORKFLOW, encoding="utf-8") as fh:
            lines = fh.read().split("\n")
        jobs, current, inside = {}, None, False
        for line in lines:
            if line.rstrip() == "jobs:":
                inside = True
                continue
            if inside and line and not line.startswith(" "):
                inside = False  # a new top-level key ends the jobs block
            head = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line) if inside else None
            if head:
                current = head.group(1)
                jobs[current] = False
            elif current and line.strip().startswith("timeout-minutes:"):
                jobs[current] = True
        self.assertTrue(jobs, "no jobs parsed out of the workflow")
        missing = sorted(name for name, has in jobs.items() if not has)
        self.assertEqual(missing, [], "jobs with no timeout-minutes: %s" % ", ".join(missing))

    def test_the_termux_step_does_not_write_to_tmp(self):
        # /tmp does not exist inside the termux container: a redirect there fails before the
        # command runs, and the retry loop reads the redirect failure as a failed install.
        # Measured 2026-12-28, on a fix that turned a real apt failure into a fake one.
        with open(WORKFLOW, encoding="utf-8") as fh:
            text = fh.read()
        start = text.index("  termux:")
        end = text.index("  fingerprints:", start)
        self.assertNotIn("/tmp/", text[start:end])

    def test_the_limit_is_a_number_of_minutes(self):
        with open(WORKFLOW, encoding="utf-8") as fh:
            for line in fh:
                if line.strip().startswith("timeout-minutes:"):
                    value = line.split(":", 1)[1].strip()
                    self.assertTrue(value.isdigit(), "not a whole number: %r" % value)
                    self.assertGreater(int(value), 0)


if __name__ == "__main__":
    unittest.main()
