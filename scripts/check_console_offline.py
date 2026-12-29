#!/usr/bin/env python3
"""Break the console's boot in the two ways the network can break it, and read what the page says.

The console runs the checker inside the browser: it fetches Pyodide from cdn.jsdelivr.net, then fetches
its own engine files from ./engine/ beside the page. Either fetch can fail - a proxy, a locked-down
network, an offline laptop, a half-deployed directory - and until 2026-12-29 both failures answered with
a developer's words: "the engine did not load: loadPyodide is not defined", then "the engine did not
load: Failed to fetch" over a TypeError stack. True, and no use to a visitor who did not write the page.

Each failure now names what did not arrive, says nothing was sent anywhere, and points at the command
line, which needs no download. This drives both failures rather than describing them.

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

SCENARIOS = (
    ("the browser runtime cannot be fetched", "*cdn.jsdelivr.net*", "cdn.jsdelivr.net"),
    ("one of the checker's own files cannot be fetched", "*engine/engine.py*", "./engine/engine.py"),
)


def examine(browser, url, pattern, named):
    browser.events = []
    browser.send("Network.setBlockedURLs", urls=[pattern])
    browser.goto(url)
    # Wait for the page to say it failed, not for the status line to say anything at all: the status
    # reads "loading the engine..." from the first frame, which is not a failure.
    status = ""
    for _ in range(80):
        if browser.evaluate("(document.getElementById('status').className || '').indexOf('failed') >= 0"):
            break
        time.sleep(0.25)
    status = (browser.evaluate("document.getElementById('status').textContent") or "").strip()
    return {
        "status": status,
        "out": (browser.evaluate("document.getElementById('out').textContent") or "").strip(),
        "disabled": browser.evaluate("document.getElementById('run').disabled"),
        "named": named,
    }


def main() -> int:
    port = free_port()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=os.path.join(ROOT, "docs"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    b = Browser()
    b.send("Network.enable")
    url = "http://127.0.0.1:%d/console.html" % port
    failures = []
    checks = 0
    try:
        for label, pattern, named in SCENARIOS:
            seen = examine(b, url, pattern, named)
            checks += 5
            if named not in seen["status"]:
                failures.append("%s: the status does not name what failed: %r" % (label, seen["status"][:140]))
            if "Nothing was sent anywhere" not in seen["status"]:
                failures.append("%s: the status does not say that nothing was sent: %r"
                                % (label, seen["status"][:140]))
            if "pip install dangle" not in seen["status"]:
                failures.append("%s: the status does not point at the command line: %r"
                                % (label, seen["status"][:140]))
            if seen["disabled"] is not True:
                failures.append("%s: the run button is still enabled with nothing behind it" % label)
            if "download" not in seen["out"]:
                failures.append("%s: the output pane does not explain the fetch or point at the command "
                                "line: %r" % (label, seen["out"][:140]))
    finally:
        srv.shutdown()

    for line in failures:
        print("  FAIL " + line)
    if failures:
        print("%d of %d offline-console expectation(s) failed across %d scenario(s)"
              % (len(failures), checks, len(SCENARIOS)))
        return 1
    print("ok   %d boot failure scenario(s) driven with the network blocked (%s): each names what did not "
          "arrive, says nothing was sent, disables the run button and points at the command line"
          % (len(SCENARIOS), ", ".join(s[0] for s in SCENARIOS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
