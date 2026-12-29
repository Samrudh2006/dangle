#!/usr/bin/env python3
"""Does a fingerprint entry answer the same way from a GitHub runner as it does from here?

The nightly's only failing job is the one that re-probes all 66 entries, and it fails on five that this
machine reads as matching. That is not a provider changing its mind: it is the probe's vantage point.
Cloudflare answers a datacenter address with a redirect or a challenge where a residential probe gets
the page the entry expects. A nightly that fails on that every night is a red light nobody can act on,
and a nightly that ignores it is worse.

This measures the difference instead: the runner's answers are taken from the run's own log, this
machine's answers are taken now, and an entry that disagrees is recorded as vantage-dependent rather
than as drift. Nothing here changes a fingerprint or an exit condition.

    python3 bench/vantage_probe.py
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "bench", "data", "vantage.json")

# The nightly's own words, from the log of the 28 Dec scheduled run (job "all 66 fingerprints
# re-probed", step 5). Kept here because the log needs a token to fetch and a record that cannot be
# read back is not a record.
RUNNER_RUN = {
    "run_id": 52293674261,
    "job": "all 66 fingerprints re-probed (nightly and manual)",
    "step": "Every one of the 66 fingerprints is re-probed against its live provider",
    "at": "2026-12-28T12:20:31Z",
    "summary_line": "66 entries: 61 match today's provider response, 5 drifted, 0 unreachable, 0 unprobeable",
    "entries": {
        "zendesk": {"result": "drift", "status": 301, "expected": [403], "missing": ["Just a moment..."]},
        "agilecrm": {"result": "drift", "status": 302, "expected": [403], "missing": ["Just a moment..."]},
        "wordpress": {"result": "drift", "status": 302, "expected": [403],
                      "missing": ["Checking your browser"]},
        "strikingly": {"result": "drift", "status": 301, "expected": [403], "missing": ["Request blocked"]},
        "thinkific": {"result": "drift", "status": 403, "expected": [404], "missing": None},
    },
}


def local(ids):
    out = subprocess.run([sys.executable, "-m", "dangle", "fingerprints", "--verify", "--only"] + ids
                         + ["--json"], cwd=ROOT, capture_output=True, text=True, timeout=600)
    if out.returncode not in (0, 1):
        return {}, (out.stderr or "").strip()[-300:]
    try:
        doc = json.loads(out.stdout)
    except ValueError:
        return {}, "no JSON document"
    return {row["id"]: row for row in doc.get("results", [])}, None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    ids = sorted(RUNNER_RUN["entries"])
    rows, error = local(ids)
    entries = []
    for entry_id in ids:
        runner = RUNNER_RUN["entries"][entry_id]
        here = rows.get(entry_id) or {}
        entries.append({
            "id": entry_id,
            "runner": runner,
            "local": {"result": here.get("result"), "status": here.get("status"),
                      "missing": here.get("missing"), "error": here.get("error")},
            "differs": (runner.get("result") != here.get("result")),
        })
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "does a fingerprint entry answer the same way from a GitHub runner as from here",
        "note": ("the runner's answers are the nightly's own log lines, kept above; the local answers "
                 "were taken now. An entry that disagrees is vantage-dependent: the provider is "
                 "answering this probe differently because of where it comes from, which is not a "
                 "provider changing its mind and not something a fingerprint can fix."),
        "runner": {k: RUNNER_RUN[k] for k in ("run_id", "job", "step", "at", "summary_line")},
        "entries": entries,
        "entries_compared": len(entries),
        "entries_in_table": len(json.load(open(os.path.join(ROOT, "dangle", "fingerprints.json"))).get("entries", [])),
        "differ_by_vantage": sum(1 for entry in entries if entry["differs"]),
        "local_matched": sum(1 for entry in entries if entry["local"]["result"] == "match"),
        "local_unprobeable": sum(1 for entry in entries if entry["local"]["result"] == "unprobeable"),
        "error": error,
    }
    with open(args.out, "w") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
        fh.write("\n")
    for entry in entries:
        print("%-12s runner %-12s here %-12s %s" % (entry["id"], entry["runner"]["result"],
                                                    entry["local"]["result"],
                                                    "DIFFERS" if entry["differs"] else "same"))
    print("%d of %d entries differ by vantage -> %s"
          % (doc["differ_by_vantage"], doc["entries_compared"], os.path.relpath(args.out, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
