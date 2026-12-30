#!/usr/bin/env python3
"""What changed when the candidate block was re-decided, and which rule changed it.

A count that moves is not a story; the hosts that moved and the reason each one moved is. The
re-scan of 2026-12-28 re-decided the whole candidate block under the apex-target rule and changed
eleven verdicts, of which three were the rule and eight were the internet moving under a record
whose DNS or provider reply had changed since it was drawn. Without this file those two look the
same from the outside.

    python3 bench/rescan_delta.py [--before REF]

Writes bench/data/rescan-delta.json.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
DATA = os.path.join(ROOT, "bench", "data")
RECORD = os.path.join(DATA, "field-cnames.json")
DEFAULT_BEFORE = "6be7206"  # the last commit whose record was drawn before the apex-target rule


def load_current() -> dict:
    with open(RECORD, encoding="utf-8") as fh:
        return (json.load(fh) or {}).get("scan") or {}


def load_before(ref: str) -> dict:
    out = subprocess.run(["git", "show", "%s:bench/data/field-cnames.json" % ref], cwd=ROOT,
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit("cannot read the record at %s: %s" % (ref, out.stderr[-200:]))
    return (json.loads(out.stdout) or {}).get("scan") or {}


def apex_suffixes() -> dict:
    with open(os.path.join(ROOT, "dangle", "fingerprints.json"), encoding="utf-8") as fh:
        entries = json.load(fh)["entries"]
    return {e["id"]: {s.lower().rstrip(".") for s in (e.get("suffixes") or [])} for e in entries}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", default=DEFAULT_BEFORE)
    args = ap.parse_args(argv)
    before, after = load_before(args.before), load_current()
    old = {r["host"]: r.get("verdict") for r in before.get("rows") or []}
    new = {r["host"]: r for r in after.get("rows") or []}
    suffixes = apex_suffixes()
    changed = []
    for host in sorted(set(old) & set(new)):
        if old[host] == new[host].get("verdict"):
            continue
        target = (new[host].get("target") or "").lower().rstrip(".")
        by_rule = any(target in set_ for set_ in suffixes.values()) if target else False
        changed.append({"host": host, "before": old[host], "after": new[host].get("verdict"),
                        "target": target or None,
                        "changed_by": "the apex-target rule" if by_rule else
                                      "the internet moved under the record"})
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "before_ref": args.before,
        "counts": {"before": before.get("verdicts"), "after": after.get("verdicts")},
        "hosts": {"before": before.get("hosts"), "after": after.get("hosts")},
        "changed": changed,
        "by_rule": sum(1 for c in changed if c["changed_by"] == "the apex-target rule"),
        "by_the_world": sum(1 for c in changed if c["changed_by"] != "the apex-target rule"),
        "rule": after.get("rule"),
        "note": ("the apex-target rule says a CNAME target equal to a provider's suffix is the "
                 "provider's own zone root, not a name inside it. A host whose target is not an "
                 "apex changed for another reason: its DNS or the provider's reply moved between "
                 "the two draws, and that is the record being kept honestly rather than a rule."),
    }
    path = os.path.join(DATA, "rescan-delta.json")
    atomic_io.write_json(path, doc, indent=1)
    print("wrote %s: %d changed, %d by the rule, %d by the world"
          % (os.path.relpath(path, ROOT), len(changed), doc["by_rule"], doc["by_the_world"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
