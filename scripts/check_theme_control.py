#!/usr/bin/env python3
"""Drive every page that declares the dark palette, and check what its control actually does.

Two faults this is here to catch, both of which shipped on 2026-12-29 and both invisible to every
static check: a palette with no control anyone can click (the landing page's button was built for a
container that did not exist), and a control that exists but ignores the system preference, so a
visitor on a dark desktop gets a dark landing page and a white privacy page. The colours were in the
files, the contrast numbers were measured, the code that flips them was there.

So this loads each page in headless Chrome and asks the browser, not the source. Every page carrying
`html[data-theme="dark"]` is examined, enumerated from the directory rather than listed, so a page
that gains the palette gains the check with it.

    python3 scripts/check_theme_control.py
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import shutil
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DOCS = os.path.join(ROOT, "docs")
sys.path.insert(0, os.path.join(ROOT, "bench"))

from console_inputs import Browser, free_port  # noqa: E402

STATE = """(()=>{var b=document.querySelector('.topbar .sys-theme');
return JSON.stringify({theme:document.documentElement.getAttribute('data-theme')||'none',btn:!!b,
pressed:b?b.getAttribute('aria-pressed'):null,label:b?b.getAttribute('aria-label'):null,
stored:localStorage.getItem('theme')})})()"""


def pages_with_palette():
    out = []
    for name in sorted(os.listdir(DOCS)):
        if not name.endswith(".html"):
            continue
        with open(os.path.join(DOCS, name), encoding="utf-8") as fh:
            if 'data-theme="dark"' in fh.read():
                out.append(name)
    return out


def instrument_available() -> bool:
    """Whether the browser this guard measures with is on the box at all.

    Without this the guard constructed a browser on a box that has none and died in a traceback:
    a red gate for a missing instrument, which reads exactly like a red gate for a theme control
    that ignores the system preference.
    """
    return shutil.which(os.environ.get("CHROME", "google-chrome")) is not None


def main() -> int:
    if not instrument_available():
        print("UNEXERCISED no %s on this box, so the theme controls were not driven - install it to "
              "exercise this guard" % os.environ.get("CHROME", "google-chrome"))
        return 77
    pages = pages_with_palette()
    if not pages:
        print("  FAIL no page declares the dark palette, so this examined nothing")
        return 1

    port = free_port()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=DOCS)
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    b = Browser()
    failures = []
    behaviours = 0

    def media(scheme):
        b.send("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": scheme}])

    def state():
        return json.loads(b.evaluate(STATE))

    try:
        for page in pages:
            url = "http://127.0.0.1:%d/%s" % (port, page)
            b.evaluate("localStorage.clear()")
            media("dark")
            b.goto(url)
            s = state()
            behaviours += 1
            if not (s["btn"] and s["theme"] == "dark" and s["pressed"] == "true"):
                failures.append((page, "OS dark with nothing stored shows dark", s))
            b.evaluate("document.querySelector('.topbar .sys-theme').click()")
            time.sleep(0.2)
            s = state()
            behaviours += 1
            if not (s["theme"] == "none" and s["stored"] == "light" and s["pressed"] == "false"
                    and "dark" in (s["label"] or "")):
                failures.append((page, "one click shows light, writes the choice, moves aria-pressed", s))
            b.evaluate("document.querySelector('.topbar .sys-theme').click()")
            time.sleep(0.2)
            s = state()
            behaviours += 1
            if not (s["theme"] == "dark" and s["stored"] == "dark" and s["pressed"] == "true"):
                failures.append((page, "a second click shows dark again and rewrites the choice", s))
            media("light")
            b.goto(url)
            s = state()
            behaviours += 1
            if not (s["theme"] == "dark" and s["pressed"] == "true"):
                failures.append((page, "a stored dark choice beats a light system", s))
            b.evaluate("document.querySelector('.topbar .sys-theme').click()")
            time.sleep(0.2)
            media("dark")
            b.goto(url)
            s = state()
            behaviours += 1
            if not (s["theme"] == "none" and s["pressed"] == "false"):
                failures.append((page, "a stored light choice beats a dark system", s))
    finally:
        srv.shutdown()
        # The browser too. It was never closed, so its socket was collected by whichever test ran
        # next: a case that starts a browser and leaves it open turns a clean test into a
        # ResourceWarning on stderr, which is how test_quiet_stays_quiet failed on 2027-01-01 while
        # passing on its own. Measured from the case in tests/test_browser_guard_cases.py.
        try:
            b.close()
        except Exception:  # noqa: BLE001 - a close that throws is not a measurement
            pass

    for page, what, seen in failures:
        print("  FAIL %s: %s  %s" % (page, what, json.dumps(seen)))
    if failures:
        print("%d of %d theme behaviour(s) failed across %d page(s)"
              % (len(failures), behaviours, len(pages)))
        return 1
    print("ok   %d theme behaviour(s) driven in the browser across %d page(s) with the dark palette: %s"
          % (behaviours, len(pages), ", ".join(pages)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
