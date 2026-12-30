#!/usr/bin/env python3
"""An artifact collected before the step that writes it keeps nothing, and passes anyway.

The nightly's upload step sat above the verification step that writes the files it names, with
if-no-files-found: warn - so the first real run would have uploaded nothing, printed a warning and
gone green, and the record the job exists for would never have been kept. This fails on that shape:
in every job, a step that uploads a named file has to come after the step whose run text names it.

    python3 scripts/check_workflow_artifact_order.py
"""
from __future__ import annotations

import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = sorted(glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml")))


def jobs(path):
    """[(job name, [(step index, step text)])] for one workflow, read as text.

    The workflow files are read as text rather than parsed so this runs on a machine with no YAML
    library, which is the machine the runner is installed on.
    """
    lines = open(path, encoding="utf-8").read().splitlines()
    out, name, steps, index, in_jobs = [], None, [], -1, False
    for line in lines:
        if re.match(r"^jobs:\s*$", line):
            in_jobs = True
            continue
        if not in_jobs:
            continue
        m = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if m:
            if name:
                out.append((name, steps))
            name, steps, index = m.group(1), [], -1
            continue
        if re.match(r"^      - ", line):
            index += 1
            steps.append([index, line])
            continue
        if steps:
            steps[-1][1] += "\n" + line
    if name:
        out.append((name, steps))
    return out


def main() -> int:
    problems = []
    checked = 0
    for path in WORKFLOWS:
        try:
            where = os.path.relpath(path, ROOT)
        except ValueError:
            # Windows has a root per drive: a temporary file on C: and a checkout on D: have no
            # relative path, and os.path.relpath raises rather than returning something. A guard that
            # raises is not a guard, so the absolute path is the name of the file here.
            where = path
        for job, steps in jobs(path):
            for idx, text in steps:
                if "upload-artifact" not in text:
                    continue
                checked += 1
                # The block may end at the last line of the file with no newline after it, and a
                # pattern that requires one silently sees no paths at all: found on 2026-12-31 by the
                # case that plants an upload of a file nothing writes at the end of a workflow, where
                # the guard reported "every file it names is written by an earlier step" about a file
                # it had not read.
                m = re.search(r"path:\s*\|?\s*\n((?:\s{10,}\S.*(?:\n|$))+)", text)
                names = re.findall(r"([A-Za-z0-9_.-]+\.[A-Za-z0-9]+)", m.group(1)) if m else []
                for wanted in names:
                    writer = None
                    for other_idx, other in steps:
                        if other_idx >= idx:
                            break
                        if wanted in other:
                            writer = other_idx
                    if writer is None:
                        problems.append("%s: job %r uploads %s, and no earlier step writes it"
                                        % (where, job, wanted))
    for problem in problems:
        print("FAIL " + problem)
    if problems:
        return 1
    print("%d artifact upload(s); every file it names is written by an earlier step" % checked)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
