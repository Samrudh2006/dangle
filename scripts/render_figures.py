#!/usr/bin/env python3
"""Write results/figures.json: every published figure, the file it lives in, and the key inside it.

A citation reads results/figures.json at HEAD, so the file has to be generated from the records
rather than typed: a hand-written value is a value with no owner. Each entry names a record and a
key inside it; this script resolves the key, formats the value, and writes it. --check recomputes
and fails on any disagreement, including a figure that no longer resolves at all.

    python3 scripts/render_figures.py            # write
    python3 scripts/render_figures.py --check    # verify, exit 1 on any disagreement
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone

import atomic_io  # noqa: E402  (scripts/ on sys.path)
import stamp  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "figures.json")

FIELD = "bench/data/field-cnames.json"
VERIFY = "bench/data/fingerprints-verify.json"
FOLDED = "bench/data/folded-estimate.json"
FLAT = "bench/data/flattened-scan.json"
CONSOLE = "bench/data/console-inputs.json"
RESULTS = "bench/results.json"
RUNNER = "bench/results/runner.json"
# The files this tool reads. The stamp is the newest of their modification times, so a build over
# unchanged inputs is byte-identical. bench/metrics.json is deliberately not here: it is generated,
# and a generated file's mtime is a consequence of the last build rather than an input to this one.
INPUTS = [RUNNER]
RETAKE = "bench/data/positive-retake.json"
DRIFT = "bench/data/verdict-drift.json"
UNDECIDED = "bench/data/undecided-reasons.json"
PRESENTED = "bench/data/tls-presented.json"
UNREACHED = "bench/data/unreached-targets.json"
RESOLUTION = "bench/data/resolution-stability.json"
DECIDABLE = "bench/data/fingerprint-decidable.json"
VANTAGE = "bench/data/vantage.json"

# name, file, keys, op, note. op is how several keys become one value:
#   value  one key, printed as it is      ratio  two keys, "a/b"      range  two keys, "low-high"
#   count  one key holding a list, its length             sum  several keys added
FIGURES = [
    ("Companies in the corpus", FIELD, ["domains"], "count",
     "Tranco rank 5000-200000, rank % 975 == 0; the list is the corpus and the denominator"),
    ("Hostnames enumerated", FIELD, ["hosts"], "value",
     "certificate transparency subdomains of every corpus company"),
    ("Hostnames with a CNAME", FIELD, ["hosts_with_a_cname"], "value",
     "of the hostnames enumerated, the ones with a CNAME to follow"),
    ("Hostnames into a takeover-prone provider", FIELD, ["hosts_into_a_provider"], "value",
     "the CNAME ends inside a provider that hands out names"),
    ("Hostnames into a provider, per thousand", FIELD, ["per_thousand"], "value",
     "the same figure over every hostname enumerated, not over a sample"),
    ("Candidate rows scanned", FIELD, ["scan", "hosts"], "value",
     "rows re-decided under the apex-target rule; every candidate, none dropped"),
    ("Claimed", FIELD, ["scan", "verdicts", "claimed"], "value",
     "the provider says the name is taken"),
    ("Not a candidate", FIELD, ["scan", "verdicts", "not_a_candidate"], "value",
     "no CNAME into a takeover-prone provider, or a name that does not exist"),
    ("Unverifiable", FIELD, ["scan", "verdicts", "unverifiable"], "value",
     "the run could not decide: a loop, a chain that never ends, a resolver that would not answer"),
    ("Dead CNAME", FIELD, ["scan", "verdicts", "dead_cname"], "value",
     "the chain ends at a name that does not resolve"),
    ("Dangling", FIELD, ["scan", "verdicts", "dangling"], "value",
     "confirmed dangling; the only verdict that is a finding"),
    ("Fingerprints matched", VERIFY, ["summary", "matched", "summary", "entries"], "ratio",
     "each fingerprint re-probed against its live provider"),
    ("Fingerprints drifted", VERIFY, ["summary", "drifted"], "value",
     "a provider that changed its unregistered-name page since the entry was written"),
    ("Fingerprints unprobeable", VERIFY, ["summary", "unprobeable"], "value",
     "a provider that refuses the probe; counted as unknown, never as matched"),
    ("Folded estimate per thousand", FOLDED, ["folded_per_thousand"], "value",
     "the corpus estimate that leads the page: walked companies counted, the rest estimated"),
    ("Folded estimate range", FOLDED, ["folded_low", "folded_high"], "range",
     "bootstrap over the sampled companies, 5th to 95th percentile"),
    ("Undecidable rows whose certificate does not name the host", PRESENTED,
     ["groups", "the certificate does not name the host", "count"], "value",
     "read from the handshake without trusting it; the verdict does not change"),
    ("Undecidable rows whose chain verifies now", PRESENTED, ["verifies_in_this_pass"], "value",
     "the certificate is not what stops these rows, which is why the reasons are re-taken rather than assumed"),
    ("Rows that never reach a certificate, ending at a target that does not resolve", UNREACHED,
     ["groups", "the CNAME target does not resolve", "count"], "value",
     "the chain ends at nothing, which is not the same fact as a machine that does not answer"),
    ("Undecidable rows that never give an address when asked twenty times", RESOLUTION,
     ["reasked_never_resolves"], "value",
     "asked again rather than once; a single lookup was deciding these verdicts"),
    ("Fingerprint entries the measured channel cannot decide", DECIDABLE, ["undecidable"], "value",
     "zones that answer a name nobody registered with nothing, or answer any name at all"),
    ("Fingerprint entries probed", DECIDABLE, ["entries"], "value",
     "the denominator the count above is over"),
    ("Fingerprint entries that answer differently by vantage", VANTAGE, ["differ_by_vantage"], "value",
     "the same entries probed from the nightly's runner and from here"),
    ("Walked per thousand", FOLDED, ["walked_per_thousand"], "value",
     "the walked companies on their own; a walk, not a sample"),
    ("Sample per thousand", FOLDED, ["sample_per_thousand"], "value",
     "the systematic sample on its own; every 7th company in rank order, stated as systematic"),
    ("Flattened CNAMEs, cloudflare", FLAT, ["per_resolver", "cloudflare", "flattened"], "value",
     "of the rows whose verdict is not_a_candidate; a resolver that serves no CNAME would hide a chain"),
    ("Flattened CNAMEs, google", FLAT, ["per_resolver", "google", "flattened"], "value",
     "the same question put to the second resolver"),
    ("Console boot, warm", CONSOLE, ["boot_ms_warm"], "value",
     "a warm boot: the runtime is already cached. The cold boot fetches it from a CDN and is recorded "
     "beside this one rather than averaged into it"),
    ("Console boot, cold", CONSOLE, ["boot_ms_cold"], "value",
     "the first boot of a run, which fetches the runtime from a CDN"),
    ("Console inputs agreeing with the CLI", CONSOLE,
     ["cli_agreement", "agree_on_dns_only", "cli_agreement", "inputs"], "ratio",
     "the browser console against dangle check --no-http on the same evidence"),
    ("Labelled positives", RESULTS, ["sensitivity", "labelled_positives"], "value",
     "one random unregistered label per fingerprint entry, every one a real dangling target",
     "Labelled dangling targets"),
    ("Noise hosts checked", RESULTS, ["quietness", "hosts"], "value",
     "real subdomains of corpus companies, checked by hand, none a dangling record"),
    ("Dangling targets found", RESULTS,
     ["sensitivity", "tools", {"where": {"tool": "dangle"}, "take": "reported"}], "value",
     "confirmed dangling by dangle on the 66 labelled targets; a further 13 came back as candidates "
     "needing a human", "Dangling targets found"),
    ("Real subdomains flagged", RESULTS,
     ["quietness", "tools", {"where": {"tool": "dangle"}, "take": "flagged"}], "value",
     "of the real company subdomains, how many dangle called a finding - none, each verified by hand",
     "Real subdomains flagged"),
    ("Real subdomains flagged by subzy", RESULTS,
     ["quietness", "tools", {"where": {"tool": "subzy"}, "take": "flagged"}], "value",
     "of the same real subdomains, how many subzy called a takeover - two, both live pages",
     "Real subdomains flagged by subzy"),
    ("Real subdomains flagged by subjack", RESULTS,
     ["quietness", "tools", {"where": {"tool": "subjack"}, "take": "flagged"}], "value",
     "of the same real subdomains, how many subjack called a takeover - none",
     "Real subdomains flagged by subjack"),
    ("Real subdomains flagged by nuclei", RESULTS,
     ["quietness", "tools", {"where": {"tool": "nuclei"}, "take": "flagged"}], "value",
     "of the same real subdomains, how many nuclei called a takeover - none",
     "Real subdomains flagged by nuclei"),
    ("Fingerprint entries live", VERIFY, ["summary", "entries"], "value",
     "the provider entries re-probed against their live providers", "Fingerprint entries live"),
    ("Labelled positives still dangling on the re-take", RETAKE, ["dangling"], "value",
     "of the 66 labels that were dangling on 2026-12-24, how many still read dangling on the "
     "re-take; the labels decay and the table stays a snapshot of the day it was taken"),
    ("Labelled positives that changed verdict", RETAKE, ["changed"], "count",
     "how many of the 66 no longer read the same way, most of them because the provider answers "
     "differently now"),
    ("Sampled corpus rows still reading the same way", DRIFT, ["totals", "same"], "value",
     "of the rows the scan block decided on 2026-12-28, re-checked on a seeded sample; the block is "
     "stable where the labelled positives decayed"),
    ("Sampled corpus rows checked", DRIFT, ["totals", "checked"], "value",
     "the denominator for the row above; the withheld host is not checked and not counted"),
    ("Undecided rows whose provider failed TLS verification", UNDECIDED,
     ["groups", "TLS verification failed at the provider", "count"], "value",
     "the largest single reason the scan block could not decide a row: the tool refuses to ignore a "
     "certificate it cannot verify, so the row stays undecided rather than being read through it"),
    ("Undecided rows re-checked", UNDECIDED, ["checked"], "value",
     "every row the block called unverifiable, asked again; the reasons are what the tool says now"),
    ("Tests in the suite", RUNNER, ["tests"], "value",
     "collected and run by scripts/check_all.py, which writes this record after a green run"),
    ("Guards in the runner", RUNNER, ["guards"], "value",
     "enumerated and run by scripts/check_all.py; the floor is recorded beside it"),
]


def resolve(doc, keys):
    """Follow a key path. A pair of paths (a, b) is read as two lookups, not one long path.

    A path element written as {"where": {...}, "take": "field"} picks the one row of a list whose
    fields match. The baseline records hold one row per tool, and picking by tool name is the
    difference between reading dangle's number and reading whichever row happens to be first.
    """
    value = doc
    for key in keys:
        if isinstance(key, dict) and "where" in key:
            rows = [row for row in value
                    if all(row.get(k) == v for k, v in key["where"].items())]
            if len(rows) != 1:
                raise KeyError("where %r matched %d rows" % (key["where"], len(rows)))
            value = rows[0][key["take"]]
        elif isinstance(value, list) and isinstance(key, int):
            value = value[key]
        elif isinstance(value, dict) and key in value:
            value = value[key]
        else:
            raise KeyError(key)
    return value


def pairs(keys):
    """(a, b) when the op takes two keys: the list is two paths end to end, split at the middle."""
    half = len(keys) // 2
    return keys[:half], keys[half:]


def figure_value(doc, keys, op):
    if op == "value":
        return resolve(doc, keys)
    if op == "count":
        return len(resolve(doc, keys))
    if op == "sum":
        return sum(resolve(doc, keys))
    a, b = pairs(keys)
    left, right = resolve(doc, a), resolve(doc, b)
    if op == "ratio":
        return "%s/%s" % (left, right)
    if op == "range":
        return "%s-%s" % (left, right)
    raise SystemExit("unknown op %r" % op)


def format_value(value):
    if isinstance(value, bool) or value is None:
        return str(value)
    if isinstance(value, int):
        return "{:,}".format(value)
    if isinstance(value, float):
        return ("%g" % value)
    return str(value)


def computed(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return None


def build():
    # Rounded at the boundary so the file is comparable between runs; see stamp.stable_floats.
    return stamp.stable_floats(_build())


def _build():
    _stamped = stamp.measurement_stamp(ROOT, INPUTS)
    cache = {}
    figures = []
    for entry in FIGURES:
        name, rel, keys, op, note = entry[:5]
        hub_name = entry[5] if len(entry) > 5 else None
        path = os.path.join(ROOT, rel)
        if rel not in cache:
            with open(path, encoding="utf-8") as fh:
                cache[rel] = json.load(fh)
        value = figure_value(cache[rel], keys, op)
        figure = {
            "name": name,
            "value": format_value(value),
            "file": rel,
            "keys": keys,
            "computed": computed(value),
            "note": note,
            "derivable": True,
        }
        if hub_name:
            # The label the hub cites this figure by, when it differs from the name used here.
            # Written down rather than guessed: a wrong mapping is worse than a missing one.
            figure["hub_name"] = hub_name
        figures.append(figure)
    return {
        "_comment": "Every figure this tool publishes, with the file it lives in and the key inside "
                    "it. A citation reads this file at HEAD; a commit is provenance, not the gate. "
                    "Generated by scripts/render_figures.py - do not edit by hand.",
        "tool": "dangle",
        "version": "1.0.0",
        # Derived from the inputs, not from the clock, so two builds over unchanged inputs produce
        # the same bytes. scripts/stamp.py says why.
        "measurement_generated": _stamped["time"],
        "measurement_generated_from": _stamped["source"],
        "figures": figures,
    }


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    fresh = build()
    if "--check" in argv:
        if not os.path.exists(OUT):
            print("FAIL results/figures.json is missing; run python3 scripts/render_figures.py")
            return 1
        with open(OUT, encoding="utf-8") as fh:
            published = json.load(fh)
        problems = []
        old = {f["name"]: f for f in published.get("figures", [])}
        new = {f["name"]: f for f in fresh["figures"]}
        for name in sorted(set(old) | set(new)):
            if name not in old:
                problems.append("%r is in the records and not in results/figures.json" % name)
            elif name not in new:
                problems.append("%r is published and no longer resolves in its record" % name)
            elif str(old[name].get("value")) != str(new[name]["value"]):
                problems.append("%r publishes %s; %s says %s"
                                % (name, old[name].get("value"), new[name]["file"],
                                   new[name]["value"]))
        for problem in problems:
            print("FAIL figures: " + problem)
        if problems:
            return 1
        print("%d figures; every published value is the value in its record" % len(new))
        return 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    atomic_io.write_json(OUT, fresh, sort_keys=True)
    print("wrote %s: %d figures" % (os.path.relpath(OUT, ROOT), len(fresh["figures"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
