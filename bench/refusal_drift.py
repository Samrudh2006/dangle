#!/usr/bin/env python3
"""Do the zones the census called refusals still refuse?

`bench/refusal_census.py` measured, once, that 21 of the 66 provider zones answer a
name nobody registered with nothing at all. The facts page turns that into a
sentence: for those providers the measured channel cannot decide, so the host is
reported unverifiable and a person checks it by hand. That sentence is a claim about
today, taken from a record written yesterday, and a zone that starts answering
random names makes it wrong without anyone touching the repository - the same way
the fingerprint table went stale twice in one day (commit 6262abe).

A static test cannot catch it: the record is what the test would compare against.
So this asks DNS and HTTP again, only for the zones in the refusal class, two names
each, and says which of them changed.

Cost, stated as a promise: two GETs per refusal zone, no retries, no writes to any
provider. The measured count is in the record next to it.

    python3 bench/refusal_drift.py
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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from refusal_census import probe  # noqa: E402

from dangle import http  # noqa: E402


def classify(fresh):
    """What a re-probe of one zone says now, in the census's own vocabulary."""
    answers = fresh.get("answers") or []
    if fresh.get("status") == "no_suffix":
        return "no_suffix"
    if all(a.get("status") is None for a in answers):
        return "still_refuses"
    if fresh.get("status") == "one_page_for_any_name":
        return "answers_one_page"
    return "answers_per_name"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--census", default=os.path.join(ROOT, "bench", "data", "refusal-census.json"))
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "refusal-drift.json"))
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)

    with open(args.census, encoding="utf-8") as fh:
        census = json.load(fh)
    zones = [row for row in census.get("rows", []) if row.get("kind") == "no_answer"]

    http.reset_request_count()
    started = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        fresh = list(pool.map(lambda row: probe({"id": row["id"], "probe_suffix": row["zone"]}), zones))
    rows = []
    for row, got in zip(zones, fresh):
        now = classify(got)
        rows.append({"id": row["id"], "zone": row["zone"], "was": row.get("kind"),
                     "now": now, "changed": now != "still_refuses",
                     "answers": got.get("answers")})

    changed = [r for r in rows if r["changed"]]
    record = {"census_taken_at": census.get("taken_at"), "zones": len(zones),
              "still_refuses": len(rows) - len(changed), "changed": len(changed),
              "requests": http.request_count(), "seconds": round(time.time() - started, 1),
              "rows": rows,
              "taken_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    atomic_io.write_json(args.out, record, indent=2, sort_keys=True)

    for r in changed:
        print("DRIFT %-24s %-26s %s -> %s" % (r["id"], r["zone"], r["was"], r["now"]))
    print("%d of %d refusal zones still answer nothing; %d changed since %s (%.1fs)"
          % (record["still_refuses"], record["zones"], record["changed"],
             record["census_taken_at"], record["seconds"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
