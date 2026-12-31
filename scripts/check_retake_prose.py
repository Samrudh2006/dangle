#!/usr/bin/env python3
"""Hold the re-take sentence on the facts page to the record it names.

The page says "claimed 481 to 484; not_a_candidate 217 to 212; ..." for every verdict in
bench/data/negative-retake.json. That sentence is the one place a reader meets the re-take, and
nothing compared it with the record: change the record and the sentence drifts in silence, which is
the failure check_page_prose exists for elsewhere. This does the same job for this paragraph, with
one addition the generic version cannot do - a verdict that appears in the record and not in the
sentence is refused, because a number the page does not mention is a number it is hiding.

    python3 scripts/check_retake_prose.py
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECORD = os.path.join(ROOT, "bench", "data", "negative-retake.json")
PAGE = os.path.join(ROOT, "docs", "facts.html")

ORDER = ["claimed", "not_a_candidate", "unverifiable", "dead_cname", "dangling", "candidate"]


def show(path):
    """A path as a message should say it, on every platform.

    os.path.relpath raises when the two paths are on different drives, which on Windows is the normal
    case for a fixture in the temp directory beside a checkout on D:. The branch that exists to report a
    missing record crashed instead of reporting it, on both Windows legs at 69aa36f. A message about a
    path is not worth a traceback: fall back to the path as given.
    """
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


def expected_fragments(record):
    before = record.get("before") or {}
    after = record.get("after") or {}
    out = []
    for name in ORDER:
        was, now = before.get(name), after.get(name)
        if was is None and now is None:
            continue
        if was is None:
            out.append((name, "<code>%s</code> is new at %d" % (name, now)))
        elif now is None:
            out.append((name, "<code>%s</code> %d is gone" % (name, was)))
        elif was == now:
            out.append((name, "<code>%s</code> %d unchanged" % (name, now)))
        else:
            out.append((name, "<code>%s</code> %d to %d" % (name, was, now)))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--page", default=PAGE)
    ap.add_argument("--record", default=RECORD)
    args = ap.parse_args(argv)
    if not os.path.exists(args.record):
        print("  FAIL no record at %s" % show(args.record))
        return 1
    with open(args.record, encoding="utf-8") as fh:
        record = json.load(fh)
    with open(args.page, encoding="utf-8") as fh:
        page = fh.read()
    fragments = expected_fragments(record)
    if not fragments:
        print("  FAIL the record carries no counts, so this guard examined nothing")
        return 1
    problems = []
    # A verdict the record carries and this sentence has no place for is the number the page hides, and
    # the docstring has always said so - but only verdicts in ORDER were ever looked at, so a new one was
    # invisible. Measured 2026-12-31, when a case added a verdict to a copy of the record and the guard
    # reported "ok 6 verdict(s)".
    seen = set((record.get("before") or {})) | set((record.get("after") or {}))
    unknown = sorted(name for name in seen if name not in ORDER)
    if unknown:
        problems.append("UNKNOWN the record carries verdict(s) the sentence cannot mention: %s"
                        % ", ".join(unknown))
    for name, fragment in fragments:
        if fragment not in page:
            problems.append("MISSING the page does not say %r" % fragment)
    checked = record.get("checked") or 0
    total = sum((record.get("before") or {}).values())
    if checked and ("%d of the %d scan rows" % (checked, total)) not in page and \
            ("Every one of the %d rows that names a host" % checked) not in page:
        problems.append("MISSING the page does not state how many rows were re-taken (%d of %d)"
                        % (checked, total))
    if problems:
        for p in problems:
            print("  FAIL " + p)
        return 1
    print("ok   %d verdict(s) and the row count checked against bench/data/negative-retake.json"
          % len(fragments))
    return 0


if __name__ == "__main__":
    sys.exit(main())
