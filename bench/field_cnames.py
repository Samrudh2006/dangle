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


def merge_scans(previous, fresh):
    """Every candidate ever scanned, with this run's verdict winning for a host.

    The precision block had the same overwrite problem as the totals: a run over two
    candidates replaced a run over eighteen, and the number a reader would find went from
    "18 scanned, none flagged" to "2 scanned". Rows are kept now, so the block grows.
    """
    if not (previous or {}).get("rows") and (previous or {}).get("hosts", 0) > (fresh or {}).get("hosts", 0):
        # An older block may carry counts without rows, from before this function existed.
        # It cannot be merged row by row, so keep whichever covered more hosts.
        return previous
    rows = {}
    for row in list((previous or {}).get("rows") or []) + list((fresh or {}).get("rows") or []):
        if row.get("host"):
            rows[row["host"]] = row
    if not rows:
        return fresh or previous
    verdicts = {}
    for row in rows.values():
        verdicts[row["verdict"]] = verdicts.get(row["verdict"], 0) + 1
    findings = [f for f in list((previous or {}).get("findings") or []) + list((fresh or {}).get("findings") or [])
                if f.get("host") in rows and rows[f["host"]]["verdict"] == "dangling"]
    return {"hosts": len(rows), "verdicts": verdicts,
            "rows": sorted(rows.values(), key=lambda r: r["host"]),
            "findings": findings}


def merge_blocks(previous, fresh):
    """Every domain ever measured, with the fuller enumeration winning.

    Three overwrite defects in one night, all in this file: a refused run replacing the
    totals with zeros, a scan with nothing to scan replacing the precision block, and a
    re-run that enumerated fewer names replacing a fuller block and moving the rate. A
    record that holds only the last run makes the number follow whichever sources answered;
    this keeps the best evidence per domain instead.
    """
    merged = {}
    for block in list(previous or []) + list(fresh or []):
        domain = block.get("domain")
        if not domain:
            continue
        old = merged.get(domain)
        if old and old.get("hosts", 0) > block.get("hosts", 0):
            continue
        merged[domain] = block
    return [merged[name] for name in sorted(merged)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", action="append", default=[],
                    help="repeatable; each domain is enumerated and measured, and the record "
                         "keeps every one plus the totals across them")
    ap.add_argument("--limit", type=int, default=0, help="0 means every enumerated name")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--timeout", type=float, default=6.0)
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "field-cnames.json"))
    ap.add_argument("--scan", action="store_true",
                    help="run the whole tool over the hosts that point into a provider, which is "
                         "the precision measurement this file exists to make possible")
    args = ap.parse_args(argv)

    started = time.time()
    fpdb = engine.load_fingerprints()
    domains = args.domain or ["huntington.com"]
    blocks, total_hosts, total_into, examples, candidates = [], 0, 0, [], []
    for domain in domains:
        found = enum_mod.enumerate_domain(domain, ("certspotter", "crt.sh"), timeout=45.0)
        hosts = found["hosts"][:args.limit] if args.limit else found["hosts"]
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            rows = list(pool.map(lambda h: cname_of(h, fpdb, args.timeout), hosts))
        into_provider = [r for r in rows if r["provider"]]
        total_hosts += len(rows)
        total_into += len(into_provider)
        examples.extend(into_provider[:5])
        candidates.extend(r["host"] for r in into_provider)
        blocks.append({
            "domain": domain,
            "hosts": len(rows),
            "hosts_with_a_cname": sum(1 for r in rows if r["targets"]),
            "hosts_into_a_provider": len(into_provider),
            "providers": sorted({r["provider"] for r in into_provider}),
            "sources": found["sources"],
        })
        print("  %-20s %5d hosts, %3d into a provider" % (domain, len(rows), len(into_provider)),
              flush=True)
    previous = []
    if os.path.exists(args.out):
        try:
            with open(args.out, encoding="utf-8") as fh:
                previous = json.load(fh).get("domains") or []
        except (OSError, ValueError):
            previous = []
    blocks = merge_blocks(previous, blocks)
    total_hosts = sum(b["hosts"] for b in blocks)
    total_into = sum(b["hosts_into_a_provider"] for b in blocks)
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "domains": blocks,
        "hosts": total_hosts,
        "hosts_with_a_cname": sum(b["hosts_with_a_cname"] for b in blocks),
        "hosts_into_a_provider": total_into,
        "per_thousand": round(1000.0 * total_into / max(1, total_hosts), 1),
        "providers": sorted({p for b in blocks for p in b["providers"]}),
        "examples": examples[:10],
        "seconds": round(time.time() - started, 1),
    }
    if total_hosts == 0:
        # A run where both certificate sources refused is not a measurement of how often
        # real hosts point at providers. Writing it would replace the last real record
        # with a zero and the page would then claim a rate of nothing.
        print("no hosts enumerated for any domain (%s); %s left unchanged"
              % (", ".join(b["domain"] for b in blocks), os.path.basename(args.out)))
        return 1
    previous_scan = {}
    if os.path.exists(args.out):
        try:
            with open(args.out, encoding="utf-8") as fh:
                previous_scan = json.load(fh).get("scan") or {}
        except (OSError, ValueError):
            previous_scan = {}
    if args.scan and candidates:
        scanned = engine.scan(candidates, fpdb, concurrency=args.workers, timeout=10.0, discover=True)
        doc["scan"] = {
            "hosts": len(scanned),
            "verdicts": {v: sum(1 for r in scanned if r["verdict"] == v)
                         for v in sorted({r["verdict"] for r in scanned})},
            "rows": [{"host": r["host"], "verdict": r["verdict"]} for r in scanned],
            "findings": [{"host": r["host"], "reason": r.get("reason"),
                          "decided_by": r.get("decided_by")}
                         for r in scanned if r["verdict"] == engine.FINDING],
        }
        doc["scan"] = merge_scans(previous_scan, doc["scan"])
    elif args.scan:
        # A scan with nothing to scan is not a result. Keeping the previous block is the
        # same rule the totals get above, one level down.
        doc["scan"] = previous_scan
        print("no candidates this run; the previous scan block is kept")
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
        fh.write("\n")
    print(json.dumps({k: v for k, v in doc.items() if k != "examples"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
