#!/usr/bin/env python3
"""How often a CNAME chain names more than one provider.

`match_provider` attributes a chain to the first provider it sees in it. When a chain
runs example.com -> acme.herokuapp.com -> acme.github.io, the name that has to be
claimable is the last one, so the label would be the wrong provider. This measures
whether that shape occurs in the record at all, which decides whether the attribution
needs to change or only to be documented.

    python3 bench/chain_providers.py --sample 30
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

from dangle import engine  # noqa: E402

RECORD = os.path.join(ROOT, "bench", "data", "field-cnames.json")
OUT = os.path.join(ROOT, "bench", "data", "chain-providers.json")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sample", type=int, default=30)
    ap.add_argument("--timeout", type=float, default=6.0)
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()

    with open(RECORD, encoding="utf-8") as fh:
        doc = json.load(fh)
    rows = [r for r in doc["scan"]["rows"] if r["verdict"] in ("claimed", "dead_cname")]
    hosts = [r["host"] for r in rows[:args.sample]]
    fpdb = engine.load_fingerprints()
    started = time.time()
    multi, checked = [], 0
    for host in hosts:
        chain = engine.dns.cname_chain(host, timeout=args.timeout)
        checked += 1
        ids = []
        for hop in chain.get("hops") or []:
            target = hop.get("target")
            if not target:
                continue
            found = engine._first_match(target, fpdb)
            if found:
                ids.append(found["id"])
        distinct = list(dict.fromkeys(ids))
        if len(distinct) > 1:
            multi.append({"host": host, "providers_in_order": distinct})
    out = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sampled": checked,
        "chains_with_more_than_one_provider": len(multi),
        "rows": multi,
        "seconds": round(time.time() - started, 1),
        "rule": "the first N claimed or dead rows in the record's own order, each chain followed live",
    }
    atomic_io.write_json(args.out, out, indent=1)
    print("%d of %d sampled chains name more than one provider; wrote %s"
          % (len(multi), checked, os.path.relpath(args.out, ROOT)))
    for row in multi:
        print("  %s %s" % (row["host"], " -> ".join(row["providers_in_order"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
