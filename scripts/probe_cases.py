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

Measured 2027-01-01 on 38 cases, both modes, after two bugs in this probe and one in the census were
fixed - the tuple that iterated a string, the class context that ran to the end of the file, and the
missing read-back that let a mutation which did not land report as a case that passed:

    main       26 of 38 fail - cases about the guard end to end
    below-main 37 of 38 fail - cases about the function they call on the guard
    either     37 of 38

The one left is check_nightly_freshness, whose chosen case is about land.py's landing gate rather than
about the guard: it passes "check_nightly_freshness.py" to a helper as an example name. That is a
census attribution problem of the same kind as the four before it, and it is the last one this probe
can see.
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


def _callable_in_guard(guard: str, name: str) -> bool:
    """Whether the guard module has this attribute and it is callable - a constant is not a decision."""
    import importlib.util
    path = os.path.join(ROOT, "scripts", guard)
    if not os.path.exists(path):
        path = os.path.join(ROOT, "bench", guard)
    stem = os.path.basename(guard)[:-3]
    try:
        spec = importlib.util.spec_from_file_location("probe_" + stem, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception:  # noqa: BLE001 - a guard that will not import here is not a case about it
        return False
    return callable(getattr(module, name, None))


def called_on(guard: str, case: str) -> list:
    """The attribute names the case calls on the guard, in source order."""
    path = case.partition("::")[0]
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        text = fh.read()
    stem = guard[:-3] if guard.endswith(".py") else guard
    # An attribute is a use whether or not it is called here: a case that passes check_live.compare to
    # a helper names the function it is about without a parenthesis in sight. Measured 2027-01-01 - the
    # paren-only pattern missed every case written that way, which is why twelve guards looked as if
    # nothing reached them.
    names = re.findall(r"\b(?:guard|%s)\s*\.\s*(\w+)\b" % re.escape(stem), text)
    return sorted({name for name in names if _callable_in_guard(guard, name)})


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
            # Read it back before believing the run. A mutation that did not land reports as "the case
            # still passed", which reads exactly like a weak case and is the opposite finding - the
            # first version of the below-main mode did that for every guard and nobody could tell from
            # the output. D-49: every programmatic edit asserts that its replacement matched.
            with open(path, encoding="utf-8") as fh:
                landed = fh.read()
            if broken.strip() and broken.strip()[-40:] not in landed:
                results[guard] = {"case": case, "mode": MODE, "neutered": names,
                                  "verdict": "MUTATION DID NOT LAND - the probe cannot report on this"}
                continue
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
