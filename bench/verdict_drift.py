#!/usr/bin/env python3
"""How much of the scan block still reads the way it did on the day it was taken.

The page states 852 candidate rows: 481 claimed, 217 not_a_candidate, 84 unverifiable, 69 dead_cname,
1 dangling. Those were decided on 2026-12-28. A verdict is a snapshot of what the provider answered,
and the labelled positives moved by half in five days, so the corpus block is worth asking the same
question of - on a sample, with the sample size stated.

    python3 bench/verdict_drift.py --per-verdict 25 --workers 12
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
OUT = os.path.join(ROOT, "bench", "data", "verdict-drift.json")
SOURCE = os.path.join(ROOT, "bench", "data", "field-cnames.json")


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
    ap.add_argument("--per-verdict", type=int, default=25)
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--seed", type=int, default=20261229,
                    help="fixed, so the sample can be re-taken exactly rather than re-drawn")
    args = ap.parse_args()
    rows = json.load(open(SOURCE))["scan"]["rows"]
    by_verdict = {}
    for row in rows:
        by_verdict.setdefault(row.get("verdict"), []).append(row)
    rng = random.Random(args.seed)
    sample = []
    for verdict, group in sorted(by_verdict.items()):
        picked = rng.sample(group, min(args.per_verdict, len(group)))
        sample.extend({"host": row["host"], "was": verdict} for row in picked)
    now, errors = {}, []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for host, row, error in pool.map(check, [item["host"] for item in sample]):
            if error:
                errors.append({"host": host, "error": error})
                continue
            now[host] = row.get("verdict")
    per = {}
    for item in sample:
        bucket = per.setdefault(item["was"], {"sampled": 0, "checked": 0, "same": 0,
                                              "moved_to": {}})
        bucket["sampled"] += 1
        if item["host"] not in now:
            continue
        bucket["checked"] += 1
        if now[item["host"]] == item["was"]:
            bucket["same"] += 1
        else:
            bucket["moved_to"][now[item["host"]]] = bucket["moved_to"].get(now[item["host"]], 0) + 1
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "of the scan block decided on 2026-12-28, how much still reads the same way",
        "block_size": len(rows),
        "per_verdict_sampled": args.per_verdict,
        "seed": args.seed,
        "sampled": len(sample),
        "checked": len(now),
        "errors": errors,
        "per_verdict": per,
        "totals": {"sampled": sum(b["sampled"] for b in per.values()),
                   "checked": sum(b["checked"] for b in per.values()),
                   "same": sum(b["same"] for b in per.values())},
        "note": "a sample with a fixed seed, not the whole block: the block is 852 rows and this "
                "answers the drift question in a minute. Re-run with the same seed to re-take the "
                "same hosts rather than a fresh draw.",
    }
    atomic_io.write_json(OUT, doc, indent=1)
    open(OUT, "a").write("\n")
    for verdict in sorted(per):
        bucket = per[verdict]
        print("%-15s %d of %d sampled, %d checked, %d still %s%s"
              % (verdict, bucket["sampled"], args.per_verdict, bucket["checked"], bucket["same"],
                 verdict,
                 (", moved: " + ", ".join("%s %d" % kv for kv in sorted(bucket["moved_to"].items())))
                 if bucket["moved_to"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
