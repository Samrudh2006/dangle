#!/usr/bin/env python3
"""Every check CI runs has to be a check the local runner runs.

A guard that only exists where a bug was once found stops being a guard the moment a new check is
added. Three repositories were found on 2026-12-29 with a check their CI ran and their local runner
did not, one of them printing "all guards pass" while checking 21 of the 23 things CI checked.

This reads the workflow files, lists the checks CI actually runs, and accounts for each one:

    runs itself        the command is the runner (scripts/check_all.py)
    through a guard    a scripts/check_*.py that the runner enumerates
    through a test     the test suite, which the runner runs
    declared           a check CI runs that this runner cannot, with its reason in
                       scripts/check_all.json under ci_parity_exceptions
    unaccounted        none of the above - a red build

    python3 scripts/check_ci_parity.py
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "scripts", "check_all.json")
WORKFLOWS = sorted(glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml")))
GUARD_DIRS = [d for d in ("scripts", "bench") if os.path.isdir(os.path.join(ROOT, d))]

# The commands that are checks rather than setup. A `pip install` is not a check, and a renderer
# that writes a file is not one either; both are named here so the list stays explicit.
CHECK_PATTERNS = (
    # The runner first: its own name matches the guard pattern, and a check that accounted for
    # itself as a guard would pass while proving nothing.
    (re.compile(r"\bpython3? +scripts/check_all\.py\b"), "runner"),
    (re.compile(r"\bpython3? +-m +pytest\b"), "tests"),
    # Any script, not only one named check_*.py: on 2026-12-31 a fixture step running
    # `python scripts/not_a_guard_at_all.py` was reported as "0 unaccounted", because the pattern
    # only recognised the names this repository happens to use today. A check added under a new
    # name would have been invisible in exactly the way this guard exists to catch.
    (re.compile(r"\bpython3? +((?:scripts|bench)/[A-Za-z0-9_]+\.py)\b"), "script"),
    # The tool itself, run against the live web. A CLI smoke is a check; it is not a script the
    # runner can enumerate, so it is either covered by a test or declared.
    (re.compile(r"(^|[|;&]\s*)dangle +(check|fingerprints|explain|probe|scan)\b"), "cli"),
)


def label(path):
    """A short name for a path, and the path itself when it lives on another drive.

    On Windows a fixture in the temp directory and the checkout can sit on different drives, and
    os.path.relpath raises across drives - which turned the whole guard into a traceback with no
    output the first time it ran in CI on Windows.
    """
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


def run_lines():
    """Every line inside a `run:` block, with its workflow and step for the report."""
    for path in WORKFLOWS:
        rel = label(path)
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        in_run = False
        indent = 0
        step = "?"
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("- name:") or stripped.startswith("name:"):
                step = stripped.split(":", 1)[1].strip()
            if re.match(r"^\s*(- )?run:\s*\|", line):
                in_run = True
                indent = len(line) - len(line.lstrip())
                continue
            if re.match(r"^\s*(- )?run:\s*\S", line):
                yield rel, step, re.sub(r"^\s*(- )?run:\s*", "", line).strip()
                in_run = False
                continue
            if in_run:
                if line.strip() and (len(line) - len(line.lstrip())) <= indent:
                    in_run = False
                    continue
                if stripped:
                    yield rel, step, stripped


def runner_scripts() -> set:
    found = set()
    for folder in GUARD_DIRS:
        for path in glob.glob(os.path.join(ROOT, folder, "check_*.py")):
            if not path.endswith("check_all.py"):
                found.add(label(path))
    return found


def covered_by_a_guard() -> dict:
    """{ci command: guard script} for every guard that declares what it covers.

    A CLI check is not a script the runner enumerates, so without this the parity report can only
    say "CI runs it and the runner does not" even when a guard does run it.
    """
    covered = {}
    for folder in GUARD_DIRS:
        for path in glob.glob(os.path.join(ROOT, folder, "check_*.py")):
            try:
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
            except OSError:
                continue
            match = re.search(r"^COVERS = \((.*?)\)", text, re.S | re.M)
            if not match:
                continue
            for item in re.findall(r"\"([^\"]+)\"", match.group(1)):
                covered[item] = label(path)
    return covered


def declarations() -> dict:
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            return json.load(fh).get("ci_parity_exceptions") or {}
    except (OSError, ValueError):
        return {}


def main(argv=None) -> int:
    global WORKFLOWS
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--workflows" in argv:
        # A fixture workflow, so the guard can be proved to fail on a check nobody declared.
        folder = argv[argv.index("--workflows") + 1]
        WORKFLOWS = sorted(glob.glob(os.path.join(folder, "*.yml")) + glob.glob(os.path.join(folder, "*.yaml")))
    if not WORKFLOWS:
        print("no workflow files found")
        return 1
    runner = runner_scripts()
    covered = covered_by_a_guard()
    declared = declarations()
    seen = {}
    for rel, step, command in run_lines():
        for pattern, kind in CHECK_PATTERNS:
            match = pattern.search(command)
            if not match:
                continue
            key = command if kind != "script" else match.group(1)
            seen.setdefault(key, {"kind": kind, "where": set()})
            seen[key]["where"].add("%s: %s" % (rel, step))
            break

    runs_itself = through_guard = through_test = 0
    unaccounted, proven = [], []
    for key, info in sorted(seen.items()):
        kind = info["kind"]
        if kind == "runner":
            runs_itself += 1
            proven.append((key, "runs itself"))
        elif kind == "tests":
            through_test += 1
            proven.append((key, "through a test"))
        elif kind in ("script", "cli"):
            name = os.path.join("scripts", key) if os.path.exists(
                os.path.join(ROOT, "scripts", key)) else os.path.join("bench", key)
            if kind == "cli":
                if key in covered:
                    through_guard += 1
                    proven.append((key, "through a guard"))
                elif key in declared:
                    proven.append((key, "declared"))
                else:
                    unaccounted.append((key, info["where"]))
                continue
            if name in runner:
                through_guard += 1
                proven.append((key, "through a guard"))
            elif key in declared:
                proven.append((key, "declared"))
            else:
                unaccounted.append((key, info["where"]))
        else:
            unaccounted.append((key, info["where"]))

    declared_unused = sorted(set(declared) - set(seen))
    for key, where in unaccounted:
        print("FAIL CI runs %r (%s) and this runner does not" % (key, ", ".join(sorted(where))))
    for key in declared_unused:
        print("FAIL %r is declared as a CI-only check, and CI does not run it" % key)
    if unaccounted or declared_unused:
        return 1
    # A declaration without a reason is not a declaration: it is the waiver the note in
    # check_all.json warns against, so it counts as unproven instead of declared.
    without_reason = [k for k, v in declared.items() if not str(v or "").strip()]
    if without_reason:
        for key in without_reason:
            print("FAIL %r is declared without a reason" % key)
        return 1
    print("CI runs %d check(s); the runner runs %d itself, %d through a guard, %d through a test; "
          "%d declared; %d unproven; %d unaccounted"
          % (len(seen), runs_itself, through_guard, through_test, len(declared), 0, 0))
    for key, how in proven:
        if how == "declared":
            print("     declared: %s - %s" % (key, declared.get(key)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
