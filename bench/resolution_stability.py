#!/usr/bin/env python3
"""Does the same name give the same answer five times in a row?

Three of the undecidable rows were followed one step past the host (D-25) and behaved strangely: the
same name resolved on one lookup and returned no address on the next, milliseconds apart. If that
happens to a row the scan called undecidable, then its verdict is a property of the lookup rather
than of the host - and a verdict that is the run's luck is the kind of thing this repository exists
to find.

This asks every undecidable row for its answer five times, and asks the same question of a seeded
sample of rows the scan did decide, so a rate on one side can be read against the other.

    python3 bench/resolution_stability.py --workers 12
"""
from __future__ import annotations

import argparse
import json
import os
import random
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
OUT = os.path.join(ROOT, "bench", "data", "resolution-stability.json")
LOOKUPS = 5
SEED = 20261229


def answer(host: str):
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        return "no address: %s" % (exc.strerror or exc)
    return ",".join(sorted({info[4][0] for info in infos})) or "no address"


def doh_status(host: str, attempts: int = 2):
    """The answer the tool's own resolver path gives, which is not the machine's resolver.

    dangle asks DNS over HTTPS, and asks both resolvers before it returns a negative (D-27). The
    machine's own resolver is a different path with a different cache, and a measurement of one is
    not a measurement of the other.
    """
    from dangle import dns
    statuses = []
    for _ in range(attempts):
        dns._CACHE.clear()
        result = dns.query(host, 1)
        statuses.append(result.get("status") if result.get("answered") else "UNANSWERED")
        time.sleep(0.2)
    return statuses


def look(host: str):
    answers = [answer(host) for _ in range(LOOKUPS)]
    states = []
    for item in answers:
        if item not in states:
            states.append(item)
    return {"host": host, "answers": answers, "states": len(states),
            "stable": len(states) == 1,
            "any_no_address": any(a.startswith("no address") for a in answers),
            "all_no_address": all(a.startswith("no address") for a in answers)}


def summarise(rows):
    return {
        "hosts": len(rows),
        "stable": sum(1 for r in rows if r["stable"]),
        "flapped": sum(1 for r in rows if not r["stable"]),
        "no_address_at_least_once": sum(1 for r in rows if r["any_no_address"]),
        "no_address_every_time": sum(1 for r in rows if r["all_no_address"]),
        "flapped_between_an_address_and_nothing": sum(
            1 for r in rows if r["any_no_address"] and not r["all_no_address"]),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    scan = json.load(open(os.path.join(ROOT, "bench", "data", "field-cnames.json")))["scan"]["rows"]
    undecided = [r["host"] for r in scan if r.get("verdict") == "unverifiable"]
    decided = sorted(r["host"] for r in scan if r.get("verdict") in ("claimed", "not_a_candidate"))
    control = random.Random(SEED).sample(decided, min(len(undecided), len(decided)))
    started = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        undecided_rows = list(pool.map(look, undecided))
        control_rows = list(pool.map(look, control))
    # The three rows whose CNAME target answers but whose host never completed a handshake are asked
    # again, harder: five lookups cannot tell a name with no address from a name that was unlucky.
    above = []
    unreached_path = os.path.join(ROOT, "bench", "data", "unreached-targets.json")
    if os.path.exists(unreached_path):
        unreached = json.load(open(unreached_path))
        above = [h for h, row in (unreached.get("hosts") or {}).items()
                 if row.get("cause") == "the target resolves and answers; the failure is above it"]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        doh_undecided = dict(zip(undecided, pool.map(doh_status, undecided)))
        doh_control = dict(zip(control, pool.map(doh_status, control)))
    reasked = []
    for host in above:
        answers = []
        for _ in range(20):
            answers.append(answer(host))
            time.sleep(0.1)
        with_address = sum(1 for a in answers if not a.startswith("no address"))
        reasked.append({"host": host, "lookups": len(answers), "with_an_address": with_address,
                        "doh": doh_status(host, 5),
                        "no_address": len(answers) - with_address,
                        "resolves_every_time": with_address == len(answers),
                        "never_resolves": with_address == 0})
    # The pass this replaces, kept beside it: every number below moved between passes, and a
    # measurement that hides its own movement is the reason this record exists.
    previous = None
    if os.path.exists(args.out):
        try:
            with open(args.out, encoding="utf-8") as fh:
                old = json.load(fh)
            previous = {"measured_at": old.get("measured_at"),
                        "undecided_that_disagree_between_attempts":
                            (old.get("doh") or {}).get("undecided_that_disagree_between_attempts"),
                        "control_that_disagree_between_attempts":
                            (old.get("doh") or {}).get("control_that_disagree_between_attempts")}
        except (OSError, ValueError):
            previous = None
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "previous": previous,
        "question": "does the same name give the same answer five times in a row",
        "note": ("five lookups per name, back to back. A row that changes answer is not a fact about "
                 "the host; it is a fact about the lookup, and a verdict built on one lookup inherits it. "
                 "The control is a seeded sample of rows the scan decided."),
        "lookups_per_host": LOOKUPS,
        "seed": SEED,
        "elapsed_s": round(time.time() - started, 1),
        "undecided": summarise(undecided_rows),
        "control": summarise(control_rows),
        "flapped_undecided": [r["host"] for r in undecided_rows if not r["stable"]],
        "flapped_control": [r["host"] for r in control_rows if not r["stable"]],
        "reasked_above_the_target": reasked,
        "reasked_never_resolves": sum(1 for r in reasked if r["never_resolves"]),
        "reasked_resolves_every_time": sum(1 for r in reasked if r["resolves_every_time"]),
        "example": next(({"host": r["host"],
                          "nxdomain": sum(1 for x in r["doh"] if x == "NXDOMAIN"),
                          "noerror": sum(1 for x in r["doh"] if x == "NOERROR"),
                          "attempts": len(r["doh"])}
                         for r in reasked if len(set(r["doh"])) > 1), None),
        "doh": {
            "undecided": {h: doh_undecided[h] for h in undecided},
            "control": {h: doh_control[h] for h in control},
            "undecided_that_ever_say_no_address": sum(
                1 for h in undecided if any(s == "NXDOMAIN" for s in doh_undecided[h])),
            "undecided_that_disagree_between_attempts": sum(
                1 for h in undecided if len(set(doh_undecided[h])) > 1),
            "control_that_disagree_between_attempts": sum(
                1 for h in control if len(set(doh_control[h])) > 1),
        },
        "hosts": {r["host"]: r for r in undecided_rows + control_rows},
    }
    atomic_io.write_json(args.out, doc, indent=1, sort_keys=True)
    for side in ("undecided", "control"):
        s = doc[side]
        print("%-10s %d hosts: %d stable, %d flapped, %d flapped between an address and nothing"
              % (side, s["hosts"], s["stable"], s["flapped"], s["flapped_between_an_address_and_nothing"]))
    print("%.1fs -> %s" % (doc["elapsed_s"], os.path.relpath(args.out, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
