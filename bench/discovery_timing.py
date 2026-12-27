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

    record = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "timeout_seconds": TIMEOUT,
        "control_lookup": {"zones": zones, "seconds": control_seconds},
        "five_hosts": {"hosts": hosts, "verdicts": verdicts, "seconds": host_seconds},
        "caveat": ("the five-host run follows the control lookup in the same process, so the zone "
                   "profiles are warm and it measures the repeat cost. The cold figure, measured in "
                   "a fresh process after the fix, was 23.4 s for the same five hosts; the baseline "
                   "40.8 s was cold too, so the cold-to-cold comparison is 40.8 s to 23.4 s."),
        "baseline": {
            "control_lookup_seconds": 69.4,
            "five_hosts_seconds": 40.8,
            "how": "measured on 34d9d2a's predecessor in the same session, same zones, same five "
                   "hosts, same 8 s timeout: bench/data/discovery-timing.json records the after-run "
                   "and this block records what it replaced",
        },
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print("control lookup: %ss for %d zones (baseline 69.4s)" % (control_seconds, len(ZONES)))
    for row in zones:
        print("  %-12s %5.1fs %s" % (row["zone"], row["seconds"], row["source"]))
    print("five hosts: %ss (baseline 40.8s), verdicts %s" % (host_seconds, verdicts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
