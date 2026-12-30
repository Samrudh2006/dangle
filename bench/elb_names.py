#!/usr/bin/env python3
"""Can an ELB name-release rule be measured from public data instead of a credential?

Fifty of the field corpus's undecidable hosts point at ELB load balancers, and the rule that would
decide them - does a deleted load balancer's DNS name stop resolving - needs a load balancer to delete.
This asks the other question first: are there ELB names in certificate transparency that no longer
resolve? If there are, an ELB name can go away, which is evidence in the right direction even though
it is not the controlled measurement D-9 asks for.

    python3 bench/elb_names.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import dns  # noqa: E402

ZONE = "us-east-1.elb.amazonaws.com"


def crt_names(zone, timeout=45.0):
    url = ("https://crt.sh/?q=%25." + zone + "&output=json&exclude=expired")
    started = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "dangle-elb/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc), "names": [],
                "seconds": round(time.time() - started, 1)}
    names = set()
    rows = 0
    try:
        for row in json.loads(body):
            rows += 1
            for name in (row.get("name_value") or "").split("\n"):
                name = name.strip().lower().rstrip(".")
                if name.endswith("." + zone) and "*" not in name:
                    names.add(name)
    except ValueError:
        return {"ok": False, "error": "the answer was not JSON", "names": [],
                "seconds": round(time.time() - started, 1)}
    return {"ok": True, "rows": rows, "names": sorted(names),
            "seconds": round(time.time() - started, 1)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--zone", default=ZONE)
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "elb-names.json"))
    args = ap.parse_args(argv)
    found = crt_names(args.zone)
    sample = found["names"][:args.limit]
    resolved, empty, absent = [], [], []
    for name in sample:
        chain = dns.cname_chain(name, timeout=6.0)
        addresses = chain.get("addresses") or []
        if addresses:
            resolved.append(name)
        elif chain.get("answered"):
            (empty if chain.get("target_status") == "NOERROR" else absent).append(name)
    record = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "what": "an ELB zone asked of certificate transparency, and what the names it returns "
                "answer today: a name that had a certificate and now resolves to nothing is a name "
                "that went away",
        "zone": args.zone,
        "source": "crt.sh",
        "source_ok": found["ok"],
        "source_error": found.get("error"),
        "source_rows": found.get("rows"),
        "names": len(found["names"]),
        "sampled": len(sample),
        "resolved": len(resolved),
        "empty_answer": len(empty),
        "absent": len(absent),
        "conclusion": None,
    }
    if not found["ok"]:
        record["conclusion"] = ("the observational route is closed as well: the source refused the "
                                "zone, so nothing is known about ELB name release from public data "
                                "either")
    elif not found["names"]:
        record["conclusion"] = ("certificate transparency returns no names beneath this zone, so "
                                "there is no public sample to measure name release on: the "
                                "observational route is closed and only the credential route remains")
    elif resolved and not (empty or absent):
        record["conclusion"] = ("every sampled name still resolves, which is consistent with names "
                                "never being released but does not prove it")
    else:
        record["conclusion"] = ("some sampled names no longer resolve, which is evidence that an "
                                "ELB name can go away - but not the controlled measurement D-9 asks "
                                "for, because the deletion itself was not observed")
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with atomic_io.open_text(args.out) as fh:
        json.dump(record, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(json.dumps({k: v for k, v in record.items() if k != "conclusion"}, indent=1))
    print(record["conclusion"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
