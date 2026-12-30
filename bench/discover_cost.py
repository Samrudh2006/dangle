#!/usr/bin/env python3
"""What the measured channel costs, per host, in requests and in seconds.

The measured channel is on by default, and a default that spends somebody else's
bandwidth has to justify itself with a number. This measures the same hosts twice,
once table-only and once with the measured channel, counting HTTP requests (the
counter in dangle/http.py) and wall clock for each.

    python3 bench/discover_cost.py --out bench/data/discover-cost.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import engine, http  # noqa: E402

sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402


def load_hosts(path, limit):
    with open(path, "r", encoding="utf-8") as fh:
        return [line.strip() for line in fh if line.strip() and not line.startswith("#")][:limit]


def timed(host, fpdb, discover):
    http.reset_request_count()
    started = time.time()
    record = engine.check_host(host, fpdb, discover=discover, timeout=10.0)
    return {"host": host, "verdict": record["verdict"], "decided_by": record.get("decided_by"),
            "requests": http.request_count(), "ms": int((time.time() - started) * 1000)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--positives", default=os.path.join(ROOT, "bench", "data", "positive-set.txt"))
    ap.add_argument("--field", default=os.path.join(ROOT, "bench", "data", "hosts.txt"))
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "discover-cost.json"))
    args = ap.parse_args(argv)
    fpdb = engine.load_fingerprints()
    # The corpus travels with the row: the page states what the field hosts cost separately from what
    # the positives cost, and a sentence that splits a record by host name prefix is a sentence that
    # breaks the first time a host is named differently.
    hosts = ([(h, "positive") for h in load_hosts(args.positives, args.limit)]
             + [(h, "field") for h in load_hosts(args.field, args.limit)])
    rows = []
    for host, corpus in hosts:
        table = timed(host, fpdb, discover=False)
        measured = timed(host, fpdb, discover=True)
        rows.append({"host": host, "corpus": corpus, "table_only": table, "measured": measured,
                     "extra_requests": measured["requests"] - table["requests"],
                     "extra_ms": measured["ms"] - table["ms"],
                     "verdict_changed": table["verdict"] != measured["verdict"]})
        print("  %-46s table %-14s %d req  |  measured %-14s %d req"
              % (host, table["verdict"], table["requests"], measured["verdict"], measured["requests"]),
              flush=True)
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "what": "the same hosts checked with the fingerprint table alone and with the measured channel, "
                "counting HTTP requests and wall clock for each",
        "hosts": len(rows),
        "positives": sum(1 for r in rows if r["corpus"] == "positive"),
        "field": sum(1 for r in rows if r["corpus"] == "field"),
        "table_requests": sum(r["table_only"]["requests"] for r in rows),
        "measured_requests": sum(r["measured"]["requests"] for r in rows),
        "extra_requests": sum(r["extra_requests"] for r in rows),
        "verdicts_changed": sum(1 for r in rows if r["verdict_changed"]),
        "median_extra_ms": sorted(r["extra_ms"] for r in rows)[len(rows) // 2],
        "rows": rows,
    }
    atomic_io.write_json(args.out, doc)
    print(json.dumps({k: v for k, v in doc.items() if k != "rows"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
