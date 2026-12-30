#!/usr/bin/env python3
"""Do the rows a negative answer decided still read the same way, now that a negative is asked twice?

D-29 made the engine ask again before a negative decides a verdict. That changes the answer for any
row whose single attempt was the unlucky one, so the rows that were decided by a negative are the
rows to re-ask: not_a_candidate, dead_cname and unverifiable. This re-runs them with the current
engine, DNS only, and publishes the delta rather than the new total.

    python3 bench/negative_retake.py --workers 12
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
OUT = os.path.join(ROOT, "bench", "data", "negative-retake.json")
RETAKEN = ("not_a_candidate", "dead_cname", "unverifiable")


def check(host, do_http=True):
    cmd = [sys.executable, "-m", "dangle", "check", host, "--format", "json"]
    if not do_http:
        cmd.insert(-2, "--no-http")
    out = subprocess.run(cmd,
                         cwd=ROOT, capture_output=True, text=True, timeout=180)
    if out.returncode not in (0, 1):
        return host, None, (out.stderr or "").strip()[-200:]
    try:
        return host, json.loads(out.stdout)["results"][0], None
    except (ValueError, KeyError):
        return host, None, "no JSON document"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--all-rows", action="store_true",
                    help="every scan row, not only the ones a negative answer decided: the full "
                         "re-take the page's lead numbers have not had since the resolver changes")
    ap.add_argument("--no-http", dest="do_http", action="store_false",
                    help="DNS only. Not comparable with the committed verdicts for rows whose "
                         "answer came from the page: a row that was not_a_candidate on HTTP "
                         "evidence reads candidate when the fetch is skipped, which is the flag "
                         "talking, not the resolver.")
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--part", default="", help="write this slice to a file instead of the record")
    ap.add_argument("--parts", nargs="*", default=[],
                    help="assemble slices written by --part into the record, so a run longer than one "
                         "call can still publish one measurement")
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    scan = json.load(open(os.path.join(ROOT, "bench", "data", "field-cnames.json")))["scan"]["rows"]
    rows = [r for r in scan if args.all_rows or r.get("verdict") in RETAKEN]
    if args.offset or args.limit:
        rows = rows[args.offset:(args.offset + args.limit) if args.limit else None]
    before = {}
    for row in rows:
        before[row["verdict"]] = before.get(row["verdict"], 0) + 1
    started = time.time()
    results, errors = {}, []
    if args.parts:
        for path in args.parts:
            with open(path, encoding="utf-8") as fh:
                part = json.load(fh)
            results.update(part.get("results") or {})
            errors.extend(part.get("errors") or [])
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for host, row, error in ([] if args.parts else
                                 pool.map(lambda h: check(h, args.do_http), [r["host"] for r in rows])):
            if error:
                errors.append({"host": host, "error": error})
                continue
            results[host] = {"verdict": row.get("verdict"), "reason": row.get("reason")}
    changed = []
    after = dict(before)
    for row in rows:
        now = results.get(row["host"])
        if not now or now["verdict"] == row["verdict"]:
            continue
        after[row["verdict"]] -= 1
        after[now["verdict"]] = after.get(now["verdict"], 0) + 1
        changed.append({"host": row["host"], "before": row["verdict"], "after": now["verdict"],
                        "reason": now["reason"]})
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": ("do the scan's rows still read the same way under the current engine"
                     if args.all_rows else
                     "do the rows a negative answer decided still read the same way, now that a "
                     "negative is asked twice (D-29)"),
        "note": ("The counts are over the re-asked subset only, not the whole scan, and every row was "
                 "re-asked with the fetch on so the comparison is like for like. A row that moved is a "
                 "row the earlier run had decided on evidence that has since changed - a resolver "
                 "answer, or the provider's own page."),
        "rows": len(rows),
        "checked": len(results),
        "errors": errors,
        "before": before,
        "after": after,
        "changed": changed,
        "elapsed_s": round(time.time() - started, 1),
    }
    if args.part:
        atomic_io.write_json(args.part, {"rows": [r["host"] for r in rows], "results": results, "errors": errors}, indent=1)
        print("%d rows -> %s" % (len(results), args.part))
        return 0
    atomic_io.write_json(args.out, doc, indent=1, sort_keys=True)
    print("%d rows re-asked, %d changed verdict" % (len(rows), len(changed)))
    print("before", doc["before"])
    print("after ", doc["after"])
    for row in changed:
        print("  %s: %s -> %s (%s)" % (row["host"], row["before"], row["after"], row["reason"]))
    print("%.1fs -> %s" % (doc["elapsed_s"], os.path.relpath(args.out, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
