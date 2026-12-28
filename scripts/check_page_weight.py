#!/usr/bin/env python3
"""What a visitor downloads from this repository, with a budget per file.

The console boots Pyodide from a CDN, so its own weight is the part this repository controls: the
page, the engine it ships beside it, and the stylesheet. A budget turns "it still loads" into a
number that fails when something grows past what was chosen.

    python3 scripts/check_page_weight.py
"""
from __future__ import annotations

import glob
import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECORD = os.path.join(ROOT, "bench", "data", "page-weight.json")

# (what, glob or path, budget in bytes). The budget is what was chosen, not what was measured: it is
# roughly 25% above today's number, so ordinary edits pass and a jump is a decision rather than an
# accident.
BUDGETS = [
    ("landing page", "docs/index.html", 40_000),
    ("console page", "docs/console.html", 30_000),
    ("facts page", "docs/facts.html", 40_000),
    ("site page", "site/index.html", 40_000),
    ("stylesheet", "docs/theme.css", 12_000),
    ("engine shipped with the console", "docs/engine/*.py", 200_000),
]


def main() -> int:
    problems, rows = [], []
    for what, pattern, budget in BUDGETS:
        paths = sorted(glob.glob(os.path.join(ROOT, pattern)))
        if not paths:
            problems.append("%s: nothing matches %s" % (what, pattern))
            continue
        size = sum(os.path.getsize(path) for path in paths)
        rows.append({"what": what, "path": pattern, "files": len(paths), "bytes": size,
                     "budget": budget, "within_budget": size <= budget})
        if size > budget:
            problems.append("%s is %d bytes (%d files), over its %d-byte budget by %d"
                            % (what, size, len(paths), budget, size - budget))
    doc = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "method": "file sizes of what this repository serves; the Pyodide runtime the console "
                  "fetches from a CDN is not counted, because it is not ours to shrink",
        "rows": rows,
        "total_bytes": sum(row["bytes"] for row in rows),
    }
    with open(RECORD, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
        fh.write("\n")
    for problem in problems:
        print("FAIL " + problem)
    if problems:
        return 1
    biggest = max(rows, key=lambda row: row["bytes"])
    print("%d files measured, %d bytes in total; the largest is the %s at %d of its %d-byte budget"
          % (sum(row["files"] for row in rows), doc["total_bytes"], biggest["what"],
             biggest["bytes"], biggest["budget"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
