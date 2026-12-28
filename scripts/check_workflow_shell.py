#!/usr/bin/env python3
"""Every `run:` block in the workflows must be something a shell can execute.

A YAML parse accepts a run block that sh cannot run, so a workflow can be valid
YAML, green on the parser, and dead on the runner. On 2026-12-28 a step was written
with a nested heredoc whose terminator was indented; sh ends the heredoc at the
end of the file and runs the body as commands, and bash reports that as a warning
while still exiting 0. That is the case this check exists for: a warning that a
`bash -n` exit code alone would pass.

    python3 scripts/check_workflow_shell.py
"""
from __future__ import annotations

import glob
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Printed beside this guard's result by check_all, so a red CI leg says what the
# guard needed instead of leaving it to be inferred from which platforms failed.
REQUIRES = ("bash",)

def run_blocks(path):
    """Every `run:` block, read from the text.

    Deliberately not YAML-parsed: PyYAML is not a runtime dependency of the
    package, and a guard that passes when its parser is missing is the same hole
    it was written to close. The blocks in these workflows are literal `run: |`
    scalars or one-line `run:` commands, and both shapes are read here.
    """
    found = []
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    job = "?"
    index = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("- name:"):
            index += 1
        if line.startswith("  ") and not line.startswith("   ") and stripped.endswith(":") \
                and not stripped.startswith("-"):
            job = stripped[:-1]
        if stripped.startswith("run: |") or stripped == "run: |":
            indent = len(line) - len(line.lstrip())
            body = []
            i += 1
            while i < len(lines):
                nxt = lines[i]
                if nxt.strip() and (len(nxt) - len(nxt.lstrip())) <= indent:
                    break
                body.append(nxt)
                i += 1
            found.append((job, "block %d" % index, "\n".join(body) + "\n"))
            continue
        inline = None
        if stripped.startswith("run: ") and not stripped.startswith("run: |"):
            inline = stripped[len("run: "):]
        elif stripped.startswith("- run: ") and not stripped.startswith("- run: |"):
            inline = stripped[len("- run: "):]
        if inline is not None:
            found.append((job, "step %d" % index, inline + "\n"))
        i += 1
    return found


def check(script):
    with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False, encoding="utf-8") as fh:
        fh.write(script)
        path = fh.name
    try:
        result = subprocess.run(["bash", "-n", path], capture_output=True, text=True)
    except FileNotFoundError:
        return ["bash is not installed, and this guard needs it (REQUIRES: bash)"]
    finally:
        os.unlink(path)
    problems = []
    if result.returncode != 0:
        last = (result.stderr.strip().splitlines() or [""])[-1]
        problems.append("bash -n failed: %s" % last)
    # A heredoc whose terminator is not at the start of a line ends at EOF, and
    # bash warns and exits 0. Treat the warning as the failure it is.
    if "here-document" in (result.stderr or ""):
        problems.append("heredoc terminator is not at the start of a line")
    return problems


def job_blocks(path: str):
    """(job name, lines) for each job in a workflow, without a YAML library.

    The guards run on a bare interpreter with no dependencies, so this reads the two levels of
    indentation the workflows actually use rather than pulling in a parser.
    """
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    jobs = []
    in_jobs = False
    current, body = None, []
    for line in lines:
        if line.strip() == "jobs:" and not line.startswith(" "):
            in_jobs = True
            continue
        if not in_jobs:
            continue
        if line and not line.startswith(" ") and line.strip():
            break
        if line.startswith("  ") and not line.startswith("   ") and line.rstrip().endswith(":"):
            if current:
                jobs.append((current, body))
            current, body = line.strip()[:-1], []
            continue
        if current:
            body.append(line)
    if current:
        jobs.append((current, body))
    return jobs


def job_rules(workflows):
    """Two standing rules about CI jobs, checked rather than remembered.

    Every job carries timeout-minutes: an unbounded job is one that hangs the queue rather than
    failing. And the termux job never writes to /tmp, because the container clock and the sandbox
    there are not the runner's.
    """
    problems = []
    for path in workflows:
        rel = os.path.relpath(path, ROOT)
        for name, body in job_blocks(path):
            text = "\n".join(body)
            if "timeout-minutes:" not in text:
                problems.append("%s: job %s has no timeout-minutes" % (rel, name))
            if name == "termux" and "/tmp" in text:
                problems.append("%s: the termux job writes to /tmp, which it must not" % rel)
    return problems


def main() -> int:
    workflows = sorted(glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml")))
    if not workflows:
        print("no workflow files found")
        return 1
    total = 0
    # The job rules are failures too, not warnings: a guard that prints FAIL and exits 0 is the
    # shape this file exists to catch in other people's work.
    failures = list(job_rules(workflows))
    for path in workflows:
        for job_name, step_name, script in run_blocks(path):
            total += 1
            for problem in check(script):
                failures.append("%s: job %s, step %r: %s"
                                % (os.path.basename(path), job_name, step_name, problem))
    if failures:
        for line in failures:
            print("FAIL " + line)
        return 1
    print("%d run blocks in %d workflows parse under bash -n, heredoc terminators included"
          % (total, len(workflows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
