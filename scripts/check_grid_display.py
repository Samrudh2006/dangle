#!/usr/bin/env python3
"""Every element that is meant to lay its children side by side must actually do it at 1440.

A stylesheet can force a grid to display:block outside any media query. The page then has no
columns at all, every column measure returns zero for the honest reason that there are no
columns to measure, and it looks fine on a phone - which is why the fault survives. It was found
on another project in this set, on its desktop layout, after every other measure had passed.

So this asks the layout itself. At 1440 it reads the computed display of every element whose
class says grid, row, colstack or shead, and refuses any that computes to block while holding
more than one element child - the signature of a row that has become a stack.

    python3 scripts/check_grid_display.py
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../bench")
try:
    from console_inputs import Browser, free_port  # noqa: E402
except ModuleNotFoundError as exc:
    # A guard that cannot run its measurement must say so rather than pass. The CI guards job
    # installs websocket-client; a laptop without it gets this line and the reason.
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

# What each named container must compute to at each width, so the page's own responsive intent is
# asserted rather than inferred. The hero is a two-column grid on a desktop and one column below
# 901px; a rule that flattens the desktop layout, or one that leaves the phone stacked layout out,
# fails here at the width where it happened.
EXPECTED = {1440: {".hero": "grid", ".stats": "flex"}, 390: {".hero": "grid", ".stats": "flex"}}
# The design standard: twelve resolved tracks at 1440 collapsing to one at 390, read from the
# computed grid-template-columns rather than from the stylesheet - a rule that says repeat(12, ...)
# inside a media query nobody reaches computes to one track, and the stylesheet still looks right.
TRACKS = {1440: (".hero", 12), 390: (".hero", 1)}

# A floated figure narrows every row beside it. On 29 December the mechanisms chart floated right
# and squeezed its rows to about 105px of text with a hole either side, and no column measure could
# see it because every box was the size the grid said. So the measure is the row's text width.
MIN_ROW_TEXT = {1440: ("#mechanisms .mech li div", 400)}

JS = """(() => {
  const wanted = /grid|row|colstack|shead|btns/;
  const flat = [];
  let seen = 0, grids = 0;
  document.querySelectorAll('*').forEach(el => {
    const cs = getComputedStyle(el);
    if (cs.display === 'grid' || cs.display === 'inline-grid') grids += 1;
    const cls = (el.className || '').toString();
    if (!wanted.test(cls)) return;
    if (el.children.length < 2) return;
    seen += 1;
    if (cs.display === 'block') flat.push({cls: cls.slice(0, 30), children: el.children.length});
  });
  return {rows_checked: seen, grids, flat};
})()"""


def instrument_available() -> bool:
    """Whether the browser this guard measures with is on the box at all."""
    return shutil.which(os.environ.get("CHROME", "google-chrome")) is not None


def measure(url, width, height, js, settle, prepare=None, attempts=2):
    """(value, None) or (None, why the page was never read).

    Two attempts, because a socket that drops once is a flaky instrument and one that
    drops twice is a result. The failure carries the exception, the attempt and the
    elapsed seconds, so a hang cannot be written down as a layout verdict.
    """
    last = ""
    for attempt in range(1, attempts + 1):
        started = time.time()
        b = None
        try:
            b = Browser(width, height)
            if prepare is not None:
                prepare(b)
            b.goto(url)
            time.sleep(settle)
            return b.evaluate(js), None
        except Exception as exc:  # noqa: BLE001 - any failure here is a verdict, not a crash
            last = ("%s: %s (attempt %d, %.0fs)"
                    % (type(exc).__name__, str(exc).replace("\n", " ")[:160],
                       attempt, time.time() - started))
        finally:
            if b is not None:
                try:
                    b.close()
                except Exception:  # noqa: BLE001 - a close that throws is not a measurement
                    pass
    return None, last


def layout_problems(out) -> list:
    """What is wrong with the 1440 measurement, in sentences.

    A function rather than a block inside main(), so a case can hand it a flattened grid without
    driving a browser: the decision is what has to be proved, and the browser is only how the numbers
    arrive. Measured 2027-01-01 - this was three inline branches and the only way to reach them was
    a broken page in a real browser, which is why the guard had no case.
    """
    out = out or {}
    rows, grids, flat = out.get("rows_checked", 0), out.get("grids", 0), out.get("flat", [])
    problems = []
    if grids == 0:
        problems.append("no element computes to grid at 1440; the desktop layout is a single column")
    if rows == 0:
        problems.append("no grid or row container was found to check; this guard examined nothing")
    for f in flat:
        problems.append(".%s computes to display:block with %d children at 1440"
                        % (f["cls"], f["children"]))
    return problems


def track_problems(got: dict, width: int) -> list:
    """What is wrong with the track count at one width, in sentences.

    Pure, so a case can hand it nine tracks at 1440 without driving a browser: the decision is what has
    to be proved, and the browser is only how the number arrives.
    """
    selector, want = TRACKS[width]
    # The measurement keys the columns apart from the display value: reading got[selector] here compared
    # the number of tracks against the word "grid", which is a check that cannot fail for the reason it
    # was written for.
    value = (got or {}).get("tracks:" + selector)
    if value is None:
        return ["%s was not found at %d, so the track count was not measured" % (selector, width)]
    tracks = [t for t in str(value).split() if t]
    if len(tracks) != want:
        return ["%s resolves to %d track(s) at %d and the standard says %d (%r)"
                % (selector, len(tracks), width, want, value)]
    return []


def could_not_check(port, why) -> int:
    # 3, not 1. The two lines below say it in words - this is not a layout verdict, nothing about the
    # layout was measured - and the exit code said the opposite: a failure. A guard that reports a
    # failure for a page it never read is a red gate for a flaky socket, which is how people learn to
    # ignore red. The fleet's code for "cannot decide" is 3, and the sweep bins it as unexercised.
    print("  COULD NOT CHECK the browser never read the page on port %d: %s" % (port, why))
    print("  COULD NOT CHECK this is not a layout verdict - nothing about the layout was measured")
    return 3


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
    if not instrument_available():
        print("UNEXERCISED no %s on this box, so the layout was not measured - install it to "
              "exercise this guard" % os.environ.get("CHROME", "google-chrome"))
        srv.terminate()
        return 77
    url = "http://127.0.0.1:%d/index.html" % port
    out, why = measure(url, 1440, 1000, JS, 2.0)
    if why:
        srv.terminate()
        return could_not_check(port, why)
    out = out or {}
    # Unpacked here as well as inside layout_problems: the ok line reports what was counted, and a
    # report of a count the function no longer returns is how the NameError above got in.
    rows, grids = out.get("rows_checked", 0), out.get("grids", 0)
    problems = layout_problems(out)
    if problems:
        for p in problems:
            print("  FAIL " + p)
        srv.terminate()
        return 1
    # The second half: the named containers compute what the page says they compute.
    problems = []
    for width, wanted in EXPECTED.items():
        def prepare(b, width=width):
            if width < 600:
                b.send("Emulation.setDeviceMetricsOverride", width=width, height=900,
                       deviceScaleFactor=1, mobile=True)
        got, why = measure(url, width, 900, """(() => {
              const out = {};
              document.querySelectorAll('.hero, .stats').forEach(el => {
                const k = '.' + (el.classList.contains('hero') ? 'hero' : 'stats');
                out[k] = getComputedStyle(el).display;
                out['tracks:' + k] = getComputedStyle(el).gridTemplateColumns;
              });
              return out;
            })()""", 1.5, prepare=prepare)
        if why:
            srv.terminate()
            return could_not_check(port, why)
        got = got or {}
        for selector, want in wanted.items():
            if got.get(selector) != want:
                problems.append("%s computes %r at %d, the page says %r"
                                % (selector, got.get(selector), width, want))
        problems.extend(track_problems(got, width))
    for width, (selector, floor) in MIN_ROW_TEXT.items():
        got, why = measure(url, width, 900, """(() => {
              const el = document.querySelector(%r);
              return el ? Math.round(el.getBoundingClientRect().width) : null;
            })()""" % selector, 1.5)
        if why:
            srv.terminate()
            return could_not_check(port, why)
        if got is None:
            problems.append("%s was not found at %d, so this guard examined nothing" % (selector, width))
        elif got < floor:
            problems.append("%s is %dpx wide at %d, under the %dpx a row needs - something is floated "
                            "beside it" % (selector, got, width, floor))
    srv.terminate()
    if problems:
        for p in problems:
            print("  FAIL " + p)
        return 1
    print("ok   %d grid(s) and %d row container(s) laid out side by side at 1440, none flattened; "
          "the hero resolves to %d track(s) at 1440 and %d at 390, and the counters compute what they "
          "declare" % (grids, rows, TRACKS[1440][1], TRACKS[390][1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
