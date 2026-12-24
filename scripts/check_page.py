#!/usr/bin/env python3
"""Every number on the page must come from the committed benchmark.

The page is hand-written and the benchmark is machine-written, so a figure can
drift from the file it claims to report. This check pulls the numbers the page
states and compares each one with bench/results.json.

Usage:
    python scripts/check_page.py
"""

from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "docs", "index.html")
BENCH = os.path.join(ROOT, "bench", "results.json")


def main() -> int:
    with open(PAGE, encoding="utf-8") as fh:
        page = fh.read()
    with open(BENCH) as fh:
        bench = json.load(fh)

    sens = bench["sensitivity"]
    quiet = bench["quietness"]
    live = bench["fingerprint_liveness"]
    dangle = next(t for t in sens["tools"] if t["tool"] == "dangle")
    quiet_dangle = next(t for t in quiet["tools"] if t["tool"] == "dangle")

    wanted = [
        ("targets found", "%d</b><span>of %d" % (dangle["reported"], sens["labelled_positives"])),
        ("real hosts flagged", "%d</b><span>of %d" % (quiet_dangle["flagged"], quiet["hosts"])),
        ("fingerprints live", "%d/%d" % (live["matched"], live["entries"])),
    ]
    problems = []
    for name, rendered in wanted:
        if rendered not in page:
            problems.append("%s: the benchmark produces %r, the page does not show it" % (name, rendered))

    if problems:
        for problem in problems:
            print("page check: " + problem, file=sys.stderr)
        return 1
    print("page numbers match the committed benchmark (%d checks)" % len(wanted))
    return 0


if __name__ == "__main__":
    sys.exit(main())
