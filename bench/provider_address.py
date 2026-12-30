#!/usr/bin/env python3
"""Is the target's own address a usable signal for one provider, measured rather than assumed?

D-9 says a provider may declare that its target's address decides whether a name is live, but only
after that is measured for that provider - CloudFront is the only one measured so far, and applying
its measurement to another provider would be the same defect as a fingerprint carried by a default
error page.

This takes the measurement for one provider zone: names behind hosts the field scan could not decide
and names nobody registered. If every live name answers with an address and no unregistered one does,
the address is usable in the safe direction - an address means the name exists.

    python3 bench/provider_address.py --provider zendesk --zone zendesk.com
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import dns  # noqa: E402

UNVERIFIABLE = os.path.join(ROOT, "bench", "data", "unverifiable-hosts.json")


def live_targets(provider, zone, limit=10):
    """Targets, in this zone, behind the hosts the field scan could not decide."""
    with open(UNVERIFIABLE, encoding="utf-8") as fh:
        rows = (json.load(fh) or {}).get("rows") or []
    out = []
    for row in rows:
        if row.get("provider") != provider:
            continue
        target = (row.get("target") or "").lower().rstrip(".")
        if target.endswith("." + zone) and target not in out:
            out.append(target)
    return out[:limit]


def ask(name, timeout):
    answer = dns.query(name, 1, timeout)
    records = answer.get("records") or []
    return {"name": name, "status": answer.get("status"), "addresses": len(records)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", required=True)
    ap.add_argument("--zone", required=True)
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--random", type=int, default=3)
    ap.add_argument("--min-live", type=int, default=2,
                    help="how many live names a measurement needs before it can say anything; a "
                         "single name is an anecdote about a provider, not a measurement of it")
    ap.add_argument("--timeout", type=float, default=6.0)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    out = args.out or os.path.join(ROOT, "bench", "data", "provider-address-%s.json" % args.provider)

    live = [ask(n, args.timeout) for n in live_targets(args.provider, args.zone, args.limit)]
    random_names = ["dangle-addr-%s.%s" % (hashlib.sha256(s.encode()).hexdigest()[:10], args.zone)
                    for s in ("a", "b", "c")][:args.random]
    unregistered = [ask(n, args.timeout) for n in random_names]
    live_with = [r for r in live if r["addresses"]]
    random_with = [r for r in unregistered if r["addresses"]]
    sound = (len(live) >= args.min_live and len(live_with) == len(live) and not random_with)
    record = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "provider": args.provider,
        "zone": args.zone,
        "what": "names behind hosts the field scan could not decide, and names nobody registered, "
                "asked of DNS: an address is usable as a liveness signal only if the live names all "
                "answer with one and no unregistered name does",
        "live_names": len(live),
        "live_with_an_address": len(live_with),
        "unregistered_names": len(unregistered),
        "unregistered_with_an_address": len(random_with),
        "min_live": args.min_live,
        "rule_sound": sound,
        "live": live,
        "unregistered": unregistered,
    }
    record["conclusion"] = (
        "the address is a usable signal for this provider in the safe direction: an address means the "
        "name exists, so a host whose target has one is not dangling" if sound else
        "the measurement does not support the rule for this provider: %d of %d live names answered "
        "with an address, %d of %d unregistered names did, and at least %d live names are needed "
        "before the answer means anything"
        % (len(live_with), len(live), len(random_with), len(unregistered), args.min_live))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with atomic_io.open_text(out) as fh:
        json.dump(record, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(json.dumps({k: v for k, v in record.items() if k not in ("live", "unregistered")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
