#!/usr/bin/env python3
"""Say, for tonight's drifted entries, which of them are known to answer differently by vantage.

The nightly fails when an entry drifts, and that is right: a drift is somebody's page changing. But a
run from a GitHub runner also drifts for a reason that is not the provider - Cloudflare answers a
datacenter address with a redirect or a challenge where a residential probe gets the page the entry
expects. Those entries are recorded in bench/data/vantage.json with both answers.

This reads tonight's record and the vantage record and prints three numbers: how many drifted, how many
of those are on the vantage list, and how many are not. It changes no exit code - the job still fails on
a drift - it just says which of the failures are the tool's blind spot and which need a person.

    python3 bench/vantage_annotate.py fingerprint-verify.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VANTAGE = os.path.join(ROOT, "bench", "data", "vantage.json")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("record", nargs="?", default="fingerprint-verify.json")
    args = ap.parse_args(argv)
    try:
        with open(args.record, encoding="utf-8") as fh:
            tonight = json.load(fh)
    except (OSError, ValueError) as exc:
        print("no record to annotate (%s): the verification step did not write one" % exc)
        return 0
    known = {}
    try:
        with open(VANTAGE, encoding="utf-8") as fh:
            vantage = json.load(fh)
        known = {entry["id"]: entry for entry in vantage.get("entries", []) if entry.get("differs")}
    except (OSError, ValueError):
        print("no vantage record: every drift below is unclassified")
    drifted = [row for row in tonight.get("results", []) if row.get("result") == "drift"]
    explained = [row["id"] for row in drifted if row["id"] in known]
    unexplained = [row["id"] for row in drifted if row["id"] not in known]
    print("%d drifted from this vantage; %d of them are entries that answer differently by vantage "
          "(%s); %d unclassified%s"
          % (len(drifted), len(explained), ", ".join(explained) or "none", len(unexplained),
             (": " + ", ".join(unexplained)) if unexplained else ""))
    for entry_id in explained:
        entry = known[entry_id]
        print("  %-12s runner %s %s / here %s %s"
              % (entry_id, entry["runner"].get("result"), entry["runner"].get("status"),
                 entry["local"].get("result"), entry["local"].get("status")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
