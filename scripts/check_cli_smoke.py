#!/usr/bin/env python3
"""Run the tool the way CI runs it, so the local runner covers the same ground.

CI runs `dangle check example.com --no-http` on every push, on ubuntu, windows, macos and inside a
Termux container. The local runner ran the guards and the tests and none of those, which is exactly
the gap this repository's parity guard exists to find: a check CI makes that a green local run does
not.

    python3 scripts/check_cli_smoke.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

REQUIRES = ("network",)

# The CI commands this guard covers, named exactly as the workflow writes them. The parity guard
# reads this list, so a guard that runs a CI check says so in one place instead of leaving the
# parity report to guess from a script name.
COVERS = ("dangle check example.com --no-http",
          "dangle check example.com --no-http --format json > check.json")


def run(*args):
    return subprocess.run([sys.executable, "-m", "dangle"] + list(args), cwd=ROOT,
                          capture_output=True, text=True, timeout=120)


def main() -> int:
    problems = []
    out = run("check", "example.com", "--no-http", "--format", "json")
    if out.returncode != 0:
        problems.append("dangle check exited %d: %s" % (out.returncode, out.stderr[-300:]))
    else:
        try:
            doc = json.loads(out.stdout)
        except ValueError:
            problems.append("dangle check --format json did not print JSON")
            doc = {}
        results = doc.get("results") or []
        if not results:
            problems.append("dangle check printed no results for example.com")
        else:
            row = results[0]
            if row.get("verdict") != "not_a_candidate":
                problems.append("example.com read %r, and it has no chain into a provider"
                                % row.get("verdict"))
            for key in ("host", "checked_at", "verdict", "reason", "dns"):
                if key not in row:
                    problems.append("the result is missing %r" % key)
    junk = run("check", "--quiet", "nonsense")
    if junk.returncode != 2:
        problems.append("a hostname that cannot be checked exited %d, not 2" % junk.returncode)
    if "needs a dot" not in junk.stderr:
        problems.append("the refusal did not say why: %r" % junk.stderr[-120:])
    for problem in problems:
        print("FAIL " + problem)
    if problems:
        return 1
    print("the CLI answers as CI runs it: example.com not_a_candidate, a bad input refused with exit 2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
