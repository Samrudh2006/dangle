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
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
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


def runner_from_artifact(path):
    """The runner's answers from a run's own fingerprint-verify.json.

    The dict above is the 28 December run, frozen because the log needs a token. A run's artifact is
    the same information without the prose, so when one is to hand this reads it instead of trusting a
    copy that ages: the 29 December run answered 302 and 301 where the frozen 28 December answers were
    the same statuses, and a record that cannot be re-taken is a record that stops describing anything.
    """
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    entries = {}
    for row in doc.get("results", []):
        detail = row.get("detail") or {}
        entries[row["id"]] = {"result": row["result"], "status": detail.get("status"),
                              "expected": detail.get("expected_status"),
                              "missing": detail.get("markers_missing")}
    summary = doc.get("summary") or {}
    return {
        "run_id": doc.get("run_id") or (doc.get("runner") or {}).get("run_id"),
        "job": "all 66 fingerprints re-probed (nightly and manual runs; push runs check 8)",
        "step": "Every one of the 66 fingerprints is re-probed against its live provider",
        "at": doc.get("started_at"),
        "summary_line": "%d entries: %d match today's provider response, %d drifted, %d unreachable, "
                        "%d unprobeable" % (summary.get("entries", 0), summary.get("matched", 0),
                                            summary.get("drifted", 0), summary.get("unreachable", 0),
                                            summary.get("unprobeable", 0)),
        "entries": entries,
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
    ap.add_argument("--from-artifact", default=None,
                    help="a run's fingerprint-verify.json, instead of the frozen 28 December answers")
    args = ap.parse_args()
    runner_run = runner_from_artifact(args.from_artifact) if args.from_artifact else RUNNER_RUN
    # Only entries the runner saw something about; a run that matched everywhere has none to compare,
    # and the record then says zero rather than describing an old disagreement as if it were current.
    ids = sorted(runner_run["entries"])
    rows, error = local(ids)
    entries = []
    for entry_id in ids:
        runner = runner_run["entries"][entry_id]
        here = rows.get(entry_id) or {}
        entries.append({
            "id": entry_id,
            "runner": runner,
            # The status and the markers live in the row's detail, not at its top level; reading
            # here["status"] gave None for every entry and made a comparison of two observations
            # silently a comparison of nothing.
            "local": {"result": here.get("result"),
                      "status": (here.get("detail") or {}).get("status"),
                      "missing": (here.get("detail") or {}).get("markers_missing"),
                      "error": (here.get("detail") or {}).get("error")},
            # What differs is what each vantage SAW, not the word each put on it. After 29 December a
            # blocked provider answering 302 from a runner and 403 from here is classified "match" on
            # both sides - the engine treats a blocked provider as unverifiable either way - so
            # comparing verdicts would report no disagreement while the two probes were still being
            # answered differently. The status and the markers are the observation; the result is the
            # conclusion drawn from it, and the conclusion can agree while the observation differs.
            "differs": ((runner.get("status") != (here.get("detail") or {}).get("status"))
                        or ((runner.get("missing") or [])
                            != ((here.get("detail") or {}).get("markers_missing") or []))),
            "result_differs": (runner.get("result") != here.get("result")),
        })
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "does a fingerprint entry answer the same way from a GitHub runner as from here",
        "note": ("the runner's answers are the nightly's own log lines, kept above; the local answers "
                 "were taken now. An entry that disagrees is vantage-dependent: the provider is "
                 "answering this probe differently because of where it comes from, which is not a "
                 "provider changing its mind and not something a fingerprint can fix."),
        "runner": {k: runner_run[k] for k in ("run_id", "job", "step", "at", "summary_line")},
        "runner_source": ("a run's own artifact" if args.from_artifact
                          else "the frozen 28 December log lines, kept because the log needs a token"),
        "entries": entries,
        "entries_compared": len(entries),
        "entries_in_table": len(json.load(open(os.path.join(ROOT, "dangle", "fingerprints.json"))).get("entries", [])),
        "differ_by_vantage": sum(1 for entry in entries if entry["differs"]),
        "local_matched": sum(1 for entry in entries if entry["local"]["result"] == "match"),
        "local_unprobeable": sum(1 for entry in entries if entry["local"]["result"] == "unprobeable"),
        "differ_in_observation": sum(1 for entry in entries if entry["differs"]),
        "differ_in_result": sum(1 for entry in entries if entry["result_differs"]),
        "runner_redirected": sum(1 for entry in entries
                                 if entry["differs"] and (entry["runner"].get("status") or 0) in range(300, 400)),
        "here_matched_while_runner_differed": sum(
            1 for entry in entries if entry["differs"] and entry["local"]["result"] == "match"),
        "error": error,
    }
    atomic_io.write_json(args.out, doc, indent=1, sort_keys=True)
    for entry in entries:
        print("%-12s runner %-12s here %-12s %s" % (entry["id"], entry["runner"]["result"],
                                                    entry["local"]["result"],
                                                    "DIFFERS" if entry["differs"] else "same"))
    print("%d of %d entries differ by vantage -> %s"
          % (doc["differ_by_vantage"], doc["entries_compared"], os.path.relpath(args.out, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
