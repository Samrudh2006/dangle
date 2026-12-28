#!/usr/bin/env python3
"""What the shipped table says about the hosts the measured channel could not decide.

The page reports the measured channel with the table switched off, so 30 of the 66
labelled positives get "no page to compare and no verdict either way". A reader takes
that to mean the tool has no answer for those hosts. It is a statement about one
channel, not about the tool: with the shipped table on, those same hosts get verdicts,
and this measures which ones.

It also separates the two reasons a host lands here. A host whose CNAME target matches
no table entry cannot be judged by the table at all; a host the table knows is a
finding, a candidate, or refused on purpose.

    python3 bench/table_on_undecidable.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import engine  # noqa: E402


def check(host, fpdb, timeout):
    try:
        record = engine.check_host(host, fpdb, discover=False, timeout=timeout)
    except Exception as exc:  # a probe that raises is a host with no answer, not a crash
        return {"host": host, "verdict": "error", "provider": None,
                "reason": "%s: %s" % (type(exc).__name__, exc)}
    return {"host": host, "verdict": record["verdict"],
            "provider": (record.get("provider") or {}).get("id"),
            "reason": record.get("reason"),
            "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--discover", default=os.path.join(ROOT, "bench", "data", "discover.json"))
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "table-on-undecidable.json"))
    ap.add_argument("--timeout", type=float, default=8.0)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args(argv)

    with open(args.discover, encoding="utf-8") as fh:
        record = json.load(fh)
    hosts = [r["host"] for r in record.get("rows", [])
             if r.get("corpus") == "positive" and r.get("discovery") == "no_unowned_page_measured"]

    fpdb = engine.load_fingerprints()
    started = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(lambda h: check(h, fpdb, args.timeout), hosts))
    counts, providers = {}, {}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
        if row["provider"] is None:
            providers["no_entry"] = providers.get("no_entry", 0) + 1
        else:
            providers["matched"] = providers.get("matched", 0) + 1
    out = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "source": os.path.relpath(args.discover, ROOT),
           "hosts": len(hosts), "verdicts": counts, "provider_match": providers,
           "seconds": round(time.time() - started, 1), "rows": rows}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(json.dumps({"hosts": len(hosts), "verdicts": counts, "provider_match": providers},
                     indent=1))
    print("%.1fs" % out["seconds"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
