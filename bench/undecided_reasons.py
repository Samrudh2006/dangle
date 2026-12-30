#!/usr/bin/env python3
"""What the undecided rows actually are.

The page states 84 unverifiable rows and nothing about why. The scan rows keep the verdict and the
target but not the reason, so this re-checks them and groups the reasons: a reader who sees 84 should
be able to see whether that is one cause or eight.

    python3 bench/undecided_reasons.py --workers 12
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
OUT = os.path.join(ROOT, "bench", "data", "undecided-reasons.json")


def check(host):
    out = subprocess.run([sys.executable, "-m", "dangle", "check", host, "--format", "json"],
                         cwd=ROOT, capture_output=True, text=True, timeout=180)
    if out.returncode not in (0, 1):
        return host, None, (out.stderr or "").strip()[-200:]
    try:
        return host, json.loads(out.stdout)["results"][0], None
    except (ValueError, KeyError):
        return host, None, "no JSON document"


def bucket(reason):
    """A short label for a reason, so 84 sentences become a handful of causes."""
    text = (reason or "").strip()
    for needle, label in (
            ("CERTIFICATE_VERIFY_FAILED", "TLS verification failed at the provider"),
            ("timed out", "the provider did not answer in time"),
            ("Name or service not known", "the provider's name does not resolve"),
            ("No address associated", "the provider's name has no address"),
            ("answers a name nobody registered", "the provider's zone answers any name"),
            ("answers every name", "the provider's zone answers any name"),
            ("loops back", "a CNAME loop"),
            ("did not end", "a chain that never ends"),
            ("could not be reached", "the provider could not be reached"),
            ("did not answer", "the provider did not answer"),
            ("unstable", "the provider's page changed between probes"),
            ("refus", "the provider refused the probe")):
        if needle in text:
            return label
    return text[:70] or "(no reason recorded)"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=12)
    args = ap.parse_args()
    rows = json.load(open(os.path.join(ROOT, "bench", "data", "field-cnames.json")))["scan"]["rows"]
    providers = {r["host"]: r.get("provider") for r in rows}
    hosts = [r["host"] for r in rows if r.get("verdict") == "unverifiable"]
    checked, errors, groups, by_provider = {}, [], {}, {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for host, row, error in pool.map(check, hosts):
            if error:
                errors.append({"host": host, "error": error})
                continue
            checked[host] = {"verdict": row.get("verdict"), "reason": row.get("reason")}
            label = bucket(row.get("reason"))
            groups.setdefault(label, []).append(host)
            by_provider.setdefault(label, {}).setdefault(providers.get(host) or "unknown", 0)
            by_provider[label][providers.get(host) or "unknown"] += 1
    # The record it replaces, kept beside it: a re-take that only publishes the new number hides the
    # move, and this record is re-taken whenever the tool changes in a way that could move a cause.
    previous = None
    if os.path.exists(OUT):
        try:
            with open(OUT, encoding="utf-8") as fh:
                old = json.load(fh)
            previous = {"measured_at": old.get("measured_at"), "rows": old.get("rows"),
                        "still_undecided": old.get("still_undecided"),
                        "groups": {label: block.get("count") for label, block in
                                   (old.get("groups") or {}).items()}}
        except (OSError, ValueError):
            previous = None
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "what the rows the scan block could not decide actually are",
        "rows": len(hosts),
        "checked": len(checked),
        "errors": errors,
        "still_undecided": sum(1 for row in checked.values() if row["verdict"] == "unverifiable"),
        "now_decided": {v: sum(1 for row in checked.values() if row["verdict"] == v)
                        for v in sorted({row["verdict"] for row in checked.values()})},
        "groups": {label: {"count": len(hosts_), "examples": sorted(hosts_)[:3],
                           "providers": dict(sorted((by_provider.get(label) or {}).items(),
                                                    key=lambda kv: -kv[1]))}
                   for label, hosts_ in sorted(groups.items(), key=lambda kv: -len(kv[1]))},
        "previous": previous,
        "note": "the scan rows keep the verdict and not the reason, so the reasons here are what the "
                "tool says now rather than what it said on 2026-12-28",
    }
    atomic_io.write_json(OUT, doc, indent=1)
    open(OUT, "a").write("\n")
    print("%d rows, %d checked, %d still undecided" % (len(hosts), len(checked), doc["still_undecided"]))
    for label, group in doc["groups"].items():
        top = list(group["providers"].items())[:3]
        print("  %3d  %s%s" % (group["count"], label,
                               ("  [" + ", ".join("%s %d" % kv for kv in top) + "]") if top else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
