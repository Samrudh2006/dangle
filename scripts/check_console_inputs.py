#!/usr/bin/env python3
"""The console has to answer the visitor's own input, and the record has to prove it.

The console is the only part of dangle a stranger runs with their own data, so
"the result is a function of the input" is a claim like any other here: it needs
a measurement in the repository and a guard that fails when the measurement
stops being true.

The record in bench/data/console-inputs.json is written by bench/console_inputs.py,
which drives the live page in a real browser. This guard fails when:

  * the record is missing, or has fewer than two inputs;
  * the inputs do not produce at least two different verdicts - the test the bar
    actually names, two different inputs and two different results;
  * a recorded verdict is not one the engine can produce, which is how a
    hardcoded string would get in;
  * the console file has changed since the record was taken, so the proof is of
    a page that no longer exists;
  * a screenshot the record names is missing;
  * the page threw, or logged an error, while it was being driven - a verdict
    rendered on top of an exception is working by accident;
  * the engine the page served is not the engine in docs/engine/ - the page and the
    code it runs have to be one deploy, not two.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import engine  # noqa: E402

RECORD = os.path.join(ROOT, "bench", "data", "console-inputs.json")
CONSOLE = os.path.join(ROOT, "docs", "console.html")


def main(argv=None) -> int:
    global RECORD
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--record", default=RECORD,
                    help="the measurement to read (a case copies the real one and breaks one thing)")
    args = ap.parse_args(argv)
    RECORD = args.record
    if not os.path.exists(RECORD):
        print("FAIL no record at bench/data/console-inputs.json - run bench/console_inputs.py")
        return 1
    with open(RECORD, "r", encoding="utf-8") as fh:
        record = json.load(fh)
    with open(CONSOLE, "rb") as fh:
        console_sha = hashlib.sha256(fh.read()).hexdigest()
    problems = []
    inputs = record.get("inputs") or []
    if len(inputs) < 2:
        problems.append("only %d input(s) recorded; the test needs at least two" % len(inputs))
    verdicts = [row.get("verdict") for row in inputs]
    distinct = set(v for v in verdicts if v)
    if len(distinct) < 2:
        problems.append("the recorded inputs produced %d distinct verdict(s) (%s); two different "
                        "inputs have to produce two different results"
                        % (len(distinct), ", ".join(sorted(str(v) for v in distinct)) or "none"))
    for verdict in distinct:
        if verdict not in engine.VERDICT_ORDER:
            problems.append("%r is not a verdict the engine can produce" % verdict)
    if record.get("console_sha256") != console_sha:
        problems.append("docs/console.html has changed since the record was taken; re-run "
                        "bench/console_inputs.py against the live page")
    shipped = record.get("shipped_engine") or {}
    if shipped.get("all_match") is not True:
        problems.append("the page's engine was not proven identical to docs/engine/ "
                        "(shipped_engine.all_match is %r)" % shipped.get("all_match"))
    # The record proves the engine that was deployed when it was taken. If the
    # shipped engine has changed since, the proof describes a build that is no
    # longer the one a visitor runs, which is worse than having no proof.
    for row in shipped.get("files") or []:
        path = os.path.join(ROOT, "docs", "engine", row.get("file", ""))
        if not os.path.exists(path):
            problems.append("shipped_engine names %s, which is no longer shipped" % row.get("file"))
            continue
        with open(path, "rb") as fh:
            current = hashlib.sha256(fh.read()).hexdigest()
        if row.get("sha256") and row["sha256"] != current:
            problems.append("docs/engine/%s changed after the record was taken; re-run "
                            "bench/console_inputs.py" % row.get("file"))
    # The page and the tool answer the same question with the same evidence, or one of them is
    # wrong. The console decides on DNS alone, so the comparison is against --no-http.
    agreement = record.get("cli_agreement") or {}
    if not agreement:
        problems.append("the record does not compare the console's verdicts with the command "
                        "line's; re-run bench/console_inputs.py")
    for row in inputs:
        if not row.get("agrees_on_dns_only"):
            problems.append("%s: the console said %r and `dangle check --no-http` said %r on the same "
                            "evidence" % (row.get("host"), row.get("verdict"),
                                          (row.get("cli_no_http") or {}).get("verdict")))
    # The landing page's entry point: Use now has to land on a run, and the name it looks up has
    # to be in the URL so the arrival is deterministic and a reader can see what was checked.
    index = os.path.join(ROOT, "docs", "index.html")
    if os.path.exists(index):
        with open(index, encoding="utf-8") as fh:
            page = fh.read()
        if "console.html?run=1&amp;i=" not in page:
            problems.append("docs/index.html: Use now does not carry ?run=1&i=<name>, so the "
                            "arrival has nothing to look up")
    with open(CONSOLE, encoding="utf-8") as fh:
        source = fh.read()
    for needle in ('params.get("run")', 'params.get("i")'):
        if needle not in source:
            problems.append("docs/console.html does not read %s, so ?run=1 has no entry point"
                            % needle)

    for row in inputs:
        if row.get("page_errors"):
            problems.append("%s threw or logged %d error(s) while it was driven: %s"
                            % (row.get("host"), len(row["page_errors"]),
                               row["page_errors"][0].get("text")))
        shot = row.get("screenshot")
        if not shot or not os.path.exists(os.path.join(ROOT, shot)):
            problems.append("screenshot missing for %s: %s" % (row.get("host"), shot))
    # The page claims a pasted URL, a port and a trailing dot are read as the name inside them. That
    # claim was measured on 2026-12-29 and nothing held it; a normalization that silently changes the
    # question would otherwise look exactly like one that works.
    normalizations = record.get("normalizations") or []
    if not normalizations:
        problems.append("the record does not show what the page does with an input that is not a "
                        "bare hostname; re-run bench/console_inputs.py")
    for row in normalizations:
        if not row.get("as_expected"):
            problems.append("%r was read as %r, and the record says it should be read as another name"
                            % (row.get("typed"), row.get("asked_about")))
        if not row.get("note_present"):
            problems.append("%r: the page's command does not say %r, so a reader cannot see what was "
                            "dropped" % (row.get("typed"), row.get("expected_note")))
        if row.get("asked_about") and row["asked_about"] not in (row.get("page_command") or ""):
            problems.append("%r: the command shown does not name the host that was asked about (%s)"
                            % (row.get("typed"), row["asked_about"]))
        if row.get("page_errors"):
            problems.append("%r threw or logged %d error(s): %s"
                            % (row.get("typed"), len(row["page_errors"]),
                               row["page_errors"][0].get("text")))
    # A field that answers a mouse and ignores a keyboard is not usable by anyone who does not use
    # a mouse. Measured 2026-12-29: Enter did nothing until it was added, so this holds it.
    keyboard = record.get("keyboard") or {}
    if not keyboard:
        problems.append("the record does not show whether Enter in the hostname field runs a lookup; "
                        "re-run bench/console_inputs.py")
    elif not keyboard.get("ran_on_enter"):
        problems.append("Enter in the hostname field did not run a lookup (status %r)"
                        % keyboard.get("status"))
    elif keyboard.get("page_errors"):
        problems.append("pressing Enter threw or logged %d error(s): %s"
                        % (len(keyboard["page_errors"]), keyboard["page_errors"][0].get("text")))
    if problems:
        for problem in problems:
            print("FAIL " + problem)
        return 1
    if len(distinct) < 3 and record.get("verdict_note"):
        print("     %d distinct verdicts: %s" % (len(distinct), record["verdict_note"]))
    print("%d inputs, %d distinct verdicts (%s), console %s, %d screenshots, %d page errors; "
          "%d inputs normalized as the page says, Enter %s"
          % (len(inputs), len(distinct), ", ".join(sorted(distinct)), console_sha[:12],
             len(inputs), sum(len(r.get("page_errors") or []) for r in inputs), len(normalizations),
             "runs a lookup" if (record.get("keyboard") or {}).get("ran_on_enter") else "does nothing"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
