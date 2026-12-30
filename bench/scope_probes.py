#!/usr/bin/env python3
"""Ask the tool about the shapes its method cannot see, and record the answers.

Every claim on the page about what this does not do was a sentence typed from memory
until now. The limits list says the method reads the DNS chain, and that is only
honest if it says what the chain requirement costs: a host pointed at a provider's
address rather than at a provider's name answers with addresses and no CNAME, so the
chain never appears and the host is never considered. This records that, next to the
same provider behind a CNAME that does end at an unclaimed name, so the two are read
together.

    python3 bench/scope_probes.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402

# host, what the probe is for
PROBES = (
    ("s3.amazonaws.com", "the provider's own apex: addresses and no CNAME in the answer"),
    ("dangle-ii37ciu8cpku.s3.amazonaws.com",
     "the same provider behind a CNAME that ends at a bucket nobody owns"),
    ("dangle-nfott6n9oi1u.herokuapp.com",
     "a provider whose DNS answers any name; the console, which decides on DNS alone, calls this "
     "unverifiable, and the provider's own HTTP reply decides it here"),
    ("example.com", "a name with no chain into a provider at all"),
)


def check(host: str) -> dict:
    out = subprocess.run([sys.executable, "-m", "dangle", "check", host, "--json"],
                         cwd=ROOT, capture_output=True, text=True, timeout=180)
    if out.returncode not in (0, 1):
        raise SystemExit("dangle check %s failed: %s" % (host, out.stderr[-400:]))
    doc = json.loads(out.stdout)
    row = (doc.get("results") or [{}])[0]
    dns = row.get("dns") or {}
    hops = dns.get("hops") or []
    return {
        "host": host,
        "verdict": row.get("verdict"),
        "reason": row.get("reason"),
        "decided_by": row.get("decided_by"),
        "hops": len(hops),
        "cname_hops": sum(1 for h in hops if h.get("status") == "CNAME"),
        "first_hop_status": (hops[0].get("status") if hops else None),
        "addresses": len(dns.get("addresses") or []),
        "target": dns.get("target"),
    }


def head_commit() -> str | None:
    out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                         capture_output=True, text=True)
    return out.stdout.strip() or None


def main() -> int:
    rows = []
    for host, purpose in PROBES:
        row = check(host)
        row["purpose"] = purpose
        rows.append(row)
        print("  %-40s %-16s cname hops %d" % (host, row["verdict"], row["cname_hops"]), flush=True)
    apex, cname_case = rows[0], rows[1]
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "engine_commit": head_commit(),
        "note": ("the chain requirement, measured. The apex answers with addresses and no CNAME "
                 "and is never considered; the same provider behind a CNAME that ends at an "
                 "unclaimed name is a finding. Read together they say what the method cannot see."),
        "probes": rows,
        # The claim the page makes, computed here rather than typed there.
        "address_only_is_invisible": (apex["verdict"] == "not_a_candidate"
                                      and apex["cname_hops"] == 0 and apex["addresses"] > 0),
        "same_provider_behind_a_cname_is_a_finding": cname_case["verdict"] == "dangling",
        "apex_verdict": apex["verdict"],
        "apex_reason": apex["reason"],
        "apex_addresses": apex["addresses"],
    }
    path = os.path.join(ROOT, "bench", "data", "scope-probes.json")
    with atomic_io.open_text(path) as fh:
        json.dump(doc, fh, indent=1)
        fh.write("\n")
    print("wrote %s" % os.path.relpath(path, ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
