#!/usr/bin/env python3
"""Can a page be fetched through the resolver the tool trusts, instead of the machine's?

D-30 recorded that the HTTP layer resolves through the machine's resolver, so a name that resolves over
DoH and not on this machine is a page nobody fetched. D-31's re-take found 4 rows reading that way.
This is the mechanism, measured before it is wired into the tool: resolve with the tool's own DNS over
HTTPS, connect to the address it gave, and keep the name in SNI and in the Host header so the
certificate is still checked against the name.

    python3 bench/fetch_via_doh.py
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import socket
import ssl
import sys
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import dns  # noqa: E402

OUT = os.path.join(ROOT, "bench", "data", "fetch-via-doh.json")
UA = "dangle/1.0 (+https://github.com/Samrudh2006/dangle)"
TIMEOUT = 15.0


class PinnedConnection(http.client.HTTPSConnection):
    """A TLS connection to one address, with the name kept for SNI and for the certificate check."""

    def __init__(self, host: str, address: str, **kw):
        super().__init__(host, **kw)
        self._address = address

    def connect(self):
        sock = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def fetch(host: str, address: str, path: str = "/"):
    ctx = ssl.create_default_context()
    conn = PinnedConnection(host, address, timeout=TIMEOUT, context=ctx)
    try:
        conn.request("GET", path, headers={"User-Agent": UA, "Host": host, "Accept": "*/*"})
        resp = conn.getresponse()
        body = resp.read(200000)
        return {"status": resp.status, "location": resp.getheader("Location"),
                "server": resp.getheader("Server"), "body_sha256": hashlib.sha256(body).hexdigest(),
                "body_bytes": len(body), "error": None}
    except Exception as exc:
        return {"status": None, "error": "%s: %s" % (type(exc).__name__, str(exc)[:120])}
    finally:
        conn.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    retake = json.load(open(os.path.join(ROOT, "bench", "data", "negative-retake.json")))
    hosts = [row["host"] for row in retake.get("changed") or []
             if "machine's own resolver" in (row.get("reason") or "")]
    rows = []
    for host in hosts:
        resolved = dns.query(host, 1)
        addresses = [r["data"] for r in resolved.get("records") or []]
        row = {"host": host, "doh_status": resolved.get("status"), "doh_addresses": addresses[:4]}
        if addresses:
            row["pinned"] = fetch(host, addresses[0])
        # The same question a moment later: these names have flapped all day, so a single answer is
        # not a fact about the name.
        time.sleep(2.0)
        dns._CACHE.clear()
        again = dns.query(host, 1)
        row["doh_again"] = {"status": again.get("status"),
                            "addresses": [r["data"] for r in (again.get("records") or [])][:4]}
        rows.append(row)
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "can the page be fetched through the resolver the tool trusts, when the machine's "
                    "own resolver cannot answer for the name",
        "note": ("the connection goes to the address DoH gave and the name is kept in SNI and Host, so "
                 "the certificate is still checked against the name. Redirects are not followed here: "
                 "the question is whether the page can be reached at all."),
        "rows": rows,
        "reached": sum(1 for row in rows if (row.get("pinned") or {}).get("status")),
        "certificate_failures": sum(1 for row in rows
                                    if "CERTIFICATE_VERIFY_FAILED" in ((row.get("pinned") or {}).get("error") or "")),
        "no_address_on_the_second_ask": sum(1 for row in rows
                                            if not (row.get("doh_again") or {}).get("addresses")),
        "no_address_at_all": sum(1 for row in rows if not row.get("doh_addresses")),
        "row_count": len(rows),
    }
    atomic_io.write_json(args.out, doc, indent=1, sort_keys=True)
    for row in rows:
        pinned = row.get("pinned") or {}
        print("%-52s doh %s %s -> %s %s" % (row["host"], row["doh_status"], len(row["doh_addresses"]),
                                            pinned.get("status"), (pinned.get("error") or "")[:60]))
    print("%d of %d reached -> %s" % (doc["reached"], len(rows), os.path.relpath(args.out, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
