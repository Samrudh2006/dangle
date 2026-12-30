#!/usr/bin/env python3
"""Does each entry's claimable flag agree with the list that tracks these providers?

The fingerprint table says, for each provider, whether a name there can be taken over by
somebody else. That is the claim a finding's severity rests on, and tonight one entry was
found citing vendor documentation that did not say it. The community list
(can-i-take-over-xyz) tracks the same providers with a status per row, so the two can be
compared: an entry the list calls "Not vulnerable" and the table calls claimable is a
disagreement a reader deserves to see, whichever of the two is right.

The list is fetched once and parsed, so the record can be re-taken but not hand-edited.

    python3 bench/claim_sources.py
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import engine  # noqa: E402

LIST_URL = "https://raw.githubusercontent.com/EdOverflow/can-i-take-over-xyz/master/README.md"
ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*(Vulnerable|Not vulnerable|Edge case)\s*\|[^|]*\|([^|]*)\|",
                 re.I)


def parse(text):
    """Every provider the list names, keyed by its suffix column when it has one."""
    rows = []
    for line in text.splitlines():
        m = ROW.match(line.strip())
        if not m:
            continue
        name, status, suffix = m.group(1), m.group(2), m.group(3)
        suffix = suffix.replace("`", "").strip().lower().rstrip(".")
        rows.append({"provider": name, "status": status.lower(), "suffix": suffix or None})
    return rows


def _norm(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _tokens(text):
    return {_norm(part) for part in re.split(r"[^A-Za-z0-9]+", text or "") if _norm(part)}


def compare(entries, listed):
    by_suffix = {r["suffix"]: r for r in listed if r["suffix"]}
    rows = []
    for entry in entries:
        suffixes = [s.lstrip(".").lower() for s in entry.get("suffixes") or []]
        hit = next((by_suffix[s] for s in suffixes if s in by_suffix), None)
        if hit is None:
            # Most rows in the list name the provider but leave the suffix column blank, so a
            # suffix-only match reports half the table as unknown. Fall back to the provider
            # name - but by equality, never by substring: a substring match paired "freshdesk"
            # and "zendesk" with the list's "Desk" row, which is a different provider, and
            # reported two disagreements that did not exist (2026-12-28).
            # Word-level equality on both sides: "github-pages" pairs with the list's
            # "Github", "aws-s3" with "AWS/S3". A prefix or suffix test is not enough - it
            # paired "zendesk" with the list's "Desk", a different product, and invented a
            # disagreement (2026-12-28).
            mine = _tokens(entry.get("id")) | _tokens(entry.get("service"))
            hit = next((r for r in listed if _tokens(r["provider"]) & mine), None)
        claimable = bool(entry.get("claimable"))
        row = {"id": entry["id"], "claimable": claimable, "suffixes": suffixes,
               "list_status": (hit or {}).get("status"), "list_provider": (hit or {}).get("provider"),
               "cites_the_list": "can-i-take-over-xyz" in (entry.get("claim_reference")
                                                           or entry.get("reference") or "")}
        if hit is None:
            row["agreement"] = "not_on_the_list"
        elif claimable and hit["status"] == "not vulnerable":
            row["agreement"] = "table_claims_claimable_list_says_no"
        elif not claimable and hit["status"] == "vulnerable":
            row["agreement"] = "table_refuses_list_says_yes"
        else:
            row["agreement"] = "agree"
        rows.append(row)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "claim-sources.json"))
    ap.add_argument("--list-url", default=LIST_URL)
    ap.add_argument("--timeout", type=float, default=20.0)
    args = ap.parse_args(argv)

    fpdb = engine.load_fingerprints()
    req = urllib.request.Request(args.list_url, headers={"User-Agent": "dangle-claims/1.0"})
    with urllib.request.urlopen(req, timeout=args.timeout) as resp:
        text = resp.read().decode("utf-8", "replace")
    listed = parse(text)
    rows = compare(fpdb["entries"], listed)
    counts = {}
    for row in rows:
        counts[row["agreement"]] = counts.get(row["agreement"], 0) + 1
    # How many entries still carry a dispute note. The page used to say the disagreements
    # were "stated rather than resolved", which stopped being true once each of the eight
    # was checked against the provider's own documentation on 2026-12-28: six closed in the
    # list's favour, two in the table's. The count is measured so the sentence can be too.
    open_disputes = len([e for e in fpdb["entries"] if e.get("claim_disputed")])
    record = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "list_url": args.list_url, "list_rows": len(listed),
              "entries": len(fpdb["entries"]), "counts": counts,
              "open_disputes": open_disputes,
              "cites_the_list": len([r for r in rows if r["cites_the_list"]]), "rows": rows}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    atomic_io.write_json(args.out, record, indent=2, sort_keys=True)
    print(json.dumps({"entries": record["entries"], "list_rows": record["list_rows"],
                      "counts": counts, "open_disputes": open_disputes,
                      "cites_the_list": record["cites_the_list"]}, indent=1))
    for row in rows:
        if row["agreement"] != "agree":
            print("  %-24s %-34s list=%s" % (row["id"], row["agreement"], row["list_status"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
