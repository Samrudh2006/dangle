#!/usr/bin/env python3
"""Two names that must still be found dangling, or the detector has stopped working.

Every other guard here checks that the tool does not say something false. This one checks that it
still says the true thing: a name nobody has registered at a provider is a finding, and a detector
whose only tests are negatives can stop detecting and stay green. Measured 2026-12-29: both canaries
below are still found, decided by the differential rather than the fingerprint table.

The names come from bench/data/positive-set.json, one per provider, generated 2026-12-24.

Two rules make it diagnostic rather than a number (D-20): the result names the mechanism that did the
work, because a count of 2 hides the case where the differential broke and the fingerprint carried
both; and the failure line refuses to guess which of the two failures happened, because a guard that
guesses the cause will be wrong eventually and a guard that stays quiet is worse than none.

    python3 scripts/check_detector_canary.py
    This compares the committed record with a fresh measurement and fails when they differ; it
    never rewrites the record. To re-record deliberately, run it with --write and commit the
    result - a check that writes is a renderer, and this repository has been bitten by that.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _record import settle  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CANARIES = ["dangle-hz57rbu7ka9a.github.io", "dangle-nfott6n9oi1u.herokuapp.com"]


def check(host):
    out = subprocess.run([sys.executable, "-m", "dangle", "check", host, "--format", "json"],
                         cwd=ROOT, capture_output=True, text=True, timeout=180)
    if out.returncode not in (0, 1):
        return None, "the run exited %d: %s" % (out.returncode, (out.stderr or "").strip()[-300:])
    try:
        doc = json.loads(out.stdout)
    except ValueError:
        return None, "the run printed no JSON document"
    return doc["results"][0], None


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--record", default=os.path.join(ROOT, "bench", "data", "detector-canary.json"),
                    help="the committed record to compare against (a case points this at its own)")
    ap.add_argument("--write", action="store_true",
                    help="rewrite the committed record with this measurement, deliberately; the default "
                         "is to compare the record against it and fail when they differ")
    args = ap.parse_args(argv)
    problems, measured = [], []
    for host in CANARIES:
        try:
            row, error = check(host)
        except subprocess.TimeoutExpired:
            problems.append("%s: the check did not finish in 180 seconds" % host)
            continue
        if error:
            problems.append("%s: %s" % (host, error))
            continue
        measured.append({"host": host, "verdict": row.get("verdict"),
                         "decided_by": row.get("decided_by"),
                         "provider": (row.get("provider") or {}).get("service")})
        if row.get("verdict") != "dangling":
            problems.append("%s is %r and not 'dangling'. Either the provider stopped serving its "
                            "unregistered-name page, or the detector regressed - the record cannot "
                            "tell you which, and bench/positive-detection.json is where to look"
                            % (host, row.get("verdict")))
    doc = {"measured_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime()),
           "note": "names nobody has registered at their provider; a detector that stops finding them "
                   "is broken even if every negative test still passes",
           "canaries": measured}
    problem = settle(doc, args.record, args.write,
                     "scripts/check_detector_canary.py")
    if problem:
        problems.append(problem)
    for problem in problems:
        print("FAIL " + problem)
    if problems:
        return 1
    print("%d canaries still found dangling (%s)"
          % (len(measured), ", ".join("%s by %s" % (row["provider"], row["decided_by"])
                                      for row in measured)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
