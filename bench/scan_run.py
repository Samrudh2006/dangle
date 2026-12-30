#!/usr/bin/env python3
"""One end-to-end run of the tool as a stranger would use it, recorded.

`dangle scan <domain>` is the command the page tells people to run, and nothing in
this repository records what it produces: how many hosts certificate transparency
gives back, how many findings, how many requests it spends, how long it takes. A
tool that is measured only on constructed positives has not been measured as a tool.

    python3 bench/scan_run.py --domain example.com --limit 40
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import engine, enumerate as enum_mod, http  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default="example.com")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "scan-run.json"))
    args = ap.parse_args(argv)
    started = time.time()
    found = enum_mod.enumerate_domain(args.domain, ("certspotter", "crt.sh"), timeout=45.0)
    enumerated = time.time() - started
    if not found["hosts"]:
        # A refused enumeration is not a measurement of coverage. Writing it would
        # replace the last run that did enumerate with a 0-host record, and the page
        # would then claim no hosts answered. Keep the record, say why, exit non-zero.
        print(json.dumps({
            "refused": True,
            "domain": args.domain,
            "sources": found["sources"],
            "note": "no hosts enumerated; %s left unchanged"
                    % os.path.relpath(args.out, ROOT),
        }, indent=1))
        return 1
    hosts = found["hosts"][:args.limit]
    fpdb = engine.load_fingerprints()
    http.reset_request_count()
    scan_started = time.time()
    results = engine.scan(hosts, fpdb, concurrency=args.concurrency, timeout=10.0, discover=True)
    elapsed = time.time() - scan_started
    summary = engine.summarise(results)
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "command": "dangle scan %s --limit %d" % (args.domain, args.limit),
        "domain": args.domain,
        "sources": found["sources"],
        "hosts_enumerated": len(found["hosts"]),
        "hosts_checked": len(hosts),
        "enumerate_seconds": round(enumerated, 1),
        "scan_seconds": round(elapsed, 1),
        "requests": http.request_count(),
        "requests_per_host": round(http.request_count() / len(hosts), 2) if hosts else None,
        "summary": summary,
        "decided_by_measurement": sum(1 for r in results if r.get("decided_by") == "differential"),
        "findings": [{"host": r["host"], "decided_by": r.get("decided_by"), "reason": r.get("reason")}
                     for r in results if r["verdict"] == engine.FINDING],
        "results": [{"host": r["host"], "verdict": r["verdict"], "decided_by": r.get("decided_by")}
                    for r in results],
    }
    atomic_io.write_json(args.out, doc, indent=1)
    print(json.dumps({k: v for k, v in doc.items() if k not in ("results",)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
