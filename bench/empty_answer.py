#!/usr/bin/env python3
"""Does an empty NOERROR answer mean the name is absent, or only that DNS is quiet?

The engine treats a CNAME target that answers NOERROR with no address as a dead record
(commit e2bedd7). That is only sound if a name that exists answers with addresses. This
asks three kinds of name in the same zones and records what DNS says:

  * live      - distribution names behind hosts that serve a real site,
  * deleted   - distribution names behind hosts whose chain ends nowhere,
  * random    - names nobody registered.

If the live names answer with addresses and the other two do not, the empty answer is a
usable signal. If a live name also answers empty, the rule is wrong and this is the
record that says so.

    python3 bench/empty_answer.py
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

# Distribution names taken from real hosts: the first three are the CNAME targets of
# hosts whose provider page differs from the unregistered page, which means the
# distribution served something; the last two are targets whose chain ends nowhere.
LIVE = ["dq33tynpwunh.cloudfront.net", "d2bpbxj073a3ev.cloudfront.net",
        "d279wn0r5doaz5.cloudfront.net"]
DELETED = ["d305ixpfhtjku9.cloudfront.net", "d18ab3jea8g7s5.cloudfront.net"]


def ask(name, kind, timeout):
    answer = dns.query(name, 1, timeout)
    records = answer.get("records") or []
    return {"name": name, "kind": kind, "status": answer.get("status"),
            "addresses": len(records), "empty": not records}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "empty-answer-signal.json"))
    ap.add_argument("--timeout", type=float, default=6.0)
    ap.add_argument("--random", type=int, default=2)
    args = ap.parse_args(argv)

    random_names = ["dangle-empty-%s.cloudfront.net" % hashlib.sha256(s.encode()).hexdigest()[:10]
                    for s in ("a", "b")][:args.random]
    started = time.time()
    rows = [ask(n, "live", args.timeout) for n in LIVE]
    rows += [ask(n, "deleted", args.timeout) for n in DELETED]
    rows += [ask(n, "random", args.timeout) for n in random_names]
    by = {}
    for row in rows:
        by.setdefault(row["kind"], {"names": 0, "empty": 0})
        by[row["kind"]]["names"] += 1
        by[row["kind"]]["empty"] += 1 if row["empty"] else 0
    record = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "kinds": by, "seconds": round(time.time() - started, 1), "rows": rows,
              # The rule e2bedd7 ships: an empty answer means the name is absent. Sound
              # only if every live name answers with at least one address.
              "rule_sound": by.get("live", {}).get("empty", 1) == 0}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    atomic_io.write_json(args.out, record, indent=2, sort_keys=True)
    print(json.dumps({"kinds": by, "rule_sound": record["rule_sound"]}, indent=1))
    for row in rows:
        print("  %-34s %-8s %-9s addresses=%d" % (row["name"], row["kind"], row["status"], row["addresses"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
