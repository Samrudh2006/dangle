#!/usr/bin/env python3
"""Measure the measured channel: what discovery decides with the table switched off.

Two corpora, both already in this repository:

  * the 66 labelled positives, one unregistered name per provider, checked with
    an empty fingerprint database so nothing can be confirmed from a table;
  * the 388 real hosts of the field corpus, checked the same way, where every
    finding is a false positive because none of them is a dangling record.

The run is resumable: results are appended to the output file as they land, and
a re-run skips hosts already recorded.

    python3 bench/discover_bench.py --out bench/data/discover.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import discover, engine, http  # noqa: E402

EMPTY_TABLE = {"schema": 1, "entries": []}


def load_hosts(path):
    with open(path, "r", encoding="utf-8") as fh:
        return [line.strip() for line in fh if line.strip() and not line.startswith("#")]


def load_done(path):
    done = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                done[row["host"]] = row
    return done


def _unregistered_head(measured, limit=4000):
    pages = measured.get("unregistered") or []
    if not pages or not pages[0].get("name"):
        return None
    try:
        page = http.fetch("https://%s/" % pages[0]["name"], timeout=10.0)
    except Exception:
        return None
    body = (page.get("body") or "").strip()
    return body[:limit] if body else ""


def row_for(host, table=None):
    record = engine.check_host(host, table or EMPTY_TABLE, discover=True, timeout=10.0)
    measured = (record.get("evidence") or {}).get("discovery") or {}
    return {
        "host": host,
        "verdict": record["verdict"],
        "decided_by": record.get("decided_by"),
        "discovery": measured.get("decision"),
        "zone": measured.get("zone"),
        # The verdict's own reason, and the discovery outcome beside it. These used to be
        # one field, so 380 rows of the field corpus read "no ancestor zone of the target
        # answered a name nobody registered" as the reason for a verdict the fingerprint
        # table had reached before discovery ran - the right verdict with the wrong reason
        # attached to it in the record a reader inspects.
        "reason": record.get("reason"),
        "discovery_reason": measured.get("reason"),
        "unregistered_status": [p.get("status") for p in measured.get("unregistered", [])],
        "control": {k: v for k, v in (measured.get("control") or {}).items() if k != "checked"},
        # Kept because a rule change has to be tested against these: an apex that serves
        # the same page as an unregistered name is the shape that produced the
        # false positive in bench/data/differential-false-positive.json.
        "anchor_matched": list((measured.get("control") or {}).get("anchor_matched") or []),
        # How big the provider's unregistered-name page is. A 19-byte "404 page not found"
        # is a server default, not a provider page, and that difference is the candidate
        # rule for the false positive in bench/data/differential-false-positive.json.
        "unregistered_bytes": [p.get("bytes") for p in (measured.get("unregistered") or [])],
        # The first 120 characters of the provider's unregistered-name page, so a rule
        # keyed on what the page says can be tested against the corpus instead of guessed.
        "unregistered_head": _unregistered_head(measured),
        "allocated_matched": (measured.get("control") or {}).get("ct_matched"),
        "host_status": (measured.get("host_response") or {}).get("status"),
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "discover.json"))
    ap.add_argument("--positive-set", default=os.path.join(ROOT, "bench", "data", "positive-set.txt"))
    ap.add_argument("--field-corpus", default=os.path.join(ROOT, "bench", "data", "hosts.txt"))
    ap.add_argument("--corpus", choices=["positives", "field", "both"], default="both")
    ap.add_argument("--with-table", action="store_true",
                    help="use the shipped fingerprint table instead of an empty one, which measures "
                         "what a user gets from `dangle check --discover` rather than what the "
                         "measured channel does alone")
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--fresh", action="store_true",
                    help="ignore rows already in the jsonl and re-check every host")
    args = ap.parse_args(argv)

    out_jsonl = args.out.replace(".json", ".jsonl")
    table = engine.load_fingerprints() if args.with_table else None
    done = {} if args.fresh else load_done(out_jsonl)
    targets = []
    if args.corpus in ("positives", "both"):
        targets += [("positive", h) for h in load_hosts(args.positive_set)]
    if args.corpus in ("field", "both"):
        targets += [("field", h) for h in load_hosts(args.field_corpus)]
    todo = [(k, h) for k, h in targets if h not in done]
    if args.limit:
        todo = todo[:args.limit]
    print("%d hosts, %d already recorded, %d to check" % (len(targets), len(done), len(todo)), flush=True)

    if args.fresh:
        open(out_jsonl, "w", encoding="utf-8").close()
    with open(out_jsonl, "a", encoding="utf-8") as fh, ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        def work(item):
            kind, host = item
            try:
                row = row_for(host, table=table)
            except Exception as exc:
                row = {"host": host, "verdict": "error", "discovery": "error",
                       "reason": "%s: %s" % (type(exc).__name__, exc)}
            row["corpus"] = kind
            fh.write(json.dumps(row) + "\n")
            fh.flush()
            print("  %-44s %-22s %s" % (host, row.get("discovery"), row.get("verdict")), flush=True)
            return row
        list(pool.map(work, todo))

    rows = list(load_done(out_jsonl).values())
    # The summary used to stamp the moment it was written, which is not when the rows
    # were measured: a resumed run rewrote the date over data collected an hour
    # earlier. It reports the newest row's own timestamp now, and says how many
    # rows were freshly checked.
    stamps = sorted(r.get("checked_at") for r in rows if r.get("checked_at"))
    summary = {
        "measured_at": stamps[-1] if stamps else time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "oldest_row_at": stamps[0] if stamps else None,
        "rows_fresh_this_run": len(todo),
        "method": ("every host checked with the shipped fingerprint table and --discover, so the "
                   "number is what a user gets from the command" if args.with_table else
                   "every host checked with an empty fingerprint database and --discover, so nothing "
                   "is confirmed from a table: the decision comes from the provider's own "
                   "unregistered-name page and its controls"),
        "table": "shipped fingerprints" if args.with_table else "empty",
        "positives": summarise([r for r in rows if r.get("corpus") == "positive"]),
        "field": summarise([r for r in rows if r.get("corpus") == "field"]),
        # Per source, because the sources have different populations: certspotter
        # refuses private suffixes by plan and crt.sh rate-limits under load, and a
        # single flag for both hid that (commit fad9477). This bench still read the
        # old single-flag shape, so it crashed at the end of every run after that
        # fix - the record it wrote was the one from before it.
        "ct_control": {"refused": {name: reason for name, reason in discover._CT_REFUSED.items() if reason},
                       "any_refused": any(discover._CT_REFUSED.values())},
        "rows": sorted(rows, key=lambda r: (r.get("corpus", ""), r["host"])),
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1, sort_keys=False)
        fh.write("\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=1))
    return 0


def summarise(rows):
    by = {}
    for row in rows:
        key = row.get("discovery") or "none"
        by[key] = by.get(key, 0) + 1
    return {
        "hosts": len(rows),
        "confirmed": by.get(discover.MATCH, 0),
        "decisions": by,
    }


if __name__ == "__main__":
    sys.exit(main())
