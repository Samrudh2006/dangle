#!/usr/bin/env python3
"""For the providers whose zone answers nothing, does a name that resolves mean anything?

bench/data/refusal-census.json found 21 of 66 providers whose zone answers a random
name with nothing at all over HTTP. The question a name-level capability needs
answered first is what the zone does at DNS, because the two answers point in
opposite directions:

  - if a random name is NXDOMAIN, then a host that resolves under that provider is
    a name somebody created, so resolution itself is a signal;
  - if a random name resolves, the zone answers anything, and resolution is not a
    signal at all.

Two random labels per provider, plus the apex as a control that the resolver
answers this zone at all. Three queries per provider, no retries, no HTTP.

The rule this measurement pointed at was written, tried, and not kept, and the
reason is worth recording because the first version of this note got it wrong.
The template was: a silent zone answers a name nobody registered with NXDOMAIN, so
a host under it that resolves was created (claimed) and one that does not resolve
has no resource to take over (dead). A partial run against the positives corpus
showed dangle-76bmj27psivb.tierranet.com and dangle-9jyeptaabmrg.instapage.com
coming back not_a_candidate, which read as two findings lost. They are not: both
were already not_a_candidate in bench/data/discover.json, for the same reason
(no ancestor zone answered a name nobody registered), so the rule changed their
reason and not their verdict. The full positives comparison was not completed
before the run ended, so the change was reverted rather than kept on a reading.
The next run should re-apply it, run the whole positives corpus, and compare 22 of
66 - which is the only comparison that settles it.

The template was fixed, kept (02f3a42) and then withdrawn for good, because the
decisive measurement was the one configuration nobody had run it in: the positives
corpus with an EMPTY fingerprint table, which is the measured channel the page
advertises. On the first six hosts it turned two real findings into not_a_candidate -
dangle-ii37ciu8cpku.s3.amazonaws.com and
dangle-yenhmf1cl7v4.s3-website-us-east-1.amazonaws.com - because their names resolve
at the provider's edge whether or not the bucket exists, so "resolves, therefore
created" is false for exactly the providers this class is made of. With the table on,
the table decided those hosts first and the rule never fired, which is why the
earlier comparisons looked clean.

After the redirect policy landed (1f0a0c0), the field corpus was re-run with the empty
table - the measured channel - on 150 hosts: 0 confirmed, 149
no_unowned_page_measured, 1 host_differs. Same zero as the record, and the point of
the run was to check that constraining redirects did not change what the measured
channel decides. It did not.

The template was then fixed and kept (02f3a42). Two measurements came with it, and
one distinction the next reader needs:

  - the volatile half is the HTTP comparison, not the DNS walk. When two positives
    changed verdict between runs - agilecrm dangling -> not_a_candidate, freshdesk
    the other way - both moved on host_differs versus host_matches, which compares
    the host's page with the provider's unregistered-name page. Distrust that half
    before distrusting the walk.
  - the field corpus, in the direction that matters: 150 hosts known not to be
    dangling, run through the fixed engine, 0 came out claimed. The rule fired on
    116 of them (101 silent_zone_host_resolves, 15 does_not_resolve) and changed
    no verdict, because it only replaces an unresolved verdict and the table had
    already answered those. That is the false-confidence check, and it is a zero.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import dns, engine  # noqa: E402

CENSUS = os.path.join(ROOT, "bench", "data", "refusal-census.json")


def probe_zone(zone):
    """Two random labels in the zone, asked twice: the name's own answer, and the chain.

    The name's own answer is the one that matters. cname_chain reports the status
    of the chain's final target, and a provider that wildcard-CNAMEs every name
    into a target that does not exist reports NXDOMAIN there while the name itself
    answered NOERROR with a CNAME. The first version of this bench read only the
    chain, so it called those zones silent when they answer every name.
    """
    names = ["dangle-nl-%s.%s" % (hashlib.sha256(("%s%d" % (zone, i)).encode()).hexdigest()[:10], zone)
             for i in (1, 2)]
    own, chains = [], []
    for name in names:
        answer = dns.query(name, 1, 6.0)
        own.append({"status": answer.get("status"), "answered": bool(answer.get("answered")),
                    "records": [r.get("data") for r in answer.get("records", [])][:3]})
        chains.append(dns.cname_chain(name, timeout=6.0))
    apex = dns.cname_chain(zone, timeout=6.0)
    statuses = [c.get("target_status") for c in chains]
    own_status = [o["status"] for o in own]
    if all(s == "NXDOMAIN" for s in own_status):
        verdict = "silent_zone"
    elif all(s == "NOERROR" for s in own_status):
        verdict = "answers_any_name"
    else:
        verdict = "mixed"
    return {"zone": zone, "random_status": statuses, "own_status": own_status,
            "verdict": verdict, "apex_status": apex.get("target_status"),
            "own_answers": own, "random_targets": [row.get("target") for row in chains]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "name-level-signal.json"))
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)

    census = json.load(open(CENSUS, encoding="utf-8"))
    zones = sorted({row["zone"] for row in census["rows"] if row.get("kind") == "no_answer"})
    started = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(probe_zone, zones))
    counts = {}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    record = {"zones": len(zones), "counts": counts, "seconds": round(time.time() - started, 1),
              "rows": rows, "taken_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    atomic_io.write_json(args.out, record, indent=2, sort_keys=True)
    for row in rows:
        print("%-26s %-18s own=%s chain=%s" % (row["zone"], row["verdict"],
                                               row["own_status"], row["random_status"]))
    print("%d zones from the refusal census: %s (%.1fs)"
          % (len(zones), counts, record["seconds"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
