#!/usr/bin/env python3
"""A measured zero needs a positive control, and the buckets need to add up.

bench/data/flattened-scan.json reports how often each resolver flattened a CNAME. Two ways that
record can lie: a bucket that quietly loses hosts (a rate better than the evidence), or a zero from
a detector that never fires. This guard fails on both.

    python3 scripts/check_flattened_scan.py
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECORD = os.path.join(ROOT, "bench", "data", "flattened-scan.json")
BUCKETS = ("served", "flattened", "nxdomain", "nothing", "no_cname_plain_addresses", "unmeasured")


def main() -> int:
    if not os.path.exists(RECORD):
        print("FAIL %s is missing" % os.path.relpath(RECORD, ROOT))
        return 1
    doc = json.load(open(RECORD))
    problems = []
    for key in ("measured_at", "engine_commit", "hosts", "per_resolver", "control", "rule"):
        if key not in doc:
            problems.append("the record has no %r" % key)
    hosts = doc.get("hosts") or 0
    resolvers = doc.get("resolvers") or []
    if not resolvers:
        problems.append("the record names no resolver")
    for name in resolvers:
        b = doc.get("per_resolver", {}).get(name)
        if not b:
            problems.append("%s has no bucket" % name)
            continue
        total = sum(b.get(k, 0) for k in BUCKETS)
        if total != b.get("checked"):
            problems.append("%s: the buckets hold %d hosts and checked says %d" % (name, total, b.get("checked")))
        if b.get("checked") != hosts:
            problems.append("%s: %d hosts checked of %d in the record" % (name, b.get("checked"), hosts))
        if len(b.get("unmeasured_hosts", [])) != b.get("unmeasured"):
            problems.append("%s: %d unmeasured hosts listed, %d counted"
                            % (name, len(b.get("unmeasured_hosts", [])), b.get("unmeasured")))
    flattened = doc.get("flattened_count")
    if flattened is None:
        problems.append("the record does not state flattened_count")
    elif flattened == 0:
        # The zero is only evidence if the detector's signal exists in the wild on the same
        # resolvers. A control that never shows it means the zero is about the detector.
        for name in resolvers:
            c = doc.get("control", {}).get(name) or {}
            if not c.get("hosts"):
                problems.append("%s: a zero with no control hosts" % name)
            elif not c.get("a_owner_is_the_target"):
                problems.append("%s: a zero, and the control never saw an address answer owned by "
                                "the target name, so the detector is unproven" % name)
    for problem in problems:
        print("FAIL " + problem)
    if problems:
        return 1
    counts = ", ".join("%s %d/%d" % (n, doc["per_resolver"][n].get("flattened", 0),
                                     doc["per_resolver"][n].get("checked", 0)) for n in resolvers)
    print("flattened CNAMEs: %s; buckets add up; the zero has a positive control (%s)"
          % (counts or "none recorded",
             ", ".join("%s %d/%d" % (n, (doc.get("control", {}).get(n) or {}).get("a_owner_is_the_target", 0),
                                     (doc.get("control", {}).get(n) or {}).get("hosts", 0)) for n in resolvers)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
