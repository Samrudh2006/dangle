#!/usr/bin/env python3
"""Measure the census's sentence: does each guard's chosen case fail when the guard is broken?

check_self_tests.py reports guards "proved able to fail by a unit test that ran here". That is a claim
about the case, and until this probe it was asserted rather than measured: the census shows the case
runs and passes, which is not the same as the case being about the guard.

This neuters each guard - a `return 0` at the top of main(), a guard that always says everything is
fine - and runs the case the census chose for it. A case that still passes is not a case about the
guard's verdict: either it calls an inner function (fine, and this probe cannot judge that one) or it
was never about the guard at all.

Run it in a worktree, so the checkout you are working in is untouched:

    git worktree add -f /tmp/probe HEAD
    python3 scripts/probe_cases.py /tmp/probe /tmp/probe-results.json
    git worktree remove --force /tmp/probe

Measured 2027-01-01 on 38 cases, twice: 25 failed with the guard neutered under the census rule of the
morning, and 17 under the rule of the evening, because the rule now prefers a case named and asserted
as a refusal, and those reach an inner function - compare(), scenario_failures(), layout_problems(),
problems() - instead of main(). The 21 that do not go through main() are not weak cases; they are cases
about the guard's logic one step below the entry point, and telling them apart from cases about a
helper the guard merely calls is the next question this probe cannot answer.

The number is worth re-taking whenever the census rule changes, and the two groups it prints are the
work: a case that stops being about its guard shows up here as a guard that moved into the second
group.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
OUT = sys.argv[2] if len(sys.argv) > 2 else "/tmp/probe-results.json"
BUDGET = float(sys.argv[3]) if len(sys.argv) > 3 else 100.0

NEUTER = "    return 0  # probe: a guard that always says everything is fine\n"


def chosen_cases():
    """guard file -> case id, chosen by the census itself, so the probe measures the current rule."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import check_self_tests
    _proved, _named, _nocase, proved_by_test, _failing, _exempt, _accepts = check_self_tests.guard_census()
    return dict(proved_by_test)


def neuter(path: str):
    """(original text, mutated text) with main() returning 0 immediately, or None when it has no main."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    match = re.search(r"^def main\([^)]*\)[^:]*:\n", text, re.M)
    if not match:
        return None
    at = match.end()
    return text, text[:at] + NEUTER + text[at:]


def main() -> int:
    results = {}
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as fh:
            results = json.load(fh)
    cases = chosen_cases()
    started = time.time()
    for guard, case in sorted(cases.items()):
        if guard in results:
            continue
        if time.time() - started > BUDGET:
            print("budget spent; %d of %d measured" % (len(results), len(cases)))
            break
        path = os.path.join(ROOT, "scripts", guard)
        if not os.path.exists(path):
            path = os.path.join(ROOT, "bench", guard)
        made = neuter(path)
        if made is None:
            results[guard] = {"case": case, "verdict": "no main to neuter"}
            continue
        original, broken = made
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(broken)
            case_path, _, rest = case.partition("::")
            done = subprocess.run([sys.executable, "-m", "pytest", "%s::%s" % (case_path, rest), "-q"],
                                  cwd=ROOT, capture_output=True, text=True, timeout=90)
            results[guard] = {"case": case,
                              "verdict": "case failed, so it is about the guard" if done.returncode != 0
                              else "CASE STILL PASSED with the guard neutered"}
        except subprocess.TimeoutExpired:
            results[guard] = {"case": case, "verdict": "case timed out"}
        finally:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(original)
            with open(OUT, "w", encoding="utf-8") as fh:
                json.dump(results, fh, indent=1, sort_keys=True)
    weak = {g: r for g, r in results.items() if r["verdict"] != "case failed, so it is about the guard"}
    print("measured %d of %d; %d did not fail when the guard was neutered"
          % (len(results), len(cases), len(weak)))
    for guard, row in sorted(weak.items()):
        print("   %-32s %s" % (guard, row["verdict"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
