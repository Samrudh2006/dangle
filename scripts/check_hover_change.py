#!/usr/bin/env python3
"""A control that changes nothing on hover is a control a reader cannot tell is alive.

The eight-item standard scores "micro" from computed styles: put a real pointer on the control, read
the properties that can carry a change, and require the value to move. On 2027-01-01 this page failed
it - "Use now" computed to exactly the same styles at rest and under the pointer, because the only
hover rule was `.btn:hover{text-decoration:none}`. That is the same fault as a declared transition that
moves nothing: the stylesheet had a hover rule, and nothing a reader could see changed.

What this measures, for each control the page shows:
  hover   the pointer is moved to a neutral point, the computed properties are read, the pointer is
          moved onto the control, and the same properties are read again. A control passes when at
          least one of them differs, and the difference is printed as before -> after.
  focus   the same question for a keyboard reader, who never gets a hover: Tab until the control has
          focus, and require its computed properties to differ from the ones read while it was not
          focused.

    python3 scripts/check_hover_change.py
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../bench")
try:
    from console_inputs import Browser, free_port  # noqa: E402
except ModuleNotFoundError as exc:
    # 3, not 0. This guard's whole question is what the built page computes in a browser; without the
    # client it cannot open one, so it measured nothing. Exit 0 with a "skip" line is invisible to
    # anything that reads exit codes, and the sweep bins 3 as cannot-decide and names it. Measured
    # 2027-01-01, on a box where the import was made to fail: the guard exited 0 and reported green.
    print("  COULD NOT CHECK this guard drives the built page in headless Chrome and cannot import %r; "
          "install websocket-client to run it" % exc.name)
    print("  COULD NOT CHECK this is not a verdict - nothing was measured")
    sys.exit(3)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")

# The controls the page shows a reader: the primary action, a secondary one, and the nav.
TARGETS = [("a.btn", "Use now"), ("a.btn.alt", "See the measurement"), ("nav a", "The rule")]

# Every property that can carry a visible change. Reading one of them and calling the control static
# is how an instrument produces a false ABSENT: a bar that carries progress in width scores as unmoved
# to a reader that only reads transform, and the same rule applies here.
PROPS = ["background-color", "color", "border-top-color", "border-bottom-color", "box-shadow",
         "outline-color", "outline-width", "transform", "opacity", "text-decoration-line",
         "letter-spacing"]


def snapshot_js(sel: str) -> str:
    return ("(() => { const el = document.querySelector(%s); if (!el) return null;"
            " const cs = getComputedStyle(el); const out = {};"
            " for (const p of %s) out[p] = cs.getPropertyValue(p);"
            " const r = el.getBoundingClientRect();"
            " return {styles: out, x: r.left + r.width / 2, y: r.top + r.height / 2,"
            " visible: r.width > 0 && r.height > 0}; })()" % (json.dumps(sel), json.dumps(PROPS)))


def changed(before: dict, after: dict) -> dict:
    """The properties whose computed value differs, as {property: (before, after)}."""
    return {k: (before.get(k), after.get(k)) for k in sorted(set(before) | set(after))
            if before.get(k) != after.get(k)}


def hover_problems(rows: list) -> list:
    """What is wrong with the measurements, in sentences.

    Pure, so a case can hand it a control that did not move without driving a browser: the decision is
    what has to be proved, and the browser is only how the numbers arrive.
    """
    problems = []
    if not rows:
        problems.append("no control was measured; this guard examined nothing")
    for row in rows:
        name = row.get("name")
        if row.get("state") != "measured":
            problems.append("%s could not be measured: %s"
                            % (name, row.get("why", "no reason given")))
            continue
        if not row.get("changed"):
            problems.append("%s computes the same %d properties at rest and %s - a reader sees no "
                            "change" % (name, len(row.get("compared") or []), row.get("kind", "hover")))
    return problems


def hover_rows(b, url):
    """One row per control: what moved on hover, and what moved on focus."""
    rows = []
    for sel, name in TARGETS:
        label = "%s (%s)" % (name, sel)
        at_rest = b.evaluate(snapshot_js(sel))
        if not at_rest or not at_rest.get("visible"):
            rows.append({"name": label, "state": "missing",
                         "why": "the control is not on the page or has no box"})
            continue
        b.send("Input.dispatchMouseEvent", type="mouseMoved", x=2, y=2, button="none", buttons=0)
        time.sleep(0.25)
        rest = b.evaluate(snapshot_js(sel))["styles"]
        b.send("Input.dispatchMouseEvent", type="mouseMoved",
               x=at_rest["x"], y=at_rest["y"], button="none", buttons=0)
        time.sleep(0.45)
        hovered = b.evaluate(snapshot_js(sel))["styles"]
        rows.append({"name": label, "state": "measured", "kind": "hover",
                     "changed": changed(rest, hovered), "compared": PROPS})
        # A keyboard reader never gets a hover, so focus carries the same question.
        b.send("Input.dispatchMouseEvent", type="mouseMoved", x=2, y=2, button="none", buttons=0)
        b.evaluate("(() => { document.activeElement && document.activeElement.blur(); return true; })()")
        time.sleep(0.2)
        unfocused = b.evaluate(snapshot_js(sel))["styles"]
        focused = None
        for _ in range(40):
            b.send("Input.dispatchKeyEvent", type="rawKeyDown", key="Tab", code="Tab",
                   windowsVirtualKeyCode=9, nativeVirtualKeyCode=9)
            b.send("Input.dispatchKeyEvent", type="keyUp", key="Tab", code="Tab",
                   windowsVirtualKeyCode=9, nativeVirtualKeyCode=9)
            time.sleep(0.05)
            hit = b.evaluate("(() => { const a = document.activeElement;"
                             " return a ? (a.matches(%s) ? 'hit' : 'other') : 'none'; })()"
                             % json.dumps(sel))
            if hit == "hit":
                time.sleep(0.3)
                focused = b.evaluate(snapshot_js(sel))["styles"]
                break
        if focused is None:
            rows.append({"name": label, "state": "missing",
                         "why": "Tab never reached the control within 40 presses"})
            continue
        rows.append({"name": label, "state": "measured", "kind": "focus",
                     "changed": changed(unfocused, focused), "compared": PROPS})
    return rows


def main() -> int:
    port = free_port()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1",
                            "--directory", DOCS], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.3)
            break
        except OSError:
            time.sleep(0.1)
    url = "http://127.0.0.1:%d/index.html" % port
    rows, why_not, b = [], "", None
    try:
        b = Browser(1440, 900)
        b.goto(url)
        time.sleep(1.5)
        rows = hover_rows(b, url)
    except Exception as exc:  # noqa: BLE001 - any failure here is a verdict, not a crash
        why_not = "%s: %s" % (type(exc).__name__, str(exc).replace("\n", " ")[:160])
    finally:
        if b is not None:
            try:
                b.close()
            except Exception:  # noqa: BLE001
                pass
        srv.terminate()
        try:
            srv.wait(timeout=10)
        except Exception:  # noqa: BLE001
            srv.kill()

    if why_not:
        print("  COULD NOT CHECK the browser never read the page on port %d: %s" % (port, why_not))
        print("  COULD NOT CHECK this is not a hover verdict - nothing was measured")
        return 3
    problems = hover_problems(rows)
    moved = [r for r in rows if r.get("changed")]
    print("%d measurement(s) over %d control(s): %d moved"
          % (len(rows), len({r["name"] for r in rows}), len(moved)))
    for row in rows:
        for prop, (before, after) in sorted((row.get("changed") or {}).items()):
            print("    %-34s %-6s %s: %s -> %s" % (row["name"], row.get("kind"), prop, before, after))
    for problem in problems:
        print("  FAIL " + problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
