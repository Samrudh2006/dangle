#!/usr/bin/env python3
"""Does the fingerprint table still recognise the hostnames its providers serve?

The table is a claim about how each provider names things today. Twice in one day
that claim went stale without anyone touching it: chains moved, an S3 CNAME started
landing on s3-w.us-east-1.amazonaws.com, and a real dangling bucket was read as
not_a_candidate (commit 6262abe).

A static test cannot catch that, because the table is what the test compares
against. Only DNS can. So for every entry this asks DNS for a name in the
provider's own zone and checks whether the chain the provider returns still
matches that entry - the same match_provider call the tool makes on a real host.

    python3 bench/fingerprint_drift.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import dns, engine  # noqa: E402


def probe_host(entry):
    suffix = entry.get("probe_suffix") or (entry.get("suffixes") or [None])[0]
    if not suffix:
        return None
    return "dangle-drift-check." + suffix.lstrip(".")


def check(entry, fpdb, timeout):
    host = probe_host(entry)
    if not host:
        return {"id": entry["id"], "host": None, "recognised": None, "note": "no suffix to probe"}
    chain = dns.cname_chain(host, timeout=timeout)
    found = engine.match_provider(chain, fpdb)
    targets = [hop.get("target") for hop in chain.get("hops", []) if hop.get("target")]
    # A random name in a provider zone that does not alias answers with no CNAME at
    # all (tumblr.com NXDOMAINs it), and that says nothing about whether the table
    # is stale: there is no chain for the table to match. Only a chain the provider
    # actually returned can disagree with the table, so those rows are inconclusive
    # rather than drift, and they are counted apart.
    if not targets:
        status = "no_alias"
    elif found and found["id"] == entry["id"]:
        status = "recognised"
    else:
        status = "drifted"
    return {"id": entry["id"], "host": host, "answered": bool(chain.get("answered")),
            "targets": targets, "status": status,
            "recognised": status == "recognised",
            "matched": found["id"] if found else None,
            "matched_on": found.get("matched_on") if found else None}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "fingerprint-drift.json"))
    ap.add_argument("--timeout", type=float, default=6.0)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)

    fpdb = engine.load_fingerprints()
    started = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(lambda e: check(e, fpdb, args.timeout), fpdb["entries"]))
    probed = [r for r in rows if r["status"] != "no_alias"]
    drifted = [r for r in probed if r["status"] == "drifted"]
    aliasing = len([r for r in rows if r["status"] != "no_alias"])
    record = {"entries": len(fpdb["entries"]), "probed": len(probed), "drifted": len(drifted),
              "no_alias": len(rows) - aliasing,
              "seconds": round(time.time() - started, 1), "timeout_seconds": args.timeout,
              "rows": rows,
              "taken_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    atomic_io.write_json(args.out, record, indent=2, sort_keys=True)

    for r in drifted:
        print("DRIFT %-24s %-38s targets=%s matched=%s" %
              (r["id"], r["host"], ",".join(r["targets"][:3]) or "-", r["matched"]))
    print("%d of %d entries return a chain a table could match; of those %d drifted, %d no_alias (%.1fs)"
          % (len(probed), record["entries"], len(drifted), record["no_alias"], record["seconds"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
