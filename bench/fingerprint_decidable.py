#!/usr/bin/env python3
"""How many of the fingerprint entries the measured channel cannot decide, and why.

The facts page names the providers it cannot decide, one by one, and nothing counted them. A count is
the number a reader checks against the claim: 21 of 66 is a third of the table being inconclusive, which
is worth saying plainly on the page that admits things rather than leaving a reader to count a list.

    python3 bench/fingerprint_decidable.py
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
OUT = os.path.join(ROOT, "bench", "data", "fingerprint-decidable.json")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    with open(os.path.join(ROOT, "bench", "data", "refusal-census.json"), encoding="utf-8") as fh:
        census = json.load(fh)
    with open(os.path.join(ROOT, "bench", "data", "name-level-signal.json"), encoding="utf-8") as fh:
        signal = {row["zone"]: row for row in json.load(fh).get("rows", [])}
    entries = census.get("entries") or 0
    silent, wildcard = [], []
    for row in census.get("rows", []):
        if row.get("kind") != "no_answer":
            continue
        zone = row.get("zone")
        verdict = (signal.get(zone) or {}).get("verdict")
        (silent if verdict == "silent_zone" else wildcard).append(zone)
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "how many fingerprint entries the measured channel cannot decide",
        "note": ("read from the refusal census and the name-level signal: a zone that answers a name "
                 "nobody registered with nothing at all, or one that answers any name at DNS, cannot "
                 "be asked whether this name is free. The count is over the entries the census "
                 "probed, not over every entry in fingerprints.json."),
        "entries": entries,
        "undecidable": len(silent) + len(wildcard),
        "silent_zone": sorted(silent),
        "answers_any_name": sorted(wildcard),
        "by_reason": {"the zone answers a name nobody registered with nothing at all, at DNS as well":
                      len(silent),
                      "the zone answers any name at DNS, so a name that resolves says nothing":
                      len(wildcard)},
    }
    atomic_io.write_json(args.out, doc, indent=1, sort_keys=True)
    print("%d of %d entries cannot be decided: %d silent zones, %d that answer any name"
          % (doc["undecidable"], entries, len(silent), len(wildcard)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
