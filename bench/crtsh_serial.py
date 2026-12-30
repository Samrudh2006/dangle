#!/usr/bin/env python3
"""Does crt.sh answer a private suffix when it is asked on its own?

bench/data/source-availability.json recorded crt.sh answering 502 for a zone asked
alone, and bench/data/scan-run.json recorded it returning no names for any zone
while eight zones asked at once. Those two results disagree, and the disagreement
matters: the allocated-name control depends on names in the provider's own zone,
and if the source answers alone but not under a scan then the fix is to serialise
the calls, not to give up on the source.

This asks the same zones twice - once one at a time, once with eight threads - and
counts how many answered with names.

    python3 bench/crtsh_serial.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import enumerate as enum_mod  # noqa: E402

ZONES = ["github.io", "netlify.app", "vercel.app", "herokuapp.com", "huntington.com"]
TIMEOUT = 10.0


def ask(zone, timeout=TIMEOUT):
    started = time.time()
    try:
        report = enum_mod.from_crtsh(zone, timeout)
    except Exception as exc:  # a bench records the failure, it does not raise it
        report = {"ok": False, "status": None, "error": repr(exc)[:80], "names": []}
    return {"zone": zone, "ok": bool(report.get("ok")), "status": report.get("status"),
            "error": report.get("error"), "names": len(report.get("names") or []),
            "seconds": round(time.time() - started, 2)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "crtsh-serial.json"))
    ap.add_argument("--timeout", type=float, default=TIMEOUT)
    args = ap.parse_args(argv)

    serial = [ask(z, args.timeout) for z in ZONES]
    with ThreadPoolExecutor(max_workers=8) as pool:
        concurrent = list(pool.map(lambda z: ask(z, args.timeout), ZONES))

    def answered(rows):
        return sum(1 for r in rows if r["names"] > 0)

    record = {
        "source": "crt.sh", "zones": ZONES, "timeout_seconds": args.timeout,
        "serial": serial, "concurrent_8": concurrent,
        "serial_answered": answered(serial), "concurrent_answered": answered(concurrent),
        "private_zones": [z for z in ZONES if z not in ("huntington.com",)],
        "serial_private_answered": answered([r for r in serial if r["zone"] != "huntington.com"]),
        "concurrent_private_answered": answered([r for r in concurrent if r["zone"] != "huntington.com"]),
        "taken_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    atomic_io.write_json(args.out, record, indent=2, sort_keys=True)

    for label, rows in (("serial", serial), ("concurrent x8", concurrent)):
        print(label)
        for r in rows:
            print("  %-18s ok=%-5s status=%-6s names=%-4d %5.2fs %s"
                  % (r["zone"], r["ok"], r["status"], r["names"], r["seconds"], r["error"] or ""))
    print("answered with names: serial %d/%d, concurrent %d/%d"
          % (record["serial_answered"], len(ZONES),
             record["concurrent_answered"], len(ZONES)))
    print("private suffixes only: serial %d/%d, concurrent %d/%d"
          % (record["serial_private_answered"], len(record["private_zones"]),
             record["concurrent_private_answered"], len(record["private_zones"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
