#!/usr/bin/env python3
"""For each provider, can its own answer to a name tell two names apart?

The measured channel needs a provider zone that does not answer a name nobody
registered: when it answers every name the same way, a host that answers is not
evidence of anything, which is why herokuapp.com comes back unverifiable.

The question this asks is whether the provider's answer for a *specific* name can
still decide it. Two different random labels are requested from each provider; if
the two responses are identical the provider serves one page for any name and the
name-level answer carries no information; if they differ the provider answers per
name and the answer can be read.

Cost, stated as a promise rather than a count: two GETs per provider, no retries,
no writes. The measured count is in the record next to it.

    python3 bench/refusal_census.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import engine, http  # noqa: E402


def label(entry_id, salt):
    return "dangle-census-%s%s" % (salt, hashlib.sha256((entry_id + salt).encode()).hexdigest()[:10])


def probe(entry):
    suffix = entry.get("probe_suffix") or (entry.get("suffixes") or [None])[0]
    if not suffix:
        return {"id": entry["id"], "status": "no_suffix"}
    suffix = suffix.lstrip(".")
    names = [label(entry["id"], "a"), label(entry["id"], "b")]
    answers = []
    for name in names:
        got = http.fetch("http://%s.%s/" % (name, suffix), timeout=8.0)
        answers.append({"host": "%s.%s" % (name, suffix), "status": got.get("status"),
                        "error": got.get("error"),
                        "hash": hashlib.sha256((got.get("body") or "").encode()).hexdigest()[:16],
                        "bytes": len(got.get("body") or "")})
    a, b = answers
    if a["hash"] == b["hash"] and a["status"] == b["status"]:
        status = "one_page_for_any_name"
    elif a["status"] != b["status"] or a["hash"] != b["hash"]:
        status = "answers_per_name"
    else:
        status = "unknown"
    return {"id": entry["id"], "zone": suffix, "status": status, "answers": answers}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "refusal-census.json"))
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)

    fpdb = engine.load_fingerprints()
    http.reset_request_count()
    started = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(probe, fpdb["entries"]))
    counts = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
        if row["status"] == "one_page_for_any_name":
            first = row["answers"][0]
            # Split the fixed-answer group by what the fixed answer is: a 404 for
            # every name is a page the table can fingerprint, no answer at all is
            # the refusal class where neither the zone rule nor the page can decide.
            if first["status"] is None:
                kind = "no_answer"
            elif first["status"] == 404:
                kind = "fixed_404"
            else:
                kind = "fixed_other"
            row["kind"] = kind
            counts[kind] = counts.get(kind, 0) + 1
    record = {"entries": len(fpdb["entries"]), "counts": counts, "requests": http.request_count(),
              "seconds": round(time.time() - started, 1), "rows": rows,
              "taken_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    atomic_io.write_json(args.out, record, indent=2, sort_keys=True)
    for name, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        print("%-26s %d" % (name, n))
    record["counts"] = counts
    print("%d providers, %d requests, %.1fs" % (record["entries"], record["requests"], record["seconds"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
