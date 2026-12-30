#!/usr/bin/env python3
"""What the walk down the corpus is buying, in rank order.

The corpus is 200 domains in Tranco rank order and the walk takes them one at a time.
Rank order is not size order, so the yield per company falls off, and a page that reports
only the running total hides how little the tail of the walk contributes. This measures
the first ten companies walked against the last ten: the number that says whether the next
company is worth the enumeration it costs.

    python3 bench/walk_yield.py

Writes bench/data/walk-yield.json, computed from the record and the corpus order.
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
RECORD = os.path.join(ROOT, "bench", "data", "field-cnames.json")
CORPUS = os.path.join(ROOT, "bench", "data", "corpus.json")
OUT = os.path.join(ROOT, "bench", "data", "walk-yield.json")


def corpus_order() -> list:
    with open(CORPUS, encoding="utf-8") as fh:
        doc = json.load(fh)
    items = doc.get("domains") if isinstance(doc, dict) else doc
    return [d if isinstance(d, str) else d.get("domain") for d in items or []]


def _tally(blocks) -> dict:
    return {
        "companies": len(blocks),
        "hosts": sum(b.get("hosts") or 0 for b in blocks),
        "hosts_into_a_provider": sum(b.get("hosts_into_a_provider") or 0 for b in blocks),
    }


def main() -> int:
    with open(RECORD, encoding="utf-8") as fh:
        doc = json.load(fh)
    by_domain = {b["domain"]: b for b in doc.get("domains") or [] if isinstance(b, dict)}
    refused = [a.get("domain") for a in doc.get("attempted") or [] if isinstance(a, dict)]
    order = [d for d in corpus_order() if d in by_domain or d in refused]
    if not order:
        print("the record holds no corpus domains", file=sys.stderr)
        return 2
    walked = [by_domain.get(d, {"domain": d, "hosts": 0, "hosts_into_a_provider": 0})
              for d in order]
    n = min(10, len(walked) // 2) or 1
    first, last = _tally(walked[:n]), _tally(walked[-n:])
    # The pace, from the blocks that carry when they were measured. A position ("55 of 200")
    # says nothing about when the rest happens; this does, over the window the stamps cover,
    # and the projection is labelled as an extrapolation because that is all it is.
    stamped = sorted((b.get("at"), b.get("domain")) for b in walked if b.get("at"))
    pace = {}
    if len(stamped) >= 2:
        import datetime
        t0 = datetime.datetime.strptime(stamped[0][0], "%Y-%m-%dT%H:%M:%SZ")
        t1 = datetime.datetime.strptime(stamped[-1][0], "%Y-%m-%dT%H:%M:%SZ")
        minutes = max(1.0, (t1 - t0).total_seconds() / 60.0)
        rate = len(stamped) / minutes * 60.0
        left = max(0, len(corpus_order()) - len(order))
        pace = {"companies": len(stamped), "from": stamped[0][0], "to": stamped[-1][0],
                "minutes": round(minutes, 1), "per_hour": round(rate, 1),
                "projected_hours": round(left / rate, 1) if rate else None}
    out = {
        "pace": pace,
        "corpus_size": len(corpus_order()),
        "walked": len(order),
        # The record's own company count, which is not the same number: companies added for
        # their own reasons are in the record and not in the corpus.
        "companies_in_record": len(by_domain),
        "remaining": max(0, len(corpus_order()) - len(order)),
        "refused": refused,
        "window": n,
        "first_window": first,
        "last_window": last,
        "rule": "walked domains in Tranco rank order, taken from bench/data/corpus.json; the first "
                "and last windows are the first and last N walked companies in that order",
    }
    atomic_io.write_json(OUT, out, indent=1)
    print("%d of %d corpus domains walked (%d left); first %d contributed %d hosts and %d "
          "candidates, last %d contributed %d and %d"
          % (out["walked"], out["corpus_size"], out["remaining"], n, first["hosts"],
             first["hosts_into_a_provider"], n, last["hosts"], last["hosts_into_a_provider"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
