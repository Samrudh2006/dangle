#!/usr/bin/env python3
"""Verify a finding against a second resolver, and keep the public record nameless.

A finding is a claim about somebody else's DNS. The tool's own chain is one observation;
a public resolver asked over HTTPS, independent of the machine's resolver, is a second one.
This asks two of them and records what each said, so the claim rests on evidence a reader
can check rather than on the tool agreeing with itself.

The public record does not carry the host. A dangling record belongs to its owner, and a
repository is a public place: the record holds a hash of the host, the redacted label, and
every answer, so a later run can prove it verified the same host without publishing it.
The real name goes to stdout and, when asked, to a private file.

    python3 bench/verify_finding.py --host example.com --label example.com
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import dns  # noqa: E402

RESOLVERS = {
    "google": "https://dns.google/resolve",
    "cloudflare": "https://cloudflare-dns.com/dns-query",
}
TYPES = {"A": 1, "CNAME": 5}


def ask(resolver_url, name, rrtype, timeout):
    """One DNS question to one public resolver over HTTPS, in its JSON form."""
    query = urllib.parse.urlencode({"name": name, "type": rrtype})
    req = urllib.request.Request("%s?%s" % (resolver_url, query),
                                 headers={"accept": "application/dns-json",
                                          "User-Agent": "dangle-verify/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.load(resp)
    answers = [(a.get("type"), a.get("data")) for a in body.get("Answer") or []]
    return {"status": body.get("Status"), "answers": answers}


def verify(host, label, timeout, random_labels):
    out = {"host_hash": hashlib.sha256(host.encode()).hexdigest()[:16],
           "host_label": label, "asked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "resolvers": {}}
    chain = dns.cname_chain(host, timeout=timeout)
    target = chain.get("target")
    # The chain's names are the finding. Record its shape, hash the names, publish neither.
    out["chain"] = {"target_hash": hashlib.sha256((target or "").encode()).hexdigest()[:16],
                    "hops": [{"is_host": (h.get("name") or "").lower() == host,
                              "has_target": bool(h.get("target")),
                              "status": h.get("status"),
                              "addresses": len(h.get("addresses") or [])}
                             for h in chain.get("hops") or []]}
    if not target or target == host:
        out["verdict"] = "no_cname"
        return out
    zone = target.split(".", 1)[1] if "." in target else target
    controls = ["dangle-verify-%s.%s" % (random_labels[i], zone) for i in range(2)]
    for name, url in RESOLVERS.items():
        host_a = ask(url, host, "A", timeout)
        host_cname = ask(url, host, "CNAME", timeout)
        target_a = ask(url, target, "A", timeout)
        control_answers = [ask(url, c, "A", timeout) for c in controls]
        host_points_at_target = any(t == 5 and d.rstrip(".") == target
                                    for t, d in host_cname["answers"])
        target_empty = target_a["status"] == 0 and not target_a["answers"]
        controls_absent = all(v["status"] == 3 for v in control_answers)
        # What a public record may hold: the statuses and the counts, never the names.
        # A resolver answer carries the hostname and the target in its data field, so the
        # answers themselves are not publishable for a host whose owner has not been told.
        out["resolvers"][name] = {
            "host_a_status": host_a["status"], "host_a_answers": len(host_a["answers"]),
            "host_cname_status": host_cname["status"], "host_cname_answers": len(host_cname["answers"]),
            "target_a_status": target_a["status"], "target_a_answers": len(target_a["answers"]),
            "control_statuses": [v["status"] for v in control_answers],
            "host_points_at_target": host_points_at_target,
            "target_is_empty": target_empty,
            "controls_are_absent": controls_absent,
        }
    every = all(r["host_points_at_target"] and r["target_is_empty"] and r["controls_are_absent"]
                for r in out["resolvers"].values())
    out["verdict"] = "dangling_confirmed" if every else "not_confirmed"
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True)
    ap.add_argument("--label", default="withheld-until-the-owner-is-told",
                    help="what the public record calls this host")
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "finding-verification.json"))
    ap.add_argument("--private-out", default=None,
                    help="where the real host may be written; the public record never holds it")
    ap.add_argument("--timeout", type=float, default=8.0)
    args = ap.parse_args(argv)

    host = args.host.lower().rstrip(".")
    labels = [hashlib.sha256(("verify1" + host).encode()).hexdigest()[:10],
              hashlib.sha256(("verify2" + host).encode()).hexdigest()[:10]]
    record = verify(host, args.label, args.timeout, labels)
    if args.private_out:
        with open(args.private_out, "w", encoding="utf-8") as fh:
            json.dump({"host": host, "record": record}, fh, indent=1)
            fh.write("\n")
    existing = []
    if os.path.exists(args.out):
        try:
            with open(args.out, encoding="utf-8") as fh:
                existing = json.load(fh).get("findings") or []
        except (OSError, ValueError):
            existing = []
    # Only a confirmed finding goes into the record. On 2026-12-28 a host that both resolvers
    # refused to confirm was written here anyway, and the next scan then treated it as an
    # already-verified finding and skipped the check - a record that said "verified" about the one
    # thing it had just failed to verify. An unconfirmed answer is printed and exits 1.
    if record["verdict"] == "dangling_confirmed":
        # One entry per host hash: re-running verifies again rather than stacking duplicates.
        existing = [e for e in existing if e.get("host_hash") != record["host_hash"]] + [record]
    else:
        existing = [e for e in existing if e.get("host_hash") != record["host_hash"]]
    doc = {"measured_at": record["asked_at"], "resolvers": sorted(RESOLVERS),
           "findings": existing}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
        fh.write("\n")
    print("%s -> %s" % (host, record["verdict"]))
    for name, got in record["resolvers"].items():
        print("  %-11s cname=%s target_empty=%s controls_absent=%s"
              % (name, got["host_points_at_target"], got["target_is_empty"],
                 got["controls_are_absent"]))
    return 0 if record["verdict"] == "dangling_confirmed" else 1


if __name__ == "__main__":
    sys.exit(main())
