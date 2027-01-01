#!/usr/bin/env python3
"""Break the console's boot in the two ways the network can break it, and read what the page says.

The console runs the checker inside the browser: it fetches Pyodide from cdn.jsdelivr.net, then fetches
its own engine files from ./engine/ beside the page. Either fetch can fail - a proxy, a locked-down
network, an offline laptop, a half-deployed directory - and until 2026-12-29 both failures answered with
a developer's words: "the engine did not load: loadPyodide is not defined", then "the engine did not
load: Failed to fetch" over a TypeError stack. True, and no use to a visitor who did not write the page.

Each failure now names what did not arrive, says nothing was sent anywhere, and points at the command
line, which needs no download. This drives those failures rather than describing them.

A fourth stage - the ssl package - is not exercised here: the package comes with the runtime archive, and
blocking ssl-1.0.0.zip, openssl-1.1.1n.zip and files.pythonhosted.org together still boots to "engine
ready". The branch stays in the page and is recorded as never having been seen to run, rather than
counted as covered.

    python3 scripts/check_console_offline.py
"""
from __future__ import annotations

import functools
import http.server
import os
import shutil
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "bench"))

from console_inputs import Browser, free_port  # noqa: E402

# (label, url pattern to block, what the status must name, what it must NOT blame). The last field is
# the one that matters most: on 2026-12-29 the page blamed "the checker's own files" when it was
# Pyodide's own package index that had failed, which is a verdict answering a question the run never
# asked - the same fault this repository keeps finding, this time in its own error message.
SCENARIOS = (
    ("the browser runtime cannot be fetched", "*cdn.jsdelivr.net*", "cdn.jsdelivr.net", "checker's own files"),
    ("the runtime's own package index cannot be fetched", "*pyodide-lock*", "browser runtime", "checker's own files"),
    ("one of the checker's own files cannot be fetched", "*engine/engine.py*", "./engine/engine.py", "browser runtime"),
)


def examine(browser, url, pattern, named, not_named):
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
        "not_named": not_named,
    }


def scenario_failures(label, seen, named, not_named) -> list:
    """What one offline scenario got wrong, in sentences.

    A function rather than a block inside main(), so a case can hand it a console that left the run
    button enabled without driving a browser. Measured 2027-01-01 - these were six inline branches and
    the only way to reach them was a broken console in a real browser, which is why the guard had no
    case.
    """
    out = []
    if named not in seen["status"]:
        out.append("%s: the status does not name what failed: %r" % (label, seen["status"][:140]))
    if "Nothing was sent anywhere" not in seen["status"]:
        out.append("%s: the status does not say that nothing was sent: %r" % (label, seen["status"][:140]))
    if "pip install dangle" not in seen["status"]:
        out.append("%s: the status does not point at the command line: %r"
                   % (label, seen["status"][:140]))
    if not_named in seen["status"]:
        out.append("%s: the status blames something that did not fail (%r): %r"
                   % (label, not_named, seen["status"][:140]))
    if seen["disabled"] is not True:
        out.append("%s: the run button is still enabled with nothing behind it" % label)
    if not seen["out"]:
        out.append("%s: the output pane is empty, so nothing is left for a reader to send on" % label)
    return out


def instrument_available() -> bool:
    """Whether the browser this guard measures with is on the box at all.

    Without this the guard constructed a browser on a box that has none and died in a traceback:
    a red gate for a missing instrument, which reads exactly like a red gate for a broken console.
    """
    return shutil.which(os.environ.get("CHROME", "google-chrome")) is not None


def main() -> int:
    if not instrument_available():
        print("UNEXERCISED no %s on this box, so the console's offline behaviour was not driven - "
              "install it to exercise this guard" % os.environ.get("CHROME", "google-chrome"))
        return 77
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
        for label, pattern, named, not_named in SCENARIOS:
            seen = examine(b, url, pattern, named, not_named)
            checks += 5
            failures.extend(scenario_failures(label, seen, named, not_named))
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
