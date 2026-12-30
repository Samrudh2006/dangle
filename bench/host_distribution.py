#!/usr/bin/env python3
"""How the field corpus is spread across the companies in it.

The page quotes a rate per thousand hosts, and a rate is only readable if a reader can
see what it rests on: twenty-three companies whose host counts run from one to a few
thousand, or twenty-three comparable ones. Three small companies in a row make that
question worth answering with a number rather than a shrug.

    python3 bench/host_distribution.py

Writes bench/data/host-distribution.json. Every figure is computed from the record's own
per-domain blocks, so it moves when the record does and cannot be typed wrong.
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
RECORD = os.path.join(ROOT, "bench", "data", "field-cnames.json")
OUT = os.path.join(ROOT, "bench", "data", "host-distribution.json")


def quantile(values, fraction):
    """The nearest-rank quantile: small samples here, so no interpolation."""
    if not values:
        return 0
    ordered = sorted(values)
    rank = max(1, min(len(ordered), int(round(fraction * len(ordered) + 0.5))))
    return ordered[rank - 1]


def _subset(blocks) -> dict:
    hosts = sum(b.get("hosts") or 0 for b in blocks)
    into = sum(b.get("hosts_into_a_provider") or 0 for b in blocks)
    return {
        "companies": len(blocks),
        "hosts": hosts,
        "hosts_into_a_provider": into,
        "per_thousand": round(1000.0 * into / hosts, 1) if hosts else 0.0,
    }


def _leave_one_out(blocks) -> dict:
    """The rate with the densest company removed, and how many points that company carries."""
    total_hosts = sum(b.get("hosts") or 0 for b in blocks)
    total_into = sum(b.get("hosts_into_a_provider") or 0 for b in blocks)
    if not blocks or not total_hosts:
        return {}
    worst = max(blocks, key=lambda b: (b.get("hosts_into_a_provider") or 0))
    hosts = total_hosts - (worst.get("hosts") or 0)
    into = total_into - (worst.get("hosts_into_a_provider") or 0)
    whole = round(1000.0 * total_into / total_hosts, 1)
    without = round(1000.0 * into / hosts, 1) if hosts else 0.0
    return {"domain": worst.get("domain"), "candidates": worst.get("hosts_into_a_provider") or 0,
            "per_thousand_without": without, "per_thousand": whole,
            "points": round(whole - without, 1)}


def main() -> int:
    with open(RECORD, encoding="utf-8") as fh:
        doc = json.load(fh)
    blocks = [b for b in doc.get("domains") or [] if isinstance(b, dict)]
    if not blocks:
        print("the record holds no domains", file=sys.stderr)
        return 2
    hosts = [b.get("hosts") or 0 for b in blocks]
    into = [b.get("hosts_into_a_provider") or 0 for b in blocks]
    total_hosts = sum(hosts)
    top = sorted(blocks, key=lambda b: -(b.get("hosts") or 0))[:3]
    top_hosts = sum(b.get("hosts") or 0 for b in top)
    top_into = sum(b.get("hosts_into_a_provider") or 0 for b in top)
    out = {
        "companies": len(blocks),
        "hosts": total_hosts,
        "hosts_into_a_provider": sum(into),
        "hosts_median": quantile(hosts, 0.5),
        "hosts_quartile_1": quantile(hosts, 0.25),
        "hosts_quartile_3": quantile(hosts, 0.75),
        "hosts_decile_1": quantile(hosts, 0.1),
        "hosts_decile_9": quantile(hosts, 0.9),
        "companies_under_10_hosts": sum(1 for h in hosts if h < 10),
        "hosts_min": min(hosts),
        "hosts_max": max(hosts),
        "companies_with_no_cname": sum(1 for b in blocks if not (b.get("hosts_with_a_cname") or 0)),
        "companies_with_no_candidate": sum(1 for b in blocks if not (b.get("hosts_into_a_provider") or 0)),
        "top3_share_of_hosts": round(100.0 * top_hosts / max(1, total_hosts), 1),
        "top3_share_of_candidates": round(100.0 * top_into / max(1, sum(into)), 1),
        "top3": [{"domain": b.get("domain"), "hosts": b.get("hosts"),
                  "hosts_into_a_provider": b.get("hosts_into_a_provider")} for b in top],
        # The same figure over the subset of companies with ten or more hostnames. Not a
        # replacement for the total and not a sampling rule: the corpus keeps every
        # company, and both figures are reported side by side with their own company
        # counts, so a reader can see how much of the headline rests on the large ones
        # without either number being computed over a set that changed underneath it.
        "ten_plus": _subset([b for b in blocks if (b.get("hosts") or 0) >= 10]),
        # A capped enumeration makes every host total a floor. Carried here, where the page
        # reads its figures, so the sentence that says so is built from the record rather
        # than remembered.
        "truncated_domains": sorted(b.get("domain") for b in blocks if b.get("truncated")),
        # Domains the certificate sources refused. They are not companies with zero
        # hostnames and they are not in the counts; they are undecided, with the reason
        # the source gave, and a reader is told how many there are.
        "attempted": [{"domain": a.get("domain"), "why": a.get("why"), "at": a.get("at")}
                      for a in doc.get("attempted") or [] if isinstance(a, dict)],
        # A measured zero, not a refusal: the sources answered and there was nothing to find.
        "enumerated_empty": [a.get("domain") for a in doc.get("enumerated_empty") or []
                             if isinstance(a, dict)],
        # Companies whose hostnames came from one certificate source because the other timed
        # out or refused. A missing source can only add names, so those counts are floors in
        # the same sense as a capped enumeration - and the page had no way to say how much of
        # the corpus rests on one source.
        # How much of the headline one company carries. The rate moved eight points when a
        # single company with 115 candidates landed; a reader deserves to see that number
        # beside the rate rather than having to work it out from the top-three share.
        "leave_one_out": _leave_one_out(blocks),
        "single_source": {
            "companies": len([b for b in blocks
                              if len([s for s in b.get("sources") or [] if s.get("ok")]) == 1]),
            "hosts": sum(b.get("hosts") or 0 for b in blocks
                         if len([s for s in b.get("sources") or [] if s.get("ok")]) == 1),
        },
        "truncated_enumerated": sum(b.get("enumerated") or b.get("hosts") or 0
                                    for b in blocks if b.get("truncated")),
        "rule": "every figure is computed from the record's per-domain blocks in bench/data/field-cnames.json; "
                "ten_plus is the same figure over companies with ten or more hostnames, reported beside the "
                "total rather than instead of it",
    }
    atomic_io.write_json(OUT, out, indent=1)
    print("ten or more hostnames: %d companies, %d hosts, %d into a provider (%.1f per thousand)"
          % (out["ten_plus"]["companies"], out["ten_plus"]["hosts"],
             out["ten_plus"]["hosts_into_a_provider"], out["ten_plus"]["per_thousand"]))
    if out["truncated_domains"]:
        print("capped enumeration on %d domain(s): %s - host totals are a floor, not a count"
              % (len(out["truncated_domains"]), ", ".join(out["truncated_domains"])))
    print("%d companies: hosts median %d (q1 %d, q3 %d), range %d-%d; the largest three hold "
          "%.1f%% of the hosts and %.1f%% of the candidates; %d companies have no CNAME at all"
          % (out["companies"], out["hosts_median"], out["hosts_quartile_1"], out["hosts_quartile_3"],
             out["hosts_min"], out["hosts_max"], out["top3_share_of_hosts"],
             out["top3_share_of_candidates"], out["companies_with_no_cname"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
