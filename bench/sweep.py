"""Run dangle over the corpus, resumably.

The sweep is the field measurement: enumerate each corpus domain from
certificate transparency, resolve every hostname, and let the engine decide.
It writes one JSON line per host so a run can be stopped and resumed, and it
exits after a time budget so it can be driven from a shell loop.

    python3 bench/sweep.py --budget 100
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dangle import engine, enumerate as enum_mod  # noqa: E402


def load_jsonl(path: str) -> list:
    out = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="bench/data/corpus.json")
    ap.add_argument("--out", default="bench/data/sweep.jsonl")
    ap.add_argument("--state", default="bench/data/sweep-state.json")
    ap.add_argument("--budget", type=float, default=100.0, help="seconds of work before exiting")
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--timeout", type=float, default=8.0)
    ap.add_argument("--host-cap", type=int, default=120, help="check at most this many hosts per domain")
    ap.add_argument("--sources", nargs="*", default=["certspotter"])
    args = ap.parse_args()

    corpus = json.load(open(args.corpus))
    state = json.load(open(args.state)) if os.path.exists(args.state) else {"done": {}}
    fpdb = engine.load_fingerprints()
    started = time.time()
    processed = 0

    with open(args.out, "a", encoding="utf-8") as out:
        for domain in corpus["domains"]:
            if domain in state["done"]:
                continue
            if time.time() - started > args.budget:
                break
            found = enum_mod.enumerate_domain(domain, tuple(args.sources), timeout=45)
            hosts = found["hosts"][:args.host_cap]
            if hosts:
                results = engine.scan(hosts, fpdb, concurrency=args.concurrency, timeout=args.timeout)
            else:
                results = []
            for record in results:
                out.write(json.dumps(record) + "\n")
            out.flush()
            state["done"][domain] = {
                "hosts": len(hosts),
                "findings": sum(1 for r in results if r["verdict"] == engine.FINDING),
                "candidates": sum(1 for r in results if r["verdict"] == engine.CANDIDATE),
                "sources": found["sources"],
                "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            json.dump(state, open(args.state, "w"), indent=1)
            processed += 1
            print("%-32s hosts=%3d findings=%d candidates=%d" % (
                domain, len(hosts), state["done"][domain]["findings"], state["done"][domain]["candidates"]),
                flush=True)
    remaining = len(corpus["domains"]) - len(state["done"])
    print("processed %d domains this run, %d remaining" % (processed, remaining))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
