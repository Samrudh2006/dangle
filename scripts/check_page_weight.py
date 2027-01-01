#!/usr/bin/env python3
"""What a visitor downloads from this repository, with a budget per file.

The console boots Pyodide from a CDN, so its own weight is the part this repository controls: the
page, the engine it ships beside it, and the stylesheet. A budget turns "it still loads" into a
number that fails when something grows past what was chosen.

    python3 scripts/check_page_weight.py
    This compares the committed record with a fresh measurement and fails when they differ; it
    never rewrites the record. To re-record deliberately, run it with --write and commit the
    result - a check that writes is a renderer, and this repository has been bitten by that.
"""
from __future__ import annotations

import glob
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _record import settle  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECORD = os.path.join(ROOT, "bench", "data", "page-weight.json")

# (what, glob or path, budget in bytes, expected number of files). The budget is what was chosen,
# not what was measured: roughly 25% above today's number, so ordinary edits pass and a jump is a
# decision rather than an accident. The file count is here because bytes alone do not see a bundle
# growing sideways: eleven modules becoming thirteen with the same total passes a byte budget and
# is exactly the change that adds a dependency without anybody deciding to.
BUDGETS = [
    # 40_500 from 40_000 on 2027-01-01: the build line and the script that fills it, which the fleet
    # standard requires on the page (soc-suite docs/land-gate-handoff.md at 54ba4f7). Raised by the
    # amount the feature needs and no more - the line plus its script tag measured 96 bytes over.
    ("landing page", "docs/index.html", 40_500, 1),
    ("console page", "docs/console.html", 30_000, 1),
    ("facts page", "docs/facts.html", 40_000, 1),
    ("site page", "site/index.html", 40_000, 1),
    ("stylesheet", "docs/theme.css", 12_000, 1),
    ("engine shipped with the console", "docs/engine/*", 200_000, 11),
]


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true",
                    help="rewrite the committed record with this measurement, deliberately; the default "
                         "is to compare the record against it and fail when they differ")
    args = ap.parse_args(argv)
    problems, rows = [], []
    for what, pattern, budget, expected_files in BUDGETS:
        paths = sorted(glob.glob(os.path.join(ROOT, pattern)))
        if not paths:
            problems.append("%s: nothing matches %s" % (what, pattern))
            continue
        size = sum(os.path.getsize(path) for path in paths)
        rows.append({"what": what, "path": pattern, "files": len(paths),
                     "expected_files": expected_files, "bytes": size, "budget": budget,
                     "within_budget": size <= budget and len(paths) == expected_files})
        if size > budget:
            problems.append("%s is %d bytes (%d files), over its %d-byte budget by %d"
                            % (what, size, len(paths), budget, size - budget))
        if len(paths) != expected_files:
            problems.append("%s is %d files and the record expects %d (%s); a bundle that changes "
                            "shape is a decision, not a side effect"
                            % (what, len(paths), expected_files,
                               ", ".join(sorted(os.path.basename(p) for p in paths))))
    doc = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "method": "file sizes of what this repository serves; the Pyodide runtime the console "
                  "fetches from a CDN is not counted, because it is not ours to shrink",
        "rows": rows,
        "total_bytes": sum(row["bytes"] for row in rows),
    }
    problem = settle(doc, RECORD, args.write, "scripts/check_page_weight.py")
    if problem:
        problems.append(problem)
    for problem in problems:
        print("FAIL " + problem)
    if problems:
        return 1
    biggest = max(rows, key=lambda row: row["bytes"])
    print("%d files measured, %d bytes in total; the largest is the %s at %d of its %d-byte budget "
          "in %d file(s)"
          % (sum(row["files"] for row in rows), doc["total_bytes"], biggest["what"],
             biggest["bytes"], biggest["budget"], biggest["files"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
