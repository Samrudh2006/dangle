#!/usr/bin/env python3
"""Why each host the field scan could not decide was not decided, and what would decide it.

The field candidate scan reports ten hosts as unverifiable. That number is a limit of one
channel - the provider serves the same page for a name nobody registered and for this one,
so the page cannot tell them apart - and D-9 says a provider may declare that the target's
own address decides instead, but only after that is measured for the provider.

This walks the same hosts again and records, for each: the provider the CNAME lands on, the
target, whether the target answered with an address, what page came back, and whether the
address signal measured in bench/data/empty-answer-signal.json applies to that provider. It
decides nothing; it makes the next change decidable.

    python3 bench/unverifiable_hosts.py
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

from dangle import engine  # noqa: E402

FIELD = os.path.join(ROOT, "bench", "data", "field-cnames.json")
ANSWER = os.path.join(ROOT, "bench", "data", "empty-answer-signal.json")


def measured_providers(path=ANSWER):
    """Providers whose target address was measured to track the resource, from the record."""
    with open(path, encoding="utf-8") as fh:
        record = json.load(fh)
    if not record.get("rule_sound"):
        return set()
    # The measurement covers CloudFront distribution names: live names answered with an
    # address, deleted and unregistered ones answered with none.
    return {"cloudfront"}


def hosts(path=FIELD, verdict="unverifiable"):
    with open(path, encoding="utf-8") as fh:
        scan = json.load(fh).get("scan") or {}
    return [row["host"] for row in scan.get("rows") or [] if row.get("verdict") == verdict]


def scan_verdict_by_host(path=FIELD):
    """The verdict the field scan recorded, per host."""
    with open(path, encoding="utf-8") as fh:
        scan = json.load(fh).get("scan") or {}
    return {row["host"]: row.get("verdict") for row in scan.get("rows") or []}


def describe(host, fpdb, decidable, timeout=6.0):
    record = engine._fingerprint_check(host, fpdb, timeout=timeout)
    chain = record.get("dns") or {}
    provider = record.get("provider") or {}
    addresses = chain.get("addresses") or []
    http = record.get("http") or {}
    return {
        "host": host,
        "provider": provider.get("id"),
        "class": provider.get("class"),
        "target": chain.get("target"),
        "target_status": chain.get("target_status"),
        "target_addresses": len(addresses),
        "page_status": http.get("status"),
        "verdict": record.get("verdict"),
        "reason": record.get("reason"),
        "address_would_decide": bool(provider.get("id") in decidable),
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--field", default=FIELD)
    ap.add_argument("--timeout", type=float, default=6.0)
    ap.add_argument("--workers", type=int, default=8,
                    help="how many hosts to walk at once; a corpus of eighty undecided hosts needs "
                         "more than eight to finish inside a command")
    ap.add_argument("--answer", default=ANSWER)
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "unverifiable-hosts.json"))
    args = ap.parse_args(argv)
    fpdb = engine.load_fingerprints()
    decidable = measured_providers(args.answer)
    todo = hosts(args.field)
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        rows = list(pool.map(lambda h: describe(h, fpdb, decidable), todo))
    # A row whose verdict does not reproduce is reported as a disagreement, not as a stale
    # row: one re-walk cannot tell a CNAME that changed from a resolver that answered oddly.
    # Measured 2026-12-28, when a first walk of api.dev.nytimes.com returned no CNAME at all
    # and the next returned the Fastly one - the same host, two answers, minutes apart.
    live_rows = rows
    scan_verdicts = scan_verdict_by_host()
    disagreements = [{"host": r["host"], "scan_verdict": scan_verdicts.get(r["host"]),
                      "rewalk_verdict": r["verdict"]}
                     for r in rows if scan_verdicts.get(r["host"]) not in (None, r["verdict"])]
    counts = {}
    for row in live_rows:
        counts[str(row["provider"])] = counts.get(str(row["provider"]), 0) + 1
    unmeasured = {
        "providers": sorted({str(r["provider"]) for r in live_rows} - decidable),
        "measured_for": sorted(decidable),
        "not_measured_because": "no resource at these providers has been created and deleted to "
                                "watch its name go, and that needs a credential the project has "
                                "no route to; the CloudFront measurement in "
                                "bench/data/empty-answer-signal.json is the only name-release "
                                "rule taken",
        "why_it_matters": "every target in this record answers with an address today, which is a "
                          "fact about the target and not a verdict on the name: at a provider "
                          "whose name-release rule is unmeasured, an address cannot be read as "
                          "'live'. Applying the CloudFront rule here would be the same defect as "
                          "the generic Apache not-found page withdrawn from the Unbounce entry - "
                          "a claim carried by a signal that does not mean what the claim needs "
                          "it to mean",
    }
    record = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "not_measured": unmeasured,
        "what": "each host the field scan could not decide, re-walked: where its CNAME lands, "
                "whether that target answered with an address, and whether the address signal "
                "measured in bench/data/empty-answer-signal.json covers that provider",
        "hosts": len(rows),
        "by_provider": counts,
        "disagrees_with_the_scan": disagreements,
        "address_signal_covers": sorted(decidable),
        "address_would_decide": sum(1 for r in live_rows if r["address_would_decide"]),
        "with_an_address": sum(1 for r in live_rows if r["target_addresses"]),
        "rows": rows,
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    atomic_io.write_json(args.out, record, indent=1)
    print(json.dumps({k: v for k, v in record.items() if k != "rows"}, indent=1))
    for row in rows:
        print("  %-32s %-14s target=%s addresses=%s page=%s %s"
              % (row["host"], row["provider"], row["target"], row["target_addresses"],
                 row["page_status"], "address decides" if row["address_would_decide"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
