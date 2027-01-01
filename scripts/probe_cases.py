#!/usr/bin/env python3
"""Measure the census's sentence: does each guard's chosen case fail when the guard is broken?

check_self_tests.py reports guards "proved able to fail by a unit test that ran here". That is a claim
about the case, and until this probe it was asserted rather than measured: the census shows the case
runs and passes, which is not the same as the case being about the guard.

Two mutations, because a case can be about a guard in two places:

  main   a `return 0` at the top of main() - a guard that always says everything is fine. A case that
         still passes is not a case about the guard's verdict end to end.
  below-main
         the functions the case actually calls on the guard (compare, settle, problems,
         scenario_failures, ...) answer with nothing. A case that still passes is not about that
         function either; a case that fails is about the guard's logic one step under the entry point.

Run it in a worktree, so the checkout you are working in is untouched:

    git worktree add -f /tmp/probe HEAD
    python3 scripts/probe_cases.py /tmp/probe /tmp/probe-main.json 100 main
    python3 scripts/probe_cases.py /tmp/probe /tmp/probe-below.json 100 below-main
    git worktree remove --force /tmp/probe

Measured 2027-01-01 on 38 cases, both modes, after the tuple bug above was fixed:

    main       17 of 38 fail - cases about the guard end to end
    below-main 26 of 38 fail - cases about the function they call on the guard
    either     26 of 38; the 12 that fail under neither are the worklist

The 12: check_console_offline, check_contrast, check_engine_sync, check_flattened_scan,
check_generated_committed, check_header_svg, check_metrics, check_nightly_freshness, check_page_weight,
check_readme_row_numbers, check_theme_control, check_workflow_artifact_order. A case in that group is
either about something the guard merely calls, or the probe is not reaching what it reads - which of the
two is the next question, and it is a question about one case at a time.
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
MODE = sys.argv[4] if len(sys.argv) > 4 else "main"

NEUTER = "    return 0  # probe: a guard that always says everything is fine\n"

# Appended to the guard's module: the functions the case calls answer with nothing.
# The mutation has to keep the return type or the number means nothing: a case that asserts
# "assertNotEqual(code, 0)" passes when the function returns [], because [] != 0. Measured on the first
# version of this mode - 30 of 38 "still passed", which was the mutation lying, not the cases.
# The names are a tuple, not a comma-joined list: "for _probe_name in ('main')" iterates the string, so
# _probe_name is 'm', 'a', 'i', 'n' and nothing is ever replaced. That is what the first version did, and
# it made this mutation a no-op that reported 30 of 38 cases as "still passed" - a measurement of
# nothing, dressed as a result. Found 2027-01-01 by running the mutation by hand and watching the case
# fail where the probe said it passed.
BELOW_MAIN = """
for _probe_name in {names}:
    if _probe_name in globals():
        globals()[_probe_name] = (
            (lambda *a, **k: 0) if _probe_name in ("main", "check", "verify", "run", "audit")
            else (lambda *a, **k: []))
"""


def chosen_cases():
    """guard file -> case id, chosen by the census itself, so the probe measures the current rule."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import check_self_tests
    _proved, _named, _nocase, proved_by_test, _failing, _exempt, _accepts = \
        check_self_tests.guard_census()
    return dict(proved_by_test)


def called_on(guard: str, case: str) -> list:
    """The attribute names the case calls on the guard, in source order."""
    path = case.partition("::")[0]
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        text = fh.read()
    stem = guard[:-3] if guard.endswith(".py") else guard
    names = re.findall(r"\b(?:guard|%s)\s*\.\s*(\w+)\s*\(" % re.escape(stem), text)
    return sorted(set(names))


def neuter_main(path: str):
    """(original text, mutated text) with main() returning 0 immediately, or None when it has no main."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    match = re.search(r"^def main\([^)]*\)[^:]*:\n", text, re.M)
    if not match:
        return None
    at = match.end()
    return text, text[:at] + NEUTER + text[at:]


def neuter_below(path: str, names: list):
    """(original text, mutated text) with the named functions answering with nothing."""
    if not names:
        return None
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    block = BELOW_MAIN.format(names=repr(tuple(names)))
    return text, text + "\n" + block


def main() -> int:
    results = {}
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as fh:
            results = json.load(fh)
    cases = chosen_cases()
    started = time.time()
    for guard, case in sorted(cases.items()):
        if guard in results and results[guard].get("mode") == MODE:
            continue
        if time.time() - started > BUDGET:
            print("budget spent; %d of %d measured" % (len(results), len(cases)))
            break
        path = os.path.join(ROOT, "scripts", guard)
        if not os.path.exists(path):
            path = os.path.join(ROOT, "bench", guard)
        names = called_on(guard, case) if MODE == "below-main" else []
        made = neuter_below(path, names) if MODE == "below-main" else neuter_main(path)
        if made is None:
            results[guard] = {"case": case, "mode": MODE, "neutered": names,
                              "verdict": "nothing to neuter for this mode"}
            with open(OUT, "w", encoding="utf-8") as fh:
                json.dump(results, fh, indent=1, sort_keys=True)
            continue
        original, broken = made
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(broken)
            case_path, _, rest = case.partition("::")
            done = subprocess.run([sys.executable, "-m", "pytest", "%s::%s" % (case_path, rest), "-q"],
                                  cwd=ROOT, capture_output=True, text=True, timeout=90)
            results[guard] = {"case": case, "mode": MODE, "neutered": names,
                              "verdict": "case failed, so it is about the guard" if done.returncode != 0
                              else "CASE STILL PASSED with the guard neutered"}
        except subprocess.TimeoutExpired:
            results[guard] = {"case": case, "mode": MODE, "neutered": names,
                              "verdict": "case timed out"}
        finally:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(original)
            with open(OUT, "w", encoding="utf-8") as fh:
                json.dump(results, fh, indent=1, sort_keys=True)
    weak = {g: r for g, r in results.items() if r["verdict"] != "case failed, so it is about the guard"}
    print("mode %s: measured %d of %d; %d did not fail when the guard was neutered"
          % (MODE, len(results), len(cases), len(weak)))
    for guard, row in sorted(weak.items()):
        print("   %-32s %s %s" % (guard, row["verdict"], row.get("neutered") or ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
