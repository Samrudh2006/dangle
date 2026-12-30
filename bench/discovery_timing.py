#!/usr/bin/env python3
"""How long the measured channel takes, and where the time went.

The control lookup (certificate transparency, then passive DNS) dominated a host
check: three zones cost 69.4 s at a caller timeout of 8 s, because the retry helper
treated `timeout` as per attempt, so three tries cost 3 x timeout plus backoff, and
because the control lookup ignored the caller's timeout entirely with a 20 s floor.

This measures the two pieces the fix targets, on fixed inputs, so the next change to
either can be compared with the same numbers.

One attempt at a further fix was reverted: asking crt.sh and passive DNS concurrently
cost 56.2 s for the same five hosts. The reason is visible in the code that did it -
the passive-DNS future was submitted unconditionally and the executor waits for every
future it was given, so each zone paid max(crt.sh, passive DNS) instead of crt.sh
alone when crt.sh answered, and made an extra request to a source that was not
needed. A concurrency change has to keep the "only ask the second source if the first
had nothing" condition, which the sequential code already had.

    python3 bench/discovery_timing.py
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import discover, engine  # noqa: E402

ZONES = ["github.io", "netlify.app", "vercel.app"]
TIMEOUT = 8.0


def main(argv=None):
    out_path = os.path.join(ROOT, "bench", "data", "discovery-timing.json")
    if len(argv or sys.argv[1:]) == 2 and sys.argv[1] == "--out":
        out_path = sys.argv[2]

    discover._CT_REFUSED.update({"certspotter": None, "crt.sh": None})
    discover._CRT["used"] = 0
    discover._PASSIVE_DNS["used"] = 0
    zones = []
    started = time.time()
    for zone in ZONES:
        before = time.time()
        result = discover.allocated_names(zone, timeout=TIMEOUT)
        zones.append({"zone": zone, "seconds": round(time.time() - before, 1),
                      "source": result["source"], "names": result.get("found", 0)})
    control_seconds = round(time.time() - started, 1)

    hosts = [line.strip() for line in open(os.path.join(ROOT, "bench", "data", "positive-set.txt"),
                                           encoding="utf-8") if line.strip()][:5]
    database = {"entries": []}
    started = time.time()
    verdicts = [engine.check_host(host, database, discover=True, timeout=TIMEOUT)["verdict"]
                for host in hosts]
    host_seconds = round(time.time() - started, 1)

    # Which classes of host pay for the measured channel at all. A host the table
    # confirms returns before discovery runs, so it pays nothing for a source it did
    # not need; a host the table cannot confirm pays for the measurement, which is
    # the point of it.
    classes = []
    database = engine.load_fingerprints()
    for host in ("dangle-nfott6n9oi1u.herokuapp.com", "dangle-ii37ciu8cpku.s3.amazonaws.com",
                 "dangle-hz57rbu7ka9a.github.io", "example.com"):
        discover._CRT["used"] = 0
        before = time.time()
        result = engine.check_host(host, database, discover=True, timeout=TIMEOUT)
        classes.append({"host": host, "verdict": result["verdict"],
                        "decided_by": result.get("decided_by"),
                        "seconds": round(time.time() - before, 1),
                        "discovery_ran": bool((result.get("evidence") or {}).get("discovery")),
                        "crt_asks": discover._CRT["used"]})

    record = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "host_classes": classes,
        "timeout_seconds": TIMEOUT,
        "control_lookup": {"zones": zones, "seconds": control_seconds},
        "five_hosts": {"hosts": hosts, "verdicts": verdicts, "seconds": host_seconds},
        "caveat": ("the five-host run and the host classes both follow the control lookup in the same "
                   "process, so the zone profiles are warm and they measure the repeat cost. The cold "
                   "figures, measured in a fresh process, were 23.4 s for the five hosts (baseline 40.8 s, "
                   "also cold) and 0.5 s / 0.4 s / 9.6 s / 0.1 s for the four host classes. What the "
                   "classes show is a fact about control flow rather than about timing: the two hosts the "
                   "table confirms return before discovery runs and ask certificate transparency nothing, "
                   "and the one it cannot confirm pays for the measurement."),
        "baseline": {
            "control_lookup_seconds": 69.4,
            "five_hosts_seconds": 40.8,
            "how": "measured on 34d9d2a's predecessor in the same session, same zones, same five "
                   "hosts, same 8 s timeout: bench/data/discovery-timing.json records the after-run "
                   "and this block records what it replaced",
        },
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    atomic_io.write_json(out_path, record, indent=2, sort_keys=True)
    print("control lookup: %ss for %d zones (baseline 69.4s)" % (control_seconds, len(ZONES)))
    for row in zones:
        print("  %-12s %5.1fs %s" % (row["zone"], row["seconds"], row["source"]))
    print("five hosts: %ss (baseline 40.8s), verdicts %s" % (host_seconds, verdicts))
    for row in classes:
        print("  %-42s %-14s %5.1fs %-12s discovery=%s crt_asks=%d"
              % (row["host"], row["verdict"], row["seconds"], row["decided_by"],
                 "yes" if row["discovery_ran"] else "no", row["crt_asks"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
