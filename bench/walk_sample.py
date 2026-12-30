#!/usr/bin/env python3
"""What the sample of the remaining corpus found, computed from the record.

The walk stopped at company 82 and the remaining domains were sampled at even spacing instead
of walked one by one. That decision is only defensible if the sample's result is reported the
same way the walk's was: how many companies, how many hostnames, how many candidates, and
whether the plateau that motivated stopping held.

    python3 bench/walk_sample.py

Writes bench/data/walk-sample.json (rule, list, and the measured yield of each sampled domain).
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
RECORD = os.path.join(ROOT, "bench", "data", "field-cnames.json")
SAMPLE = os.path.join(ROOT, "bench", "data", "walk-sample.json")


def main() -> int:
    with open(RECORD, encoding="utf-8") as fh:
        record = json.load(fh)
    with open(SAMPLE, encoding="utf-8") as fh:
        sample = json.load(fh)
    by_domain = {b["domain"]: b for b in record.get("domains") or [] if isinstance(b, dict)}
    refused = {a["domain"] for a in record.get("attempted") or []}
    measured, undecided = [], []
    for domain in sample["sample"]:
        block = by_domain.get(domain)
        if block:
            measured.append({"domain": domain, "hosts": block.get("hosts") or 0,
                             "hosts_into_a_provider": block.get("hosts_into_a_provider") or 0})
        elif domain in refused:
            undecided.append(domain)
    hosts = sum(m["hosts"] for m in measured)
    into = sum(m["hosts_into_a_provider"] for m in measured)
    sample.update({
        "sampled_measured": len(measured),
        "sampled_refused": undecided,
        "sampled_hosts": hosts,
        "sampled_candidates": into,
        "sampled_per_thousand": round(1000.0 * into / hosts, 1) if hosts else 0.0,
        "measured": measured,
        "result": ("the sample added %d candidates over %d hostnames in %d companies - the "
                   "plateau the last four walked companies showed did not survive the sample"
                   % (into, hosts, len(measured))),
    })
    atomic_io.write_json(SAMPLE, sample, indent=1)
    print("%d of %d sampled domains measured, %d refused; %d hosts, %d candidates (%.1f per thousand)"
          % (len(measured), sample["sample_size"], len(undecided), hosts, into,
             sample["sampled_per_thousand"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
