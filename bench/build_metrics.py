#!/usr/bin/env python3
"""One file with every figure the page states, built from the runs that produced them.

Before this, a figure on the page could come from any of four committed files and
a reader had to know which. Now every number the page shows is in
`bench/metrics.json`, under a name, with the file it came from recorded beside it.
The page is checked against this file and nothing else, and `--check` fails when
this file and its sources have drifted apart - so a stale figure cannot survive a
change to the run behind it.

    python3 bench/build_metrics.py           # rewrite bench/metrics.json
    python3 bench/build_metrics.py --check    # fail if it is not what the sources produce
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
import time


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
import stamp  # noqa: E402
OUT = os.path.join(ROOT, "bench", "metrics.json")

SOURCES = [
    ("results", "bench/results.json"),
    ("sweep", "bench/data/sweep-state.json"),
    ("fingerprints", "dangle/fingerprints.json"),
    ("discover", "bench/data/discover.json"),
    ("discover_with_table", "bench/data/discover-with-table.json"),
    ("discover_draw2", "bench/data/discover-draw2.json"),
    ("table_on_undecidable", "bench/data/table-on-undecidable.json"),
    ("positive_shape", "bench/data/positive-shape.json"),
    ("empty_answer", "bench/data/empty-answer-signal.json"),
    ("claim_sources", "bench/data/claim-sources.json"),
    ("console", "bench/data/console-inputs.json"),
    ("control_experiment", "bench/data/control-experiment.json"),
    ("discover_cost", "bench/data/discover-cost.json"),
    ("scan_run", "bench/data/scan-run.json"),
    ("field_cnames", "bench/data/field-cnames.json"),
    ("host_distribution", "bench/data/host-distribution.json"),
    ("finding_verification", "bench/data/finding-verification.json"),
    ("source_availability", "bench/data/source-availability.json"),
    ("fingerprint_drift", "bench/data/fingerprint-drift.json"),
    ("refusal_census", "bench/data/refusal-census.json"),
    ("refusal_drift", "bench/data/refusal-drift.json"),
    ("name_level_signal", "bench/data/name-level-signal.json"),
    ("discovery_timing", "bench/data/discovery-timing.json"),
]


def load(rel: str):
    with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as fh:
        return json.load(fh)


def sha(rel: str) -> str:
    with open(os.path.join(ROOT, rel), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _draw_agreement(first, second):
    """Did a second, independently drawn label per provider reach the same decision?

    The headline rate is one label per provider, so it could be a property of the
    names drawn rather than of the providers. This compares the two runs provider by
    provider: the same zone, a label neither run had seen. A provider whose decision
    moves between draws makes the rate label luck and the page has to say so; a
    provider whose decision holds is a fact about the zone.
    """
    def by_zone(record):
        out = {}
        for row in record.get("rows", []):
            if row.get("corpus") != "positive":
                continue
            zone = row.get("zone") or (row["host"].split(".", 1)[1] if "." in row["host"] else row["host"])
            out[zone] = row.get("discovery")
        return out
    a, b = by_zone(first), by_zone(second)
    shared = sorted(set(a) & set(b))
    differ = [z for z in shared if a[z] != b[z]]
    return {"providers_first": len(a), "providers_second": len(b),
            "shared": len(shared), "same_decision": len(shared) - len(differ),
            "differ": len(differ), "differing_zones": differ,
            "confirmed_first": (first.get("positives") or {}).get("confirmed"),
            "confirmed_second": (second.get("positives") or {}).get("confirmed"),
            # A provider that served two different pages to two names nobody registered
            # in that run is refused on purpose, and it is why a draw can differ from
            # the other without either being wrong.
            "unstable_second": ((second.get("positives") or {}).get("decisions") or {})
            .get("unowned_page_unstable", 0)}


def figures(data: dict) -> dict:
    results = data["results"]
    sens, quiet = results["sensitivity"], results["quietness"]
    live = results["fingerprint_liveness"]
    tools = {t["tool"]: t for t in sens["tools"]}
    noise = {t["tool"]: t for t in quiet["tools"]}
    entries = data["fingerprints"]["entries"]
    wildcard = sum(1 for e in entries if e.get("class") == "wildcard")
    disc = data["discover"]
    wt = results.get("discovery_with_table") or {}
    con = data["console"]
    boots = con.get("boot_ms") or []
    return {
        "detection": {
            "labelled_positives": sens["labelled_positives"],
            "dangle_reported": tools["dangle"]["reported"],
            "subzy_reported": tools["subzy"]["reported"],
            "subjack_reported": tools["subjack"]["reported"],
            "nuclei_reported": tools["nuclei"]["reported"],
        },
        "noise": {
            "hosts": quiet["hosts"],
            "dangle_flagged": noise["dangle"]["flagged"],
            "subzy_flagged": noise["subzy"]["flagged"],
            "subjack_flagged": noise["subjack"]["flagged"],
            "nuclei_flagged": noise["nuclei"]["flagged"],
        },
        "fingerprints": {
            "entries": live["entries"],
            "matched": live["matched"],
            "drifted": live["drifted"],
            "undecided": wildcard,
        },
        "field_cnames": {
            "domains": len(data["field_cnames"].get("domains") or []),
            "hosts": data["field_cnames"]["hosts"],
            "into_a_provider": data["field_cnames"]["hosts_into_a_provider"],
            "per_thousand": data["field_cnames"]["per_thousand"],
            "with_a_cname": data["field_cnames"]["hosts_with_a_cname"],
            "scan_scanned": (data["field_cnames"].get("scan") or {}).get("hosts"),
            "scan_candidates": (data["field_cnames"].get("scan") or {}).get("candidates"),
            "scan_unscanned": (data["field_cnames"].get("scan") or {}).get("unscanned"),
            "scan_claimed": ((data["field_cnames"].get("scan") or {}).get("verdicts") or {}).get("claimed"),
            "scan_dead": ((data["field_cnames"].get("scan") or {}).get("verdicts") or {}).get("dead_cname"),
            "scan_unverifiable": ((data["field_cnames"].get("scan") or {}).get("verdicts") or {}).get("unverifiable"),
            "scan_dangling": ((data["field_cnames"].get("scan") or {}).get("verdicts") or {}).get("dangling"),
            "scan_not_a_candidate": ((data["field_cnames"].get("scan") or {}).get("verdicts") or {})
            .get("not_a_candidate"),
            "scan_findings": len((data["field_cnames"].get("scan") or {}).get("findings") or []),
        },
        "finding_verification": {
            "findings": len(data["finding_verification"].get("findings") or []),
            "confirmed": len([f for f in data["finding_verification"].get("findings") or []
                              if f.get("verdict") == "dangling_confirmed"]),
            "resolvers": len(data["finding_verification"].get("resolvers") or []),
        },
        "draw_agreement": _draw_agreement(disc, data["discover_draw2"]),
        "claim_sources": {
            "entries": data["claim_sources"].get("entries"),
            "list_rows": data["claim_sources"].get("list_rows"),
            "agree": (data["claim_sources"].get("counts") or {}).get("agree"),
            "table_claims_claimable_list_says_no": (data["claim_sources"].get("counts") or {})
            .get("table_claims_claimable_list_says_no"),
            "table_refuses_list_says_yes": (data["claim_sources"].get("counts") or {})
            .get("table_refuses_list_says_yes"),
            "not_on_the_list": (data["claim_sources"].get("counts") or {}).get("not_on_the_list"),
            "cites_the_list": data["claim_sources"].get("cites_the_list"),
        },
        "empty_answer": {
            "live_names": (data["empty_answer"].get("kinds") or {}).get("live", {}).get("names"),
            "live_with_an_address": ((data["empty_answer"].get("kinds") or {}).get("live", {}).get("names", 0)
                                     - (data["empty_answer"].get("kinds") or {}).get("live", {}).get("empty", 0)),
            "deleted_names": (data["empty_answer"].get("kinds") or {}).get("deleted", {}).get("names"),
            "deleted_empty": (data["empty_answer"].get("kinds") or {}).get("deleted", {}).get("empty"),
            "random_names": (data["empty_answer"].get("kinds") or {}).get("random", {}).get("names"),
            "random_empty": (data["empty_answer"].get("kinds") or {}).get("random", {}).get("empty"),
            "rule_sound": data["empty_answer"].get("rule_sound"),
        },
        "positive_shape": {
            "hosts": data["positive_shape"].get("hosts"),
            "with_a_cname": (data["positive_shape"].get("with_a_cname") or {}).get("hosts"),
            "with_a_cname_confirmed": (data["positive_shape"].get("with_a_cname") or {}).get("confirmed"),
            "no_cname": (data["positive_shape"].get("no_cname") or {}).get("hosts"),
            "no_cname_confirmed": (data["positive_shape"].get("no_cname") or {}).get("confirmed"),
        },
        "table_on_undecidable": {
            "hosts": data["table_on_undecidable"].get("hosts"),
            "findings": (data["table_on_undecidable"].get("verdicts") or {}).get("dangling"),
            "candidates": (data["table_on_undecidable"].get("verdicts") or {}).get("candidate"),
            "unverifiable": (data["table_on_undecidable"].get("verdicts") or {}).get("unverifiable"),
            "not_a_candidate": (data["table_on_undecidable"].get("verdicts") or {}).get("not_a_candidate"),
            "no_cname": (data["table_on_undecidable"].get("provider_match") or {}).get("no_cname"),
            "host_zone_in_table": (data["table_on_undecidable"].get("provider_match") or {}).get("host_zone_in_table"),
        },
        "measured_channel": {
            "positives": disc["positives"]["hosts"],
            "positives_confirmed_without_a_table": disc["positives"]["confirmed"],
            # The headline is out of 66, but a third of those hosts get no page to
            # compare, so the rate among the hosts the channel could decide is the
            # number a reader actually wants. Both are in the record so both can be
            # stated, and neither can drift from the run.
            "positives_decidable": (disc["positives"]["hosts"]
                                    - (disc["positives"].get("decisions") or {})
                                    .get("no_unowned_page_measured", 0)),
            "positives_rate_among_decidable": round(
                100.0 * disc["positives"]["confirmed"]
                / max(1, disc["positives"]["hosts"]
                      - (disc["positives"].get("decisions") or {})
                      .get("no_unowned_page_measured", 0)), 1),
            "field_hosts": disc["field"]["hosts"],
            "field_hosts_confirmed": disc["field"]["confirmed"],
            # The same split for the field corpus: how many of those real hosts got a
            # page to compare at all, so "0 of 388" is not read as 388 decisions.
            "field_with_provider_cname": sum(
                1 for row in (disc.get("rows") or [])
                if row.get("corpus") == "field"
                and row.get("reason") != "no_cname_into_a_takeover_prone_provider"),
            "field_decidable": (disc["field"]["hosts"]
                                - (disc["field"].get("decisions") or {})
                                .get("no_unowned_page_measured", 0)),
            "field_rate_among_decidable": round(
                100.0 * disc["field"]["confirmed"]
                / max(1, disc["field"]["hosts"]
                      - (disc["field"].get("decisions") or {})
                      .get("no_unowned_page_measured", 0)), 1),
            "ct_control_refused": bool(disc.get("ct_control", {}).get("refused")),
        },
        "measured_channel_with_the_table": {
            "positives": wt.get("positives"),
            "confirmed_by_the_table": wt.get("confirmed_by_the_table"),
            "confirmed_by_measurement": wt.get("confirmed_by_measurement"),
            "confirmed_total": wt.get("confirmed_total"),
            "could_not_be_measured": wt.get("could_not_be_measured"),
        },
        "fingerprint_drift": {
            "entries": data["fingerprint_drift"].get("entries"),
            "aliasing": data["fingerprint_drift"].get("probed"),
            "drifted": data["fingerprint_drift"].get("drifted"),
            "no_alias": data["fingerprint_drift"].get("no_alias"),
            "unmatched": len([r for r in data["fingerprint_drift"].get("rows", [])
                              if r.get("status") == "drifted" and not r.get("matched")]),
        },
        "discovery_timing": {
            "control_lookup_seconds": data["discovery_timing"]["control_lookup"]["seconds"],
            "control_lookup_baseline_seconds": data["discovery_timing"]["baseline"]["control_lookup_seconds"],
            "five_hosts_seconds": data["discovery_timing"]["five_hosts"]["seconds"],
            "five_hosts_baseline_seconds": data["discovery_timing"]["baseline"]["five_hosts_seconds"],
            "timeout_seconds": data["discovery_timing"]["timeout_seconds"],
        },
        "refusal_class": {
            "providers": len([r for r in data["refusal_census"].get("rows", [])
                              if r.get("kind") == "no_answer"]),
            "silent_at_dns": (data["name_level_signal"].get("counts") or {}).get("silent_zone"),
            "answers_any_name_at_dns": (data["name_level_signal"].get("counts") or {}).get("answers_any_name"),
            "rechecked": data["refusal_drift"].get("zones"),
            "still_refusing": data["refusal_drift"].get("still_refuses"),
            "changed_since_census": data["refusal_drift"].get("changed"),
        },
        "control_experiment": {
            "wrong_refusals": len(data["control_experiment"].get("refused_wrongly") or []),
            "confirmed_with_the_veto": (data["control_experiment"].get("result") or {}).get("confirmed"),
            "veto_withdrawn": "withdrawn" in (data["control_experiment"].get("conclusion") or ""),
        },
        "measured_channel_cost": {
            "hosts": data["discover_cost"].get("hosts"),
            "table_requests": data["discover_cost"].get("table_requests"),
            "measured_requests": data["discover_cost"].get("measured_requests"),
            "extra_requests": data["discover_cost"].get("extra_requests"),
            "verdicts_changed": data["discover_cost"].get("verdicts_changed"),
        },
        "end_to_end": {
            "domain": data["scan_run"].get("domain"),
            "hosts_enumerated": data["scan_run"].get("hosts_enumerated"),
            "hosts_checked": data["scan_run"].get("hosts_checked"),
            "scan_seconds": data["scan_run"].get("scan_seconds"),
            "requests": data["scan_run"].get("requests"),
            "findings": (data["scan_run"].get("summary") or {}).get("findings"),
        },
        "sources_answering": {
            "registrable_zones_ok": data["source_availability"].get("registrable_ok"),
            "private_suffix_zones_ok": data["source_availability"].get("private_suffix_ok"),
            "zones_probed": len(data["source_availability"].get("rows") or []) // 2,
        },
        "console": {
            "inputs": len(con.get("inputs") or []),
            "distinct_verdicts": con.get("distinct_verdicts"),
            "page_errors": con.get("page_errors"),
            # The samples in a run are not interchangeable: the first boot fetches the runtime cold
            # and the rest hit the browser cache. Measured 2026-12-29, one run gave
            # [1452, 1453, 1474, 2643] - an 82% spread - so a median over all four moved by tens of
            # milliseconds between runs for reasons that have nothing to do with the page.
            "boot_ms_cold": con.get("boot_ms_cold"),
            "boot_ms_warm": con.get("boot_ms_warm"),
            "boot_ms_median": int(statistics.median(boots)) if boots else None,
            "boot_ms_spread_pct": con.get("boot_ms_spread_pct"),
            "boot_ms_after": (con.get("performance") or {}).get("after_ms"),
            "boot_ms_before": (con.get("performance") or {}).get("before_ms"),
        },
    }


def build() -> dict:
    data = {name: load(rel) for name, rel in SOURCES}
    _stamped = stamp.measurement_stamp(ROOT, [rel for _, rel in SOURCES])
    return stamp.stable_floats({
        "schema": 1,
        # Derived from the inputs, not from the clock: a stamp that moves on every build makes this
        # file different every build. scripts/stamp.py says why.
        "built_at": _stamped["time"],
        "built_at_from": _stamped["source"],
        "note": "every figure the page states, with the committed file it came from in "
                "`sources`; the documents themselves are embedded under `data` so one file "
                "answers a question about any number on the page",
        "sources": {name: {"path": rel, "sha256": sha(rel)} for name, rel in SOURCES},
        "figures": figures(data),
        "data": data,
    })


def count_figures(node) -> int:
    if isinstance(node, dict):
        return sum(count_figures(v) for v in node.values())
    if isinstance(node, list):
        return sum(count_figures(v) for v in node)
    return 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail when the committed file is stale")
    args = ap.parse_args(argv)
    fresh = build()
    if not args.check:
        atomic_io.write_json(OUT, fresh, sort_keys=True)
        print("wrote bench/metrics.json: %d figures from %d sources, stamped %s from %s"
              % (count_figures(fresh["figures"]), len(SOURCES), fresh.get("built_at"),
                 fresh.get("built_at_from")))
        return 0
    if not os.path.exists(OUT):
        print("FAIL bench/metrics.json does not exist; run python3 bench/build_metrics.py")
        return 1
    with open(OUT, "r", encoding="utf-8") as fh:
        committed = json.load(fh)
    problems = []
    if committed.get("sources") != fresh["sources"]:
        for name, meta in fresh["sources"].items():
            old = (committed.get("sources") or {}).get(name) or {}
            if old.get("sha256") != meta["sha256"]:
                problems.append("%s changed since metrics.json was built" % meta["path"])
    if committed.get("figures") != fresh["figures"]:
        for group, values in fresh["figures"].items():
            old = (committed.get("figures") or {}).get(group) or {}
            for key, value in values.items():
                if old.get(key) != value:
                    problems.append("%s.%s is %r in the sources and %r in metrics.json"
                                    % (group, key, value, old.get(key)))
    if problems:
        for problem in problems:
            print("FAIL " + problem)
        return 1
    print("%d figures, %d sources, all matching" % (count_figures(fresh["figures"]), len(SOURCES)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
