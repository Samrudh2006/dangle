#!/usr/bin/env python3
"""Drive the landing page's theme control and check what it actually does.

On 2026-12-29 the landing page shipped a dark palette, a stored-preference read in the head, and a
button wired in system.js to a container that did not exist: `.topbar .sys-wrap` matched nothing, the
handler returned before it built anything, and the palette was reachable only from devtools. Every
static check passed - the colours were in the file, the contrast numbers were measured, the code that
flips them was there. None of them could see that no person could click it.

So this loads the page in headless Chrome and asks the browser, not the source: does the control exist,
does the operating system's preference reach the page when nothing is stored, does a click write the
choice and move aria-pressed with it, and does a stored choice beat the system either way.

    python3 scripts/check_theme_control.py
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "bench"))

from console_inputs import Browser, free_port  # noqa: E402

STATE = """(()=>{var b=document.querySelector('.topbar .sys-theme');
return JSON.stringify({theme:document.documentElement.getAttribute('data-theme')||'none',btn:!!b,
pressed:b?b.getAttribute('aria-pressed'):null,label:b?b.getAttribute('aria-label'):null,
stored:localStorage.getItem('theme')})})()"""


def main() -> int:
    port = free_port()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                directory=os.path.join(ROOT, "docs"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/index.html" % port
    b = Browser()
    results = []

    def media(scheme):
        b.send("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": scheme}])

    def state():
        return json.loads(b.evaluate(STATE))

    def click():
        b.evaluate("document.querySelector('.topbar .sys-theme').click()")
        time.sleep(0.2)

    def check(name, ok, seen):
        results.append((name, ok, seen))

    try:
        b.evaluate("localStorage.clear()")
        media("dark")
        b.goto(url)
        s = state()
        check("OS dark with nothing stored shows dark", s["btn"] and s["theme"] == "dark"
              and s["pressed"] == "true", s)
        click()
        s = state()
        check("one click shows light, writes the choice, moves aria-pressed",
              s["theme"] == "none" and s["stored"] == "light" and s["pressed"] == "false"
              and "dark" in (s["label"] or ""), s)
        click()
        s = state()
        check("a second click shows dark again and rewrites the choice",
              s["theme"] == "dark" and s["stored"] == "dark" and s["pressed"] == "true", s)
        media("light")
        b.goto(url)
        s = state()
        check("a stored dark choice beats a light system", s["theme"] == "dark"
              and s["pressed"] == "true", s)
        click()
        media("dark")
        b.goto(url)
        s = state()
        check("a stored light choice beats a dark system", s["theme"] == "none"
              and s["pressed"] == "false", s)
    finally:
        srv.shutdown()

    failed = [r for r in results if not r[1]]
    for name, ok, seen in results:
        print("  %s %s  %s" % ("ok  " if ok else "FAIL", name, json.dumps(seen)))
    if failed:
        print("%d of %d theme behaviours failed; the control does not do what the page's palette needs"
              % (len(failed), len(results)))
        return 1
    print("ok   %d theme behaviour(s) driven in the browser: OS preference, stored choice, and the "
          "button moving aria-pressed in step" % len(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
