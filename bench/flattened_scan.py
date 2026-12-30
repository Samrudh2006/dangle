#!/usr/bin/env python3
"""How often does each resolver this tool asks flatten a CNAME?

D-17 made the walk record CNAME_NOT_SERVED instead of reading a flattened chain as its end. That
removes a way to be confidently wrong; it does not say how often the case occurs. This asks the
question per resolver, over the rows that returned not_a_candidate - the rows a flattened chain
could have hidden in - and counts a host nobody could ask about as unmeasured, never as not
flattened.

    python3 bench/flattened_scan.py --workers 16
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import dns  # noqa: E402

SOURCE = os.path.join(ROOT, "bench", "data", "field-cnames.json")
OUT = os.path.join(ROOT, "bench", "data", "flattened-scan.json")
VERDICT = "not_a_candidate"


def commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception:
        return None


def ask(host, resolver):
    """One host, one resolver: served, flattened, nothing, nxdomain, or unmeasured."""
    q5 = dns.query(host, 5, resolver=resolver)
    if not q5["answered"]:
        return {"state": "unmeasured", "why": "the CNAME query was not answered"}
    if q5["records"]:
        return {"state": "served", "target": q5["records"][0]["data"]}
    if q5["status"] == "NXDOMAIN":
        return {"state": "nxdomain"}
    q1 = dns.query(host, 1, resolver=resolver)
    if not q1["answered"]:
        return {"state": "unmeasured", "why": "the address query was not answered"}
    owners = sorted({(r.get("name") or "").lower().rstrip(".")
                     for r in q1["records"] if r.get("name")})
    owners = [o for o in owners if o and o != host]
    if owners:
        return {"state": "flattened", "target": owners[0],
                "addresses": [r["data"] for r in q1["records"]]}
    if q1["records"]:
        return {"state": "no_cname_plain_addresses"}
    return {"state": "nothing"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=16)
    args = ap.parse_args()
    rows = json.load(open(SOURCE))["scan"]["rows"]
    hosts = sorted({r["host"] for r in rows if r.get("verdict") == VERDICT})
    resolvers = [name for name, _url, _ok in dns.RESOLVERS]
    per = {name: {"checked": 0, "served": 0, "flattened": 0, "nxdomain": 0, "nothing": 0,
                  "no_cname_plain_addresses": 0, "unmeasured": 0, "unmeasured_hosts": []}
           for name in resolvers}
    flattened_hosts = []

    # A zero is only worth reporting next to a positive control: five hosts the corpus already
    # knows have a CNAME, asked for addresses as well as for the CNAME. If the address answer comes
    # back owned by the target name, the signal the detector reads exists in the wild and the zero
    # above means "these resolvers served the CNAME", not "the detector never fires".
    control_hosts = [r["host"] for r in rows if r.get("target")][:5]
    control = {name: {"hosts": 0, "cname_served": 0, "a_owner_is_the_target": 0, "examples": []}
               for name in resolvers}

    def control_one(host):
        out = {}
        for name in resolvers:
            q5 = dns.query(host, 5, resolver=name)
            q1 = dns.query(host, 1, resolver=name)
            owners = sorted({(r.get("name") or "").lower().rstrip(".")
                             for r in q1.get("records", []) if r.get("name")})
            target = q5["records"][0]["data"] if q5.get("records") else None
            out[name] = {"served": bool(q5.get("records")), "target": target,
                         "a_owners": owners, "owner_is_target": bool(target and target in owners)}
        return host, out

    with ThreadPoolExecutor(max_workers=4) as pool:
        for host, out in pool.map(control_one, control_hosts):
            for name, res in out.items():
                b = control[name]
                b["hosts"] += 1
                b["cname_served"] += 1 if res["served"] else 0
                b["a_owner_is_the_target"] += 1 if res["owner_is_target"] else 0
                if len(b["examples"]) < 2:
                    b["examples"].append({"host": host, "target": res["target"],
                                          "a_owners": res["a_owners"]})

    def one(host):
        return host, {name: ask(host, name) for name in resolvers}

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for host, results in pool.map(one, hosts):
            for name, res in results.items():
                bucket = per[name]
                bucket["checked"] += 1
                bucket[res["state"]] += 1
                if res["state"] == "unmeasured":
                    bucket["unmeasured_hosts"].append(host)
                if res["state"] == "flattened":
                    flattened_hosts.append({"host": host, "resolver": name,
                                            "flattened_to": res["target"]})

    doc = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "engine_commit": commit(),
        "question": "does a resolver answer a CNAME query with the final name's addresses and serve no "
                    "CNAME record, on a host whose verdict is not_a_candidate",
        "verdict_measured": VERDICT,
        "hosts": len(hosts),
        "resolvers": resolvers,
        "per_resolver": per,
        "flattened": flattened_hosts,
        "control": control,
        "flattened_count": len(flattened_hosts),
        "rule": "a hop whose address answer is owned by another name, with no CNAME served, is "
                "CNAME_NOT_SERVED (D-17)",
        "note": "unmeasured is a host nobody could ask about, counted separately; the denominator for "
                "each rate is checked minus unmeasured",
    }
    atomic_io.write_json(OUT, doc, indent=1)
    open(OUT, "a").write("\n")
    for name in resolvers:
        b = per[name]
        asked = b["checked"] - b["unmeasured"]
        rate = ("%.1f%%" % (100.0 * b["flattened"] / asked)) if asked else "n/a"
        print("%-11s checked %d  asked %d  flattened %d (%s)  served %d  nxdomain %d  nothing %d  "
              "plain-addresses %d  unmeasured %d"
              % (name, b["checked"], asked, b["flattened"], rate, b["served"], b["nxdomain"],
                 b["nothing"], b["no_cname_plain_addresses"], b["unmeasured"]))
    for name in resolvers:
        b = control[name]
        print("control   %-11s %d hosts with a known CNAME: %d served the CNAME, %d answered with "
              "addresses owned by the target name" % (name, b["hosts"], b["cname_served"],
                                                      b["a_owner_is_the_target"]))
    print("wrote %s" % os.path.relpath(OUT, ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
