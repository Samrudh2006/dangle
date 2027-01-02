#!/usr/bin/env python3
"""Every guard excused from the local gate must be answered somewhere that is set up to answer it.

land_skip.json lets a landing go through when a guard cannot decide on this box. That is a hole with
a name on it, and a hole with a name on it is only safe if the name is true. So each declaration has
to say where the question is answered instead, and that place has to be set up to answer it: a skip
that says "CI runs it with a token" over a workflow that hands no token is a refusal that is not
true, and a refusal that is not true is worse than a pass.

Three claims are checked, and each was written by a case that failed on it
(tests/test_land_skips_case.py):

  * the declared name is a guard in the gate, so the declaration is about something that runs;
  * the reason names where the question is answered, and a workflow in this repository runs the gate;
  * a reason that says a token is what the guard needs is backed by the step that runs the gate
    receiving that token.

The third is checked on the step, not on the file. The first version of this looked for the token
anywhere in the workflow and was satisfied by a token handed to some other job - which is the same
mistake as a permission granted standing in for a credential delivered, one level in. A token that
the gate step does not receive is not delivered to the guard that needed it.

    python3 scripts/check_land_skips.py
    python3 scripts/check_land_skips.py --skip-file /tmp/land_skip.json --workflows /tmp/wf
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

SKIP_FILE = os.path.join(ROOT, "land_skip.json")
WORKFLOWS = os.path.join(ROOT, ".github", "workflows")

# Where a reason has to point. A declaration that only says "cannot decide here" and stops is a hole
# with no name on it, which is the state this guard exists to refuse.
WHERE = re.compile(r"\bCI\b|workflow|GitHub Actions|scheduled run|nightly run", re.I)
TOKEN = re.compile(r"\btoken\b", re.I)
HANDS_TOKEN = "GITHUB_TOKEN"
RUNS_THE_GATE = "check_all.py"
STEP = re.compile(r"^\s*-\s")


def declared(path: str):
    """(name -> reason, problems) for the file as it stands."""
    if not os.path.exists(path):
        return {}, []
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        return {}, ["land_skip.json could not be read as JSON: %s" % exc]
    if not isinstance(doc, dict):
        return {}, ["land_skip.json must be an object of guard name -> reason, and it is a %s"
                    % type(doc).__name__]
    out = {}
    for name, reason in doc.items():
        if not isinstance(reason, str) or not reason.strip():
            continue  # land.py refuses these; this guard does not repeat its sentence
        out[name] = reason
    return out, []


def workflow_files(directory: str) -> list:
    """[(file name, text)] for every workflow, so a failure can name the file it read."""
    out = []
    if not os.path.isdir(directory):
        return out
    for name in sorted(os.listdir(directory)):
        if not name.endswith((".yml", ".yaml")):
            continue
        with open(os.path.join(directory, name), encoding="utf-8") as fh:
            out.append((name, fh.read()))
    return out


def step_with(text: str, marker: str):
    """The one list item (a step) that contains the marker line, or "" when nothing does.

    A step is a YAML list item at one indent: it starts at the nearest `- ` line above the marker and
    ends at the next `- ` line at that same indent. What the step carries is what the command in it
    receives; a variable in a different step is a different process.
    """
    lines = text.splitlines()
    at = next((i for i, line in enumerate(lines) if marker in line), None)
    if at is None:
        return ""
    start = 0
    for i in range(at, -1, -1):
        if STEP.match(lines[i]):
            start = i
            break
    indent = len(lines[start]) - len(lines[start].lstrip())
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if STEP.match(lines[j]) and len(lines[j]) - len(lines[j].lstrip()) == indent:
            end = j
            break
    return "\n".join(lines[start:end])


def check(skip_file: str = None, workflows: str = None):
    skip_file = skip_file or SKIP_FILE
    workflows = workflows or WORKFLOWS
    """(problems, number of guards excused) for the declaration file as it stands."""
    declared_guards, problems = declared(skip_file)
    if not declared_guards:
        return problems, 0
    import check_all
    gate = {os.path.relpath(path, ROOT).replace(os.sep, "/") for path, _ in check_all.guards()}
    gate |= {os.path.basename(name) for name in gate}
    files = workflow_files(workflows)
    # The steps that actually run the gate: the only places a guard's question can be asked in CI.
    gate_steps = [(name, step) for name, text in files for step in (step_with(text, RUNS_THE_GATE),) if step]
    for name, reason in sorted(declared_guards.items()):
        if name not in gate:
            problems.append("STALE %s is excused and is not a guard in the gate: a declaration about "
                            "something that does not run excuses nothing" % name)
            continue
        if not WHERE.search(reason):
            problems.append("UNANSWERED %s says it cannot decide here and does not say where the "
                            "question is answered instead" % name)
            continue
        if not files:
            problems.append("NO WORKFLOW %s is answered in CI and this repository has no workflow "
                            "that could run it" % name)
            continue
        if not gate_steps:
            problems.append("NO GATE %s is answered in CI and no workflow runs check_all.py, so the "
                            "gate that would ask the question never runs there" % name)
            continue
        if TOKEN.search(reason):
            holders = [where for where, step in gate_steps if HANDS_TOKEN in step]
            if not holders:
                problems.append("NO TOKEN %s says it needs a token and the step that runs the gate "
                                "receives none: a permission granted is not a credential delivered"
                                % name)
    return problems, len(declared_guards)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-file", default=SKIP_FILE)
    ap.add_argument("--workflows", default=WORKFLOWS)
    args = ap.parse_args(argv)
    problems, excused = check(args.skip_file, args.workflows)
    if problems:
        for p in problems:
            print("  FAIL " + p)
        return 1
    if not excused:
        print("ok   no guard is excused from the local gate")
        return 0
    print("ok   %d guard(s) excused from the local gate, each answered somewhere that is set up to "
          "answer it" % excused)
    return 0


if __name__ == "__main__":
    sys.exit(main())
