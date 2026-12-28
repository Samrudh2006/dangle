#!/usr/bin/env python3
"""Re-check a sample of the record with the shipped package and count the agreements.

The record is what the page quotes, and it was written by an engine that has changed
since. Nothing so far compared the two: a verdict that the shipped code no longer
reaches would leave the page quoting a number the tool cannot reproduce, which is the
kind of claim this project is built to avoid making.

This takes a deterministic sample - the first N hosts of each decided verdict, in the
record's own order - re-checks them through the same code path a user's `dangle check`
takes, and writes what agreed and what did not. It never samples the withheld host,
and it never prints a name it did not take from the record's rows.

    python3 bench/agree_with_record.py --per-verdict 5

A disagreement is not automatically a defect: a record is a measurement taken at a
time, and a provider can change what it answers. That is exactly why the result is
written down with the date rather than treated as a pass.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import engine  # noqa: E402

RECORD = os.path.join(ROOT, "bench", "data", "field-cnames.json")
OUT = os.path.join(ROOT, "bench", "data", "verdict-reproduction.json")
# The verdicts worth sampling. dangling is left out on purpose: the record holds one
# withheld host there, and a script that re-checks it would put the name in a log.
SAMPLED = ("claimed", "dead_cname", "not_a_candidate", "unverifiable")


def sample(rows, per_verdict: int):
    picked = []
    for verdict in SAMPLED:
        taken = [r for r in rows if r.get("verdict") == verdict][:per_verdict]
        picked.extend(taken)
    return picked


def _disagreement_class(why: str) -> str:
    """What kind of change produced a different verdict.

    The classes are the ones the record's page already names as volatile, plus the one
    that is a disagreement between two parts of the tool rather than a change in the
    world. Counting them is what makes the record useful for the second kind.
    """
    text = (why or "").lower()
    if "cname_target_missing" in text or "does not exist" in text or "nxdomain" in text:
        return "target_does_not_exist"
    if "wildcard" in text:
        return "provider_answers_every_name"
    if "name or service not known" in text or "timed out" in text or "urlopen error" in text:
        return "the_network_did_not_answer"
    if "bot challenge" in text or "403" in text:
        return "provider_refused_the_request"
    if "no_cname" in text:
        return "the_record_no_longer_has_a_cname"
    if "resource exists" in text or "something other than its unclaimed page" in text:
        return "a_resource_answers_now"
    return "other"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--per-verdict", type=int, default=5)
    ap.add_argument("--record", default=RECORD)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--private-out", default="/tmp/agree-with-record-private.json",
                    help="where a host that re-checks into a finding may be named; never in the repository")
    ap.add_argument("--timeout", type=float, default=10.0)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    with open(args.record, encoding="utf-8") as fh:
        doc = json.load(fh)
    picked = sample(doc["scan"]["rows"], args.per_verdict)
    if not picked:
        print("the record holds no rows to sample", file=sys.stderr)
        return 2

    fpdb = engine.load_fingerprints()
    started = time.time()
    results = engine.scan([r["host"] for r in picked], fpdb, concurrency=args.workers,
                          timeout=args.timeout)
    by_host = {r["host"]: r for r in results}

    rows, agree, private = [], 0, []
    for want in picked:
        got = by_host.get(want["host"]) or {}
        now = got.get("verdict")
        same = now == want["verdict"]
        agree += 1 if same else 0
        row = {"host": want["host"], "recorded": want["verdict"], "now": now,
               "agrees": same, "why": got.get("reason"),
               "class": None if same else _disagreement_class(got.get("reason"))}
        if now == "dangling" and not same:
            # A host the record does not call a finding, re-checked into one. Publishing
            # that is disclosing a finding whose owner has not been told, so the public
            # record keeps the fact and not the name; the name goes to a private file.
            private.append(dict(row))
            row["host"] = "withheld-pending-owner"
            row["why"] = "the re-check reached a finding; the name is in the private file, not here"
        rows.append(row)
    out = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "record_measured_at": doc.get("measured_at"),
        # When the verdicts that were re-checked were actually drawn. A row written before the
        # stamp existed has no "at", and that is stated as unknown rather than filled in from
        # the record's enumeration time, which is a different event.
        "verdicts_drawn": {"oldest": min([r["at"] for r in picked if r.get("at")], default=None),
                           "newest": max([r["at"] for r in picked if r.get("at")], default=None),
                           "unstamped": sum(1 for r in picked if not r.get("at"))},
        "sampled": len(rows),
        "agreed": agree,
        "disagreed": len(rows) - agree,
        "per_verdict": args.per_verdict,
        "verdicts_sampled": list(SAMPLED),
        "seconds": round(time.time() - started, 1),
        "disagreement_classes": {cls: sum(1 for r in rows if r.get("class") == cls)
                                 for cls in sorted({r["class"] for r in rows if r.get("class")})},
        "rule": "the first N hosts of each decided verdict in the record's own order; "
                "dangling is never sampled because the record holds a withheld host there",
        "rows": rows,
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
        fh.write("\n")
    if private:
        with open(args.private_out, "w", encoding="utf-8") as fh:
            json.dump({"measured_at": out["measured_at"], "rows": private}, fh, indent=1)
            fh.write("\n")
        print("%d host(s) re-checked into a finding: named in %s, withheld here"
              % (len(private), args.private_out))
    print("%d of %d sampled verdicts reproduce; wrote %s"
          % (agree, len(rows), os.path.relpath(args.out, ROOT)))
    for row in rows:
        if not row["agrees"]:
            print("  differs: %s recorded %s, now %s" % (row["host"], row["recorded"], row["now"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
