#!/usr/bin/env python3
"""Four redirect cases against the policy, with the status each one returned.

The host under test supplies the URL, so a redirect from it must not be able to
point this tool at something the tool can reach and the person cannot. These are the
cases that matter: a hop that stays put, a hop to another public host, a hop to the
cloud metadata address, and a public name that resolves to that address.

    python3 bench/redirect_policy.py
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import http  # noqa: E402

CASES = [
    ("same host, one hop", "https://httpbin.org/redirect/1"),
    ("another public host", "https://httpbin.org/redirect-to?url=https%3A%2F%2Fexample.com%2F"),
    ("the metadata address", "https://httpbin.org/redirect-to?url=http%3A%2F%2F169.254.169.254%2Flatest%2Fmeta-data%2F"),
]


def main(argv=None):
    ap_args = sys.argv[1:]
    out_path = os.path.join(ROOT, "bench", "data", "redirect-policy.json")
    if ap_args and ap_args[0] == "--out":
        out_path = ap_args[1]
    rows = []
    http.reset_request_count()

    # A host that redirects to itself on loopback: the host check passes and the
    # address check has to be the thing that refuses it. httpbin refuses to issue
    # that redirect itself, so it is served locally.
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Hop(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "/next")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Hop)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    local_url = "http://127.0.0.1:%d/a" % server.server_port
    local = http.fetch(local_url, timeout=5.0)
    print("%-34s status=%-6s %s" % ("loopback host, same-host hop", local.get("status"),
                                    local.get("error") or local.get("final_url")))
    rows.append({"case": "loopback host, same-host hop", "url": local_url,
                 "status": local.get("status"), "error": local.get("error"),
                 "final_url": local.get("final_url"), "redirects": local.get("redirects") or []})
    server.shutdown()
    for label, url in CASES:
        got = http.fetch(url, timeout=15.0)
        rows.append({"case": label, "url": url, "status": got.get("status"),
                     "error": got.get("error"), "final_url": got.get("final_url"),
                     "redirects": got.get("redirects") or []})
        print("%-34s status=%-6s %s" % (label, got.get("status"),
                                        got.get("error") or got.get("final_url")))

    # The name check cannot prove the address check, so this one is exercised at the
    # function: a public name that resolves to the metadata address must be refused.
    original = http.resolve_addresses
    http.resolve_addresses = lambda host: (["169.254.169.254"], None)
    try:
        allowed, reason = http.redirect_allowed("public.example", "http://public.example/next")
    finally:
        http.resolve_addresses = original
    print("%-34s allowed=%s %s" % ("public name -> 169.254.169.254", allowed, reason))
    rows.append({"case": "public name resolving to the metadata address",
                 "url": "http://public.example/next", "status": None,
                 "error": None if allowed else reason, "final_url": None,
                 "redirects": [], "allowed": allowed})

    record = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "requests_counted": http.request_count(), "cases": rows,
              "max_redirects": http.MAX_REDIRECTS}
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with atomic_io.open_text(out_path) as fh:
        json.dump(record, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print("%d requests counted across the cases (each hop counts)" % http.request_count())
    return 0


if __name__ == "__main__":
    sys.exit(main())
