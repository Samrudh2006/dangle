#!/usr/bin/env python3
"""For the providers whose zone answers nothing, does a name that resolves mean anything?

bench/data/refusal-census.json found 21 of 66 providers whose zone answers a random
name with nothing at all over HTTP. The question a name-level capability needs
answered first is what the zone does at DNS, because the two answers point in
opposite directions:

  - if a random name is NXDOMAIN, then a host that resolves under that provider is
    a name somebody created, so resolution itself is a signal;
  - if a random name resolves, the zone answers anything, and resolution is not a
    signal at all.

Two random labels per provider, plus the apex as a control that the resolver
answers this zone at all. Three queries per provider, no retries, no HTTP.

    python3 bench/name_level_signal.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import dns, engine  # noqa: E402

CENSUS = os.path.join(ROOT, "bench", "data", "refusal-census.json")


def probe_zone(zone):
    names = ["dangle-nl-%s.%s" % (hashlib.sha256(("%s%d" % (zone, i)).encode()).hexdigest()[:10], zone)
             for i in (1, 2)]
    rows = [dns.cname_chain(name, timeout=6.0) for name in names]
    apex = dns.cname_chain(zone, timeout=6.0)
    statuses = [row.get("target_status") for row in rows]
    if all(s == "NXDOMAIN" for s in statuses):
        verdict = "silent_zone"
    elif all(s == "NOERROR" for s in statuses):
        verdict = "answers_any_name"
    else:
        verdict = "mixed"
    return {"zone": zone, "random_status": statuses, "verdict": verdict,
            "apex_status": apex.get("target_status"),
            "random_targets": [row.get("target") for row in rows]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "name-level-signal.json"))
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)

    census = json.load(open(CENSUS, encoding="utf-8"))
    zones = sorted({row["zone"] for row in census["rows"] if row.get("kind") == "no_answer"})
    started = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(probe_zone, zones))
    counts = {}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    record = {"zones": len(zones), "counts": counts, "seconds": round(time.time() - started, 1),
              "rows": rows, "taken_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2, sort_keys=True)
        fh.write("\n")
    for row in rows:
        print("%-26s %-18s %s" % (row["zone"], row["verdict"], row["random_status"]))
    print("%d zones from the refusal census: %s (%.1fs)"
          % (len(zones), counts, record["seconds"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
