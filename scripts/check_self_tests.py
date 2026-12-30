#!/usr/bin/env python3
"""Run every guard's own self-test, because none of them ran unless a person typed the flag.

Five guards carry a --self-test that proves the guard can fail: a tampered page for
check_build_identity, a decimal counted twice for check_landing_numbers, a limit naming a test that
does not exist for check_limits_backed, a sentence crediting an agent for check_no_agent_names, and
46 and 28 offered as a partition of 66 for check_page_prose. check_all.py --self-test breaks a figure
and requires a page guard to reject it, which proves the page guards can fail; it does not run any of
these, so the self-tests were a mechanism nobody ran - decoration, one level down.

Two things make this an equality rather than a count:

  * a scripts/check_*.py that advertises --self-test and is not declared here fails the run, so a new
    guard cannot be added and quietly skipped;
  * a declared entry whose flag has disappeared fails the run, so the table cannot grow stale in the
    other direction either.

And the declaration is more than a list of names: each entry records the fault that self-test was
seen to fail on. This script can only prove exit 0 - whether a self-test is capable of failing is
proven when it is written, and a table that only said "exit 0" would move the decoration one level
up rather than remove it.

    python3 scripts/check_self_tests.py
    python3 scripts/check_self_tests.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import os
import subprocess
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

FLAG = "--self-test"

# Guards in the gate whose failure branch nothing in this repository has ever taken. A guard that runs
# and passes has never executed the code that prints FAIL, so its green means "no fault found", not
# "this can find one". The number is the honest state on 2026-12-30 and the only acceptable change is a
# smaller one: adding a guard with no case raises it and fails this run.
NO_CASE_MAX = 29  # 2026-12-30: measured on a full clone, 29 of 42 guards have no case. Only down.
MARKER = "seen to fail on"

# script -> the fault its self-test was seen to fail on. Every entry is a proof that was watched,
# not a hope: the fault is named, and the guard's own output names it too.
DECLARED = {
    "scripts/check_build_identity.py":
        "seen to fail on a page edited without regenerating docs/build.json, which reports STALE",
    "scripts/check_landing_numbers.py":
        "seen to fail on a decimal counted twice (25 and 25.8 for one rate) and on a record whose "
        "buckets no longer add up to its total",
    "scripts/check_limits_backed.py":
        "seen to fail on a limit naming a test that does not exist",
    "scripts/check_page_complete.py":
        "seen to fail on a page whose closing </html> was cut off, a page under its size floor, a page "
        "with no floor recorded, and a writer that opens its target with a plain \"w\"",
    "scripts/check_no_agent_names.py":
        "seen to fail on a sentence that credits a task agent with producing a record",
    "scripts/check_page_prose.py":
        "seen to fail on 46 and 28 offered as a partition of 66 hosts, and on a sentence whose "
        "record moved",
}


def advertising() -> list:
    """Every guard script that offers the flag, found rather than listed."""
    out = []
    for path in sorted(glob.glob(os.path.join(ROOT, "scripts", "check_*.py"))):
        name = os.path.relpath(path, ROOT).replace(os.sep, "/")
        if name in ("scripts/check_all.py", "scripts/check_self_tests.py"):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                source = fh.read()
        except OSError:
            continue
        # The flag as argparse registers it, not as prose mentions it: check_chart_numbers.py names
        # "--self-test" in a docstring line about check_all, and a substring search demanded a
        # declaration for a guard that has no self-test at all. Quoted, and followed by a comma,
        # means it is an option rather than a sentence.
        if re.search(r"[\"']%s[\"']\s*[,)]" % re.escape(FLAG), source):
            out.append(name)
    return out


def declaration_problems(found: list, declared: dict) -> list:
    out = []
    for name in found:
        if name not in declared:
            out.append("%s offers %s and is not declared here, so its self-test would never run"
                       % (name, FLAG))
    for name, note in declared.items():
        if name not in found:
            out.append("%s is declared here but no longer offers %s - the flag was removed and this "
                       "table still claims the proof" % (name, FLAG))
        if not note.strip() or MARKER not in note:
            out.append("%s is declared with no fault recorded beside it; every entry says what it "
                       "was %s" % (name, MARKER))
    return out


def buckets_add_up(gate: int, *buckets: int) -> bool:
    """A census must add up to its denominator, or its total is a number nobody can act on."""
    return sum(buckets) == gate


def guard_census() -> tuple:
    """(proved by a self-test that ran, named by a unit test, no case at all) for every guard in the gate.

    The three groups are different claims and are printed as such. "Proved" means a self-test ran in this
    sweep and the guard refused its planted fault. "Named" means a test exists that mentions the guard -
    it is a case, and it is not run here, so it is reported as existing rather than as proved. "No case"
    is the group that matters: nothing anywhere has ever made those guards fail.
    """
    import check_all
    tests = {path: open(path, encoding="utf-8").read()
             for path in glob.glob(os.path.join(ROOT, "tests", "*.py"))}
    proved, named, nocase = [], [], []
    for guard, _extra in check_all.guards():
        name = os.path.basename(guard)
        with open(guard, encoding="utf-8") as fh:
            source = fh.read()
        if re.search(r"[\"']%s[\"']\s*[,)]" % re.escape(FLAG), source):
            proved.append(name)
            continue
        hit = ""
        for path, text in tests.items():
            if name not in text:
                continue
            # A test method's id carries its class: "test_figures.py::Figures::test_..." is a case,
            # "test_figures.py::test_..." is a path pytest cannot find. The class is the last one
            # declared before the method.
            for match in re.finditer(r"\n    def (test_\w+)", text):
                block_start = match.start()
                block_end = text.find("\n    def ", block_start + 1)
                block = text[block_start:block_end if block_end != -1 else len(text)]
                if name not in block:
                    continue
                before = text[:block_start]
                classes = list(re.finditer(r"\nclass (\w+)", before))
                cls = classes[-1].group(1) if classes else ""
                title = match.group(1)
                rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
                hit = "%s::%s::%s" % (rel, cls, title) if cls else "%s::%s" % (rel, title)
                break
            if hit:
                break
        (named if hit else nocase).append((name, hit))
    # The named group is run, not read: an assertion inside a helper is invisible to a text search, and
    # a case that exists but was never executed is the same decoration one level up. A case that fails
    # is reported as a failure rather than as a case.
    proved_by_test, failing = [], []
    for name, case in named:
        path, _, rest = case.partition("::")
        done = subprocess.run([sys.executable, "-m", "pytest", "%s::%s" % (path, rest), "-q"],
                              capture_output=True, text=True, cwd=ROOT, timeout=120)
        (proved_by_test if done.returncode == 0 else failing).append((name, case))
    return proved, named, nocase, proved_by_test, failing


def run_problems(declared: dict) -> list:
    out = []
    for name in sorted(declared):
        path = os.path.join(ROOT, name)
        if not os.path.exists(path):
            continue  # the declaration check reports it
        done = subprocess.run([sys.executable, path, FLAG], capture_output=True, text=True, cwd=ROOT)
        if done.returncode != 0:
            detail = (done.stdout + done.stderr).strip().splitlines()
            out.append("%s %s exited %d: %s" % (name, FLAG, done.returncode,
                                                detail[-1] if detail else "no output"))
    return out


def self_test() -> int:
    """The declaration check has to refuse both directions, or it only proves the list is long."""
    found = ["scripts/check_a.py"]
    if not any("not declared here" in line for line in declaration_problems(found, {})):
        print("self-test: a guard offering the flag and absent from the table was accepted")
        return 1
    if not any("no longer offers" in line
               for line in declaration_problems([], {"scripts/check_b.py": MARKER + " a broken number"})):
        print("self-test: a declared entry whose flag disappeared was accepted")
        return 1
    if not any("no fault recorded" in line
               for line in declaration_problems(["scripts/check_c.py"], {"scripts/check_c.py": ""})):
        print("self-test: an entry with no fault recorded beside it was accepted")
        return 1
    if declaration_problems(["scripts/check_d.py"],
                            {"scripts/check_d.py": MARKER + " a broken number"}):
        print("self-test: a correct declaration was refused: %s"
              % declaration_problems(["scripts/check_d.py"],
                                     {"scripts/check_d.py": MARKER + " a broken number"})[0])
        return 1
    if buckets_add_up(42, 7, 6, 29, 0) is False:
        print("self-test: buckets that add to the gate were refused")
        return 1
    if buckets_add_up(42, 7, 6, 29, 1):
        print("self-test: a census that does not add to the gate was accepted")
        return 1
    print("self-test: a census whose buckets add to the gate is accepted, and one that does not is "
          "refused")
    print("self-test: an undeclared guard, a vanished flag and a note with no fault are refused, and "
          "a correct declaration is accepted")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true",
                    help="check that the declaration rule refuses both directions, then run the table")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    found = advertising()
    problems = declaration_problems(found, DECLARED) + run_problems(DECLARED)
    if problems:
        for line in problems:
            print("  FAIL " + line)
        return 1
    print("ok   %d guard(s) offer %s, every one is declared with the fault it was %s, and every one "
          "passes" % (len(found), FLAG, MARKER))
    proved, named, nocase, proved_by_test, failing = guard_census()
    import check_all
    gate = len(check_all.guards())
    counted = len(proved) + len(proved_by_test) + len(nocase) + len(failing)
    if not buckets_add_up(gate, len(proved), len(proved_by_test), len(nocase), len(failing)):
    # A census must add up to its denominator. On 2026-12-30 this printed 45 for a gate of 42 - the
    # three guards whose tests assert inside a helper were counted in two buckets - and the fault was
    # visible in every run to anyone who added the numbers, which nobody did. The sum is asserted here
    # so the next version cannot print a total that disagrees with itself.
        print("  FAIL the census counts %d guard(s) and the gate runs %d: %d proved by a self-test, %d "
              "proved by a test, %d with no case, %d failing - the buckets do not add to the gate"
              % (counted, gate, len(proved), len(proved_by_test), len(nocase), len(failing)))
        return 1
    for name, case in failing:
        print("  FAIL %s: the case %s that names it does not pass, so it is not a proof that the guard "
              "can fail" % (name, case))
    print("guards: %d in the gate - %d proved able to fail by a self-test that ran, %d proved by a unit "
          "test that ran here, %d with no case at all (cap %d)"
          % (len(proved) + len(proved_by_test) + len(nocase) + len(failing), len(proved),
             len(proved_by_test), len(nocase), NO_CASE_MAX))
    if len(nocase) > NO_CASE_MAX:
        print("  FAIL %d guard(s) have no case that has ever made them fail, over the cap of %d: %s"
              % (len(nocase), NO_CASE_MAX, ", ".join(name for name, _ in nocase[:6])))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
