#!/usr/bin/env python3
"""Where the rows that never complete a handshake actually stop.

Ten of the 84 undecidable rows never reach a certificate: the connection fails before there is one.
That failure is not a cause by itself - a name that does not resolve and a name that resolves to an
endpoint that never answers are different facts, and only the first says the chain ends at nothing.

This follows each of those rows one step past the host: what the CNAME points at, whether that target
resolves at all, and whether anything answers on 443. It decides no verdict; the rows stay undecidable
because nothing here proves a name can be claimed.

    python3 bench/unreached_targets.py
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import ssl
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
OUT = os.path.join(ROOT, "bench", "data", "unreached-targets.json")
TIMEOUT = 10.0


def resolves(name: str):
    try:
        infos = socket.getaddrinfo(name, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        return [], "%s" % exc.strerror
    addresses = sorted({info[4][0] for info in infos})
    return addresses, None


def answers(name: str, port: int = 443):
    try:
        with socket.create_connection((name, port), timeout=TIMEOUT) as sock:
            sock.settimeout(TIMEOUT)
            if port == 443:
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                with ctx.wrap_socket(sock, server_hostname=name):
                    return True, None
            return True, None
    except Exception as exc:
        return False, "%s: %s" % (type(exc).__name__, exc)


def classify(row):
    if not row.get("target_addresses"):
        return "the CNAME target does not resolve"
    if not row.get("target_answers_on_443"):
        return "the target resolves and nothing answers on 443"
    return "the target resolves and answers; the failure is above it"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    scan = json.load(open(os.path.join(ROOT, "bench", "data", "field-cnames.json")))["scan"]["rows"]
    presented = json.load(open(os.path.join(ROOT, "bench", "data", "tls-presented.json")))
    unreached = [host for host, row in presented["hosts"].items() if not row.get("certificate")]
    by_host = {r["host"]: r for r in scan}
    rows = []
    for host in unreached:
        target = (by_host.get(host) or {}).get("target")
        row = {"host": host, "target": target,
               "provider": (by_host.get(host) or {}).get("provider")}
        if target:
            addresses, error = resolves(target)
            row["target_addresses"] = addresses
            row["target_resolve_error"] = error
            if addresses:
                ok, why = answers(target)
                row["target_answers_on_443"] = ok
                row["target_answer_error"] = why
        else:
            row["target_addresses"] = []
            row["target_resolve_error"] = "no CNAME target recorded for this row"
        row["cause"] = classify(row)
        rows.append(row)
    groups = {}
    for row in rows:
        groups.setdefault(row["cause"], []).append(row["host"])
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "where the rows that never complete a handshake stop",
        "note": ("one step past the host: the CNAME target, whether it resolves, whether anything "
                 "answers on 443. No verdict is decided here; a target that does not resolve is not "
                 "by itself proof that its name can be claimed."),
        "rows": len(rows),
        "groups": {k: {"count": len(v), "examples": v[:3]} for k, v in
                   sorted(groups.items(), key=lambda kv: -len(kv[1]))},
        "hosts": {r["host"]: {k: v for k, v in r.items() if k != "host"} for r in rows},
    }
    atomic_io.write_json(args.out, doc, indent=1, sort_keys=True)
    for label, group in sorted(doc["groups"].items(), key=lambda kv: -kv[1]["count"]):
        print("%3d  %s" % (group["count"], label))
    print("%d rows -> %s" % (len(rows), os.path.relpath(args.out, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
