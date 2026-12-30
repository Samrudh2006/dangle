#!/usr/bin/env python3
"""One estimate for the whole corpus, with the sample folded in.

The page carries three rates that all describe different sets: the walked corpus, the sample of
the rest, and the walked corpus without its densest company. A reader who wants the corpus rate
- which is the question they actually have - can reconstruct none of them from the others. This
folds the sample into the walk: the walked companies are counted, the unwalked remainder is
estimated from the sample's per-company yield, and the uncertainty is a bootstrap over the
sampled companies rather than a guess.

    python3 bench/folded_estimate.py

Writes bench/data/folded-estimate.json.
"""
from __future__ import annotations

import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
DATA = os.path.join(ROOT, "bench", "data")


def _load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        return json.load(fh)


def main() -> int:
    corpus = _load("corpus.json")
    order = [d if isinstance(d, str) else d.get("domain")
             for d in (corpus.get("domains") if isinstance(corpus, dict) else corpus)]
    record = _load("field-cnames.json")
    sample = _load("walk-sample.json")
    by_domain = {b["domain"]: b for b in record.get("domains") or [] if isinstance(b, dict)}
    sampled = [s for s in sample["sample"] if s in by_domain]
    walked = [d for d in order if d in by_domain and d not in set(sample["sample"])]
    if not sampled or not walked:
        print("the record does not hold both a walked corpus and a sample", file=sys.stderr)
        return 2

    def totals(domains):
        return (sum((by_domain[d].get("hosts") or 0) for d in domains),
                sum((by_domain[d].get("hosts_into_a_provider") or 0) for d in domains))

    walked_hosts, walked_into = totals(walked)
    sample_hosts, sample_into = totals(sampled)
    unwalked = max(0, len(order) - len(walked) - len(sampled))
    per_company_hosts = sample_hosts / len(sampled)
    sample_rate = sample_into / sample_hosts if sample_hosts else 0.0
    est_hosts = per_company_hosts * unwalked
    est_into = est_hosts * sample_rate
    folded = 1000.0 * (walked_into + est_into) / (walked_hosts + est_hosts)

    # Bootstrap over the sampled companies: the estimate's spread comes from how much the
    # sampled companies differ from each other, not from a formula that assumes they do not.
    rng = random.Random(20261228)
    draws = []
    for _ in range(2000):
        picks = [rng.choice(sampled) for _ in sampled]
        h = sum((by_domain[d].get("hosts") or 0) for d in picks)
        i = sum((by_domain[d].get("hosts_into_a_provider") or 0) for d in picks)
        if not h:
            continue
        rate = i / h
        draws.append(1000.0 * (walked_into + rate * per_company_hosts * unwalked)
                     / (walked_hosts + per_company_hosts * unwalked))
    draws.sort()
    low = draws[int(0.05 * len(draws))] if draws else folded
    high = draws[int(0.95 * len(draws)) - 1] if draws else folded

    out = {
        "corpus_size": len(order),
        "walked_companies": len(walked),
        "walked_hosts": walked_hosts,
        "walked_candidates": walked_into,
        "walked_per_thousand": round(1000.0 * walked_into / walked_hosts, 1) if walked_hosts else 0.0,
        "sampled_companies": len(sampled),
        "sample_hosts": sample_hosts,
        "sample_candidates": sample_into,
        "sample_per_thousand": round(1000.0 * sample_into / sample_hosts, 1) if sample_hosts else 0.0,
        "sample_refused": len(sample["sample"]) - len(sampled),
        "unwalked_companies": unwalked,
        "estimated_hosts_in_the_rest": round(est_hosts),
        "estimated_candidates_in_the_rest": round(est_into),
        "folded_per_thousand": round(folded, 1),
        "folded_low": round(low, 1),
        "folded_high": round(high, 1),
        "method": "the walked companies are counted; the %d unwalked are estimated from the "
                  "sample's %.1f hostnames and %.1f candidates per company; the range is a "
                  "bootstrap over the %d sampled companies (2000 draws, 5th to 95th percentile)"
                  % (unwalked, per_company_hosts, sample_into / len(sampled), len(sampled)),
        "sampling_rule": sample["rule"],
    }
    atomic_io.write_json(os.path.join(DATA, "folded-estimate.json"), out, indent=1)
    print("folded %.1f per thousand (range %.1f-%.1f) from %d walked + %d sampled of %d corpus "
          "domains; walked %.1f, sample %.1f"
          % (out["folded_per_thousand"], out["folded_low"], out["folded_high"],
             len(walked), len(sampled), len(order), out["walked_per_thousand"],
             out["sample_per_thousand"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
