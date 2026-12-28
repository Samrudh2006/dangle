#!/usr/bin/env python3
"""How many real company hosts actually point into a takeover-prone provider?

The field corpus cannot measure the differential channel's precision, because none of its
388 hosts carries a CNAME into a provider zone - measured, and stated on the page. That
raises the next question, which is a data question and not a code one: could a field corpus
with candidates in it be built at all, or are real companies' subdomains simply not pointing
at these providers?

This enumerates one company's names the way the tool does, then asks DNS for each one's
CNAME chain and matches it against the fingerprint table. The output is the number that
decides whether a candidate-bearing field corpus is worth building: how many real hosts per
thousand point at a takeover-prone provider.

    python3 bench/field_cnames.py --domain huntington.com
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

from dangle import dns, engine, enumerate as enum_mod  # noqa: E402


def cname_of(host, fpdb, timeout):
    chain = dns.cname_chain(host, timeout=timeout)
    targets = [hop["target"] for hop in chain.get("hops", []) if hop.get("target")]
    provider = engine.match_provider(chain, fpdb) if targets else None
    return {"host": host, "targets": targets,
            "provider": provider["id"] if provider else None,
            "answered": bool(chain.get("answered"))}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default="huntington.com")
    ap.add_argument("--limit", type=int, default=0, help="0 means every enumerated name")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--timeout", type=float, default=6.0)
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "field-cnames.json"))
    args = ap.parse_args(argv)

    started = time.time()
    found = enum_mod.enumerate_domain(args.domain, ("certspotter", "crt.sh"), timeout=45.0)
    hosts = found["hosts"][:args.limit] if args.limit else found["hosts"]
    fpdb = engine.load_fingerprints()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(lambda h: cname_of(h, fpdb, args.timeout), hosts))
    into_provider = [r for r in rows if r["provider"]]
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "domain": args.domain,
        "hosts": len(rows),
        "hosts_with_a_cname": sum(1 for r in rows if r["targets"]),
        "hosts_into_a_provider": len(into_provider),
        "per_thousand": round(1000.0 * len(into_provider) / max(1, len(rows)), 1),
        "providers": sorted({r["provider"] for r in into_provider}),
        "examples": into_provider[:10],
        "sources": found["sources"],
        "seconds": round(time.time() - started, 1),
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
        fh.write("\n")
    print(json.dumps({k: v for k, v in doc.items() if k != "examples"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
