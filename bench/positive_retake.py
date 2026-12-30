#!/usr/bin/env python3
"""Re-take dangle's detection over the same 66 labelled positives, and say what moved.

The four-tool table on the page was measured on 2026-12-24 by running dangle, subzy, subjack and
nuclei over the same names. Re-running the baselines is not possible from this repository alone, so
this does not replace that table: it re-takes dangle alone, on the same names, and records which
verdicts changed since. A verdict is a snapshot of what the provider answered, and this is how far
the snapshot has moved.

    python3 bench/positive_retake.py --workers 8
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
OUT = os.path.join(ROOT, "bench", "data", "positive-retake.json")


def check(host):
    out = subprocess.run([sys.executable, "-m", "dangle", "check", host, "--format", "json"],
                         cwd=ROOT, capture_output=True, text=True, timeout=180)
    if out.returncode not in (0, 1):
        return host, None, (out.stderr or "").strip()[-200:]
    try:
        return host, json.loads(out.stdout)["results"][0], None
    except (ValueError, KeyError):
        return host, None, "no JSON document"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--repeat", type=int, default=1,
                    help="check the same names more than once and record how far the counts move "
                         "between passes; a snapshot with no margin is a number pretending to be exact")
    args = ap.parse_args()
    before = {row["host"]: row for row in json.load(open(os.path.join(ROOT, "bench", "data",
                                                                     "positive-detection.json")))["rows"]}
    hosts = sorted(before)
    now, errors, passes = {}, [], []
    for _ in range(max(1, args.repeat)):
        this_pass = {}
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for host, row, error in pool.map(check, hosts):
                if error:
                    errors.append({"host": host, "error": error})
                    continue
                this_pass[host] = {"verdict": row.get("verdict"), "decided_by": row.get("decided_by"),
                                   "provider": (row.get("provider") or {}).get("service")}
        counts = {}
        for row in this_pass.values():
            counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
        passes.append({"checked": len(this_pass), "dangling": counts.get("dangling", 0),
                       "candidates": counts.get("candidate", 0), "verdicts": counts})
        now = this_pass
    counts = {}
    for row in now.values():
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    changed = [{"host": host, "was": before[host]["verdict"], "now": row["verdict"],
                "decided_by": row["decided_by"]}
               for host, row in now.items() if row["verdict"] != before[host]["verdict"]]
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "how many of the same 66 labelled positives does dangle report today, and which "
                    "verdicts moved since the four-tool table was taken",
        "hosts": len(hosts),
        "checked": len(now),
        "errors": errors,
        "verdicts": counts,
        "dangling": counts.get("dangling", 0),
        "candidates": counts.get("candidate", 0),
        "changed": changed,
        "unchanged": len(now) - len(changed),
        "passes": passes,
        "dangling_range": ([min(p["dangling"] for p in passes), max(p["dangling"] for p in passes)]
                           if passes else None),
        "note": "this is dangle alone and it does not replace the four-tool table, which was measured "
                "with all four tools on 2026-12-24 and stays comparable only as a whole",
        "rows": [{"host": host, **row} for host, row in sorted(now.items())],
    }
    atomic_io.write_json(OUT, doc, indent=1)
    open(OUT, "a").write("\n")
    print("%d of %d checked: %s; %d verdict(s) changed since the table"
          % (doc["checked"], doc["hosts"], ", ".join("%s %d" % kv for kv in sorted(counts.items())),
             len(changed)))
    for row in changed:
        print("  %-45s %-13s -> %-13s (%s)" % (row["host"], row["was"], row["now"], row["decided_by"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
