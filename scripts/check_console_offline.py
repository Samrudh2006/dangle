#!/usr/bin/env python3
"""Block the CDN the console's runtime comes from, and read what the page says.

The console runs the checker inside the browser, so it fetches Pyodide from cdn.jsdelivr.net on first
open. Behind a proxy, on a locked-down network, or offline, that fetch fails - and until 2026-12-29 the
page answered "the engine did not load: loadPyodide is not defined", which is true, and useless to a
visitor who did not write the page. The page now names the address that did not answer, says nothing was
sent, and points at the command line, which needs no download.

This drives the failure rather than describing it: the request is blocked in Chrome, the page is opened,
and the status text and the run button are read back.

    python3 scripts/check_console_offline.py
"""
from __future__ import annotations

import functools
import http.server
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "bench"))

from console_inputs import Browser, free_port  # noqa: E402


def main() -> int:
    port = free_port()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=os.path.join(ROOT, "docs"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    b = Browser()
    try:
        b.send("Network.enable")
        b.send("Network.setBlockedURLs", urls=["*cdn.jsdelivr.net*"])
        b.goto("http://127.0.0.1:%d/console.html" % port)
        status = ""
        for _ in range(40):
            status = (b.evaluate("document.getElementById('status').textContent") or "").strip()
            if status:
                break
            time.sleep(0.25)
        disabled = b.evaluate("document.getElementById('run').disabled")
        out = (b.evaluate("document.getElementById('out').textContent") or "").strip()
    finally:
        srv.shutdown()

    failures = []
    if "cdn.jsdelivr.net" not in status:
        failures.append("the status does not name the address that failed: %r" % status[:120])
    if "pip install dangle" not in status:
        failures.append("the status does not point at the command line: %r" % status[:120])
    if "Nothing was sent anywhere" not in status:
        failures.append("the status does not say that nothing was sent: %r" % status[:120])
    if disabled is not True:
        failures.append("the run button is still enabled with no runtime behind it")
    if "cdn.jsdelivr.net" not in out:
        failures.append("the output pane does not explain the fetch: %r" % out[:120])

    for line in failures:
        print("  FAIL " + line)
    if failures:
        print("%d of 5 offline-console expectations failed" % len(failures))
        return 1
    print("ok   with cdn.jsdelivr.net blocked, the console names the address, says nothing was sent, "
          "disables the run button and points at the command line")
    return 0


if __name__ == "__main__":
    sys.exit(main())
