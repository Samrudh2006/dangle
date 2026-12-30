#!/usr/bin/env python3
"""What shape are the 66 labelled positives, and how does each shape get decided?

One unregistered label per provider is a takeover opportunity, but not every one of
them is the shape a CNAME checker works on. A label registered at a provider's own
zone (`x.cloudfront.net`) resolves there directly; the record a takeover hangs on is a
customer subdomain that CNAMEs into such a name. Counting the two shapes apart is what
tells a reader whether a rate is measuring the tool or the corpus.

    python3 bench/positive_shape.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import discover, dns, engine  # noqa: E402


def why_no_page(target, timeout):
    """Whether the zone walk failed because the zone refuses or because it exists empty.

    The two are different facts. A zone that NXDOMAINs a name nobody registered is
    refusing to say anything; a zone that answers NOERROR with no records is saying the
    name is not there, and there is simply no page to fetch for it. Neither is a bug in
    the walk, and the page should not imply that it is.
    """
    walk = discover.find_zone(target, timeout=timeout)
    statuses = [a.get("status") for a in walk["attempts"]]
    records = [len(a.get("addresses") or []) for a in walk["attempts"]]
    if any(s_ == "NOERROR" and r == 0 for s_, r in zip(statuses, records)):
        why = "the zone exists but answers a name nobody registered with no records"
    elif statuses and all(s_ == "NXDOMAIN" for s_ in statuses):
        why = "the zone answers a name nobody registered with NXDOMAIN"
    elif not statuses:
        why = "there was no ancestor zone to ask"
    else:
        why = "the walk got mixed answers"
    return {"attempts": walk["attempts"], "why": why}


def shape(host, measured, fpdb, timeout):
    chain = dns.cname_chain(host, timeout=timeout)
    target = chain.get("target")
    table = engine.check_host(host, fpdb, discover=False, timeout=timeout)
    row = {"host": host,
           "has_cname": bool(target) and target != host,
           "target": target,
           "measured_decision": measured,
           "table_verdict": table["verdict"]}
    if measured == "no_unowned_page_measured" and row["has_cname"]:
        row["no_page"] = why_no_page(target, timeout)
    return row


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--discover", default=os.path.join(ROOT, "bench", "data", "discover.json"))
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "positive-shape.json"))
    ap.add_argument("--timeout", type=float, default=8.0)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args(argv)

    with open(args.discover, encoding="utf-8") as fh:
        record = json.load(fh)
    rows = [r for r in record.get("rows", []) if r.get("corpus") == "positive"]
    fpdb = engine.load_fingerprints()
    started = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        out = list(pool.map(lambda r: shape(r["host"], r.get("discovery"), fpdb, args.timeout), rows))

    def tally(rows_):
        got = {}
        for row in rows_:
            key = row["measured_decision"] or "no_measurement"
            got[key] = got.get(key, 0) + 1
        return got

    cname = [r for r in out if r["has_cname"]]
    direct = [r for r in out if not r["has_cname"]]
    whys = {}
    for row in out:
        why = (row.get("no_page") or {}).get("why")
        if why:
            whys[why] = whys.get(why, 0) + 1
    summary = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "why_no_page": whys,
               "hosts": len(out),
               "with_a_cname": {"hosts": len(cname), "decisions": tally(cname),
                                "confirmed": len([r for r in cname
                                                  if r["measured_decision"] == "host_matches_unowned_page"])},
               "no_cname": {"hosts": len(direct), "decisions": tally(direct),
                            "confirmed": len([r for r in direct
                                              if r["measured_decision"] == "host_matches_unowned_page"])},
               "seconds": round(time.time() - started, 1), "rows": out}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    atomic_io.write_json(args.out, summary, indent=2, sort_keys=True)
    print(json.dumps({k: summary[k] for k in ("hosts", "with_a_cname", "no_cname", "why_no_page")},
                     indent=1))
    print("%.1fs" % summary["seconds"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
