#!/usr/bin/env python3
"""Which free, keyless enumerators could stand in when crt.sh refuses?

dangle asks two sources for certificate names. Both throttle: crt.sh 502s and times
out, certspotter answers 429/403 after a page or three, and on 2026-12-27 an evening
run enumerated 314 hosts when crt.sh was down and 848 when it answered. A fallback
would fix that, but a fallback is a claim about coverage, and coverage is a number, so
this measures candidates before anything is added to the tool.

For each candidate it records what the source returned for one domain: HTTP status,
seconds, how many names it named, and how many of those crt.sh did not - the last column
is the only one that matters, because a fallback that repeats the same log adds nothing
when crt.sh is the thing that is down.

Keyless is part of the measurement, not an assumption: the user's rule is that every
tool works with no signup, no login and no key.

    python3 bench/source_candidates.py --domain huntington.com
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

UA = "dangle/1.0 (+https://github.com/Samrudh2006/dangle)"

CANDIDATES = [
    ("otx", "https://otx.alienvault.com/api/v1/indicators/domain/{d}/passive_dns"),
    ("rapiddns", "https://rapiddns.io/subdomain/{d}?full=1"),
    ("anubis", "https://jldc.me/anubis/subdomains/{d}"),
    ("urlscan", "https://urlscan.io/api/v1/search/?q=domain%3A{d}&size=10000"),
    ("hackertarget", "https://api.hackertarget.com/hostsearch/?q={d}"),
    ("bufferover", "https://dns.bufferover.run/dns?q=.{d}"),
]


def names_in(text: str, domain: str) -> set:
    """Every name under the domain that appears anywhere in the response."""
    pattern = re.compile(r"\b((?:[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9])?\.)+%s)\b"
                         % re.escape(domain), re.IGNORECASE)
    return {m.group(1).lower().rstrip(".") for m in pattern.finditer(text)}


def probe(domain: str, name: str, template: str, timeout: float) -> dict:
    url = template.format(d=urllib.parse.quote(domain))
    started = time.time()
    row = {"source": name, "url": url, "keyless": True, "ok": False, "status": None,
           "seconds": None, "names": 0, "error": None, "sample": []}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            row["status"] = resp.status
    except urllib.error.HTTPError as exc:
        row["status"] = exc.code
        row["error"] = "http_%s" % exc.code
        row["seconds"] = round(time.time() - started, 1)
        return row
    except Exception as exc:
        row["error"] = "%s: %s" % (type(exc).__name__, exc)
        row["seconds"] = round(time.time() - started, 1)
        return row
    row["seconds"] = round(time.time() - started, 1)
    found = names_in(body, domain)
    row["ok"] = bool(found)
    row["names"] = len(found)
    row["found"] = sorted(found)
    row["sample"] = sorted(found)[:5]
    if not found:
        row["error"] = "no names in the response"
    return row


def measure(domain: str, timeout: float) -> dict:
    from dangle import enumerate as enum_mod
    baseline = enum_mod.from_crtsh(domain, timeout=45.0)
    base_names = set(baseline["names"])
    with ThreadPoolExecutor(max_workers=len(CANDIDATES)) as pool:
        rows = list(pool.map(lambda c: probe(domain, c[0], c[1], timeout), CANDIDATES))
    for row in rows:
        found = set(row.pop("found", []))
        # The column that decides a fallback: names this source has that crt.sh did not.
        # A source that repeats the same log adds nothing when crt.sh is the thing down.
        row["not_in_crtsh"] = len(found - base_names)
        row["overlap_with_crtsh"] = len(found & base_names)
        row["crtsh_names"] = len(base_names)
    return {"domain": domain,
            "crtsh": {"ok": baseline["ok"], "status": baseline.get("status"),
                      "error": baseline.get("error"), "names": len(base_names)},
            "candidates": rows}


def report(block: dict) -> None:
    print("%s: crt.sh %d names (ok=%s, %s)" % (block["domain"], block["crtsh"]["names"],
                                               block["crtsh"]["ok"],
                                               block["crtsh"]["error"] or block["crtsh"]["status"]))
    print("  %-12s %-6s %-6s %6s %6s %10s  %s" % ("source", "status", "ok", "names", "secs",
                                                  "new-vs-crt", "error"))
    for row in block["candidates"]:
        print("  %-12s %-6s %-6s %6d %6s %10d  %s" % (row["source"], row["status"], row["ok"],
                                                      row["names"], row["seconds"],
                                                      row["not_in_crtsh"], row["error"] or ""))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default="huntington.com")
    ap.add_argument("--also", default="",
                    help="a second domain, measured and recorded beside the first, so one "
                         "domain's numbers are not read as a rule")
    ap.add_argument("--timeout", type=float, default=25.0)
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "source-candidates.json"))
    args = ap.parse_args(argv)

    started = time.time()
    blocks = [measure(d, args.timeout) for d in [args.domain] + ([args.also] if args.also else [])]
    doc = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "keyless": True,
           "note": "keyless candidates only: no signup, no login, no key. new-vs-crt is the "
                   "column that decides a fallback.",
           "domains": blocks,
           "seconds": round(time.time() - started, 1)}
    atomic_io.write_json(args.out, doc, indent=1)
    for block in blocks:
        report(block)
    return 0


if __name__ == "__main__":
    sys.exit(main())
