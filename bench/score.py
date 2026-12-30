"""Score the measurements.

Two numbers, kept separate on purpose:

  sensitivity  on a labelled positive set - one unregistered label per provider,
               each a genuinely dangling target, so every one of them is a real
               takeover opportunity. How many does each tool report?

  quietness    on real subdomains of real companies, none of which is a dangling
               record. Every "vulnerable" verdict here is a false positive, and
               each one is listed so it can be checked by hand.

They are not blended into one score: a tool that reports everything has perfect
sensitivity and no quietness, and the whole complaint about takeover scanners is
that they choose the first.
"""
from __future__ import annotations

import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import atomic_io  # noqa: E402


def wilson(successes: int, total: int, z: float = 1.96) -> list:
    if total == 0:
        return [0.0, 0.0]
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return [round(max(0.0, centre - margin), 4), round(min(1.0, centre + margin), 4)]


def load(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    data = os.path.join(here, "data")

    positive = load(os.path.join(data, "positive-set.json"), {"names": []})["names"]
    dangle_positive = load(os.path.join(data, "dangle-positive.json"), {"results": []})["results"]
    baseline_positive = load(os.path.join(data, "baseline-positive-raw.json"), {})
    baseline_hosts = load(os.path.join(data, "baseline-hosts-raw.json"), {})
    ground_truth = load(os.path.join(data, "ground_truth.json"), {"findings": [], "candidates": []})

    n_positive = len(positive)
    dangle_confirmed = sum(1 for r in dangle_positive if r["verdict"] == "dangling")
    dangle_candidate = sum(1 for r in dangle_positive if r["verdict"] == "candidate")

    sensitivity = {
        "labelled_positives": n_positive,
        "what_the_positives_are": ("one random unregistered label per fingerprint entry; every one is a real "
                                   "dangling target at its provider, generated on 2026-12-24"),
        "tools": [
            {"tool": "dangle", "reported": dangle_confirmed, "rate": round(dangle_confirmed / n_positive, 4),
             "ci95": wilson(dangle_confirmed, n_positive),
             "note": "confirmed dangling; a further %d reported as candidates needing a human" % dangle_candidate},
            {"tool": "subzy", "reported": len(baseline_positive.get("subzy", [])),
             "rate": round(len(baseline_positive.get("subzy", [])) / n_positive, 4),
             "ci95": wilson(len(baseline_positive.get("subzy", [])), n_positive), "note": "reports VULNERABLE"},
            {"tool": "subjack", "reported": len(baseline_positive.get("subjack", [])),
             "rate": round(len(baseline_positive.get("subjack", [])) / n_positive, 4),
             "ci95": wilson(len(baseline_positive.get("subjack", [])), n_positive), "note": "run with -a"},
            {"tool": "nuclei", "reported": len(baseline_positive.get("nuclei", [])),
             "rate": round(len(baseline_positive.get("nuclei", [])), 4) if False else
                     round(len(baseline_positive.get("nuclei", [])) / n_positive, 4),
             "ci95": wilson(len(baseline_positive.get("nuclei", [])), n_positive),
             "note": "http/takeovers templates, v3.11.1"},
        ],
    }

    hosts = load(os.path.join(data, "hosts.json"), {"hosts": []})["hosts"]
    n_hosts = len(hosts)
    flagged = {
        "subzy": baseline_hosts.get("subzy", []),
        "subjack": baseline_hosts.get("subjack", []),
        "nuclei": baseline_hosts.get("nuclei", []),
    }
    quietness = {
        "hosts": n_hosts,
        "what_the_hosts_are": ("real subdomains of the Tranco corpus domains, resolved from certificate transparency; "
                               "each was checked by hand and none is a dangling record"),
        "tools": [{"tool": "dangle", "flagged": len(ground_truth.get("findings", [])),
                   "rate": round(len(ground_truth.get("findings", [])) / n_hosts, 4) if n_hosts else 0.0,
                   "ci95": wilson(len(ground_truth.get("findings", [])), n_hosts),
                   "note": "every finding verified by hand and listed in bench/data/ground_truth.json"},
                  {"tool": "subzy", "flagged": len(flagged["subzy"]),
                   "rate": round(len(flagged["subzy"]) / n_hosts, 4) if n_hosts else 0.0,
                   "ci95": wilson(len(flagged["subzy"]), n_hosts),
                   "note": "hosts: %s" % ", ".join(flagged["subzy"][:5])},
                  {"tool": "subjack", "flagged": len(flagged["subjack"]),
                   "rate": round(len(flagged["subjack"]) / n_hosts, 4) if n_hosts else 0.0,
                   "ci95": wilson(len(flagged["subjack"]), n_hosts), "note": "run with -a"},
                  {"tool": "nuclei", "flagged": len(flagged["nuclei"]),
                   "rate": round(len(flagged["nuclei"]) / n_hosts, 4) if n_hosts else 0.0,
                   "ci95": wilson(len(flagged["nuclei"]), n_hosts), "note": "http/takeovers templates"}],
    }

    # A critic can fairly ask whether the nuclei row was run at the narrowest
    # setting. It was not: on 2026-12-27 nuclei was re-run with the full
    # takeover tag set, which pulls in the dns/ takeover templates as well as
    # http/takeovers. Recorded here so the page can say what the wider setting
    # found without pretending the published row was something it was not.
    tags_hosts = []
    tags_path = os.path.join(data, "nuclei-tags-positive.jsonl")
    if os.path.exists(tags_path):
        with open(tags_path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                if row.get("host"):
                    tags_hosts.append(row["host"])
    http_only = set(baseline_positive.get("nuclei", []))
    tags_set = set(tags_hosts)
    nuclei_recheck = {
        "ran_at": "2026-12-27",
        "command": ("nuclei -l positive-set.txt -tags takeover -silent -jsonl "
                    "-c 40 -rate-limit 120 -timeout 6 -retries 1"),
        "version": "v3.11.1",
        "templates_as_of": "2026-12-27",
        "hosts_found": len(tags_set),
        "hosts": sorted(tags_set),
        "gained_since_the_published_row": sorted(tags_set - http_only),
        "lost_since_the_published_row": sorted(http_only - tags_set),
        "note": ("the wider set adds the dns/ takeover templates; nothing matched there, and the one extra host "
                 "came from a http template that was added to nuclei-templates after 2026-12-24"),
    }

    fingerprint_report = load(os.path.join(data, "fingerprints-verify.json"), {})
    doc = {
        "measured_at": "2026-12-24",
        "sensitivity": sensitivity,
        "quietness": quietness,
        "fingerprint_liveness": fingerprint_report.get("summary"),
        "nuclei_full_tag_recheck": nuclei_recheck,
    }
    # One file a reader can cite for the sentence the page publishes, naming the run it came
    # from. The page says "37 of 66 dangling targets found"; until now the only witness was this
    # repository's own results.json, which does not carry the rows the count is over.
    detection = {
        "measured_at": load(os.path.join(data, "dangle-positive.json"), {}).get("run_at"),
        "question": ("of the labelled positive set - one random unregistered label per fingerprint "
                     "entry, each a real dangling target at its provider - how many did dangle "
                     "report as confirmed dangling?"),
        "numerator": dangle_confirmed,
        "denominator": n_positive,
        "rate": round(dangle_confirmed / n_positive, 4) if n_positive else None,
        "candidates_needing_a_human": dangle_candidate,
        "rows": [{"host": r["host"], "provider": r.get("provider"), "verdict": r["verdict"]}
                 for r in dangle_positive],
        "rows_from": "bench/data/dangle-positive.json",
        "positives_from": "bench/data/positive-set.json",
        "not_the_corpus_walk": ("this count is over the 66 provider positives, not over the corpus "
                                "walk (852 candidates, 481 claimed). Same tool, different "
                                "denominator, and the two are never added together."),
    }
    atomic_io.write_json(os.path.join(data, "positive-detection.json"), detection, indent=1)

    out = os.path.join(here, "results.json")
    atomic_io.write_json(out, doc, indent=1)
    print(json.dumps(doc, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
