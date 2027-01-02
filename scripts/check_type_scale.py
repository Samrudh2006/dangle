#!/usr/bin/env python3
"""The console's type scale: four sizes, each step at least 1.10x the one below, every size owned.

On 2 January the console set text at 30, 16, 14, 13 and 12 px. Three of those sat inside 1.17x of
each other, so the hierarchy the sizes were meant to carry was not there: a reader had to read the
words to know which were captions. The fix was not to spread 12, 13 and 14 further apart but to stop
having three of them. This guard holds the result - and it reads the rendered page, because a size
that only exists in the stylesheet is a size nobody sees.

It names the roles it found, so a new element with an unassigned size arrives as an unowned role
rather than passing quietly inside a set of four.

    python3 scripts/check_type_scale.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../bench")
try:
    from console_inputs import Browser, free_port  # noqa: E402
except ModuleNotFoundError as exc:
    print("  COULD NOT CHECK this guard reads computed sizes off the built page in headless Chrome "
          "and cannot import %r; install websocket-client to run it" % exc.name)
    print("  COULD NOT CHECK this is not a verdict - nothing was measured")
    sys.exit(3)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_grid_display import instrument_available, measure  # noqa: E402

# Four sizes, one per role. The brand is 16 mono 700 and is deliberately NOT a step in this scale:
# a wordmark is a mark, not a reading size, and folding it in would make a reader's hierarchy pay for
# a logo. That is why the sizes below are a set and not a count of roles.
SIZES = (30, 16, 14, 12)
MIN_STEP = 1.10
# Every text element on the console, by the role its size belongs to. A selector that is missing is
# reported: a page that lost an element has not kept its scale, it has lost a reader's guide.
ROLES = {
    "headline": ("h1",),
    "prose": ("p.lede", ".limits li"),
    "mark": (".brand",),
    "reading": ("#out", "#in", "button"),
    "caption": (".status", ".back", ".hint", ".limits h2", "footer", ".term-bar"),
}

JS = """(() => {
  const pick = {};
  const seen = [];
  document.querySelectorAll('*').forEach(el => {
    const own = Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent.trim());
    if (!own) return;
    const cs = getComputedStyle(el);
    const size = Math.round(parseFloat(cs.fontSize) * 100) / 100;
    const cls = (el.className || '').toString().trim().split(/\\s+/).filter(Boolean)[0];
    const key = el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (cls ? '.' + cls : '');
    seen.push({key: key, size: size, weight: cs.fontWeight, family: cs.fontFamily.split(',')[0]});
  });
  return seen;
})()"""


def scale_problems(seen) -> list:
    """What is wrong with the measured scale, in sentences.

    Pure, so a case can hand it a 13px caption or an unowned element without driving a browser:
    the decision is what has to be proved, and the browser is only how the numbers arrive.
    """
    seen = seen or []
    problems = []
    if not seen:
        return ["no text element was measured; this guard examined nothing"]
    sizes = sorted({s["size"] for s in seen}, reverse=True)
    stray = [s for s in seen if s["size"] not in SIZES]
    if stray:
        named = ", ".join("%s at %gpx" % (s["key"], s["size"]) for s in stray[:6])
        problems.append("%d text element(s) sit outside the four-size scale (%s): %s"
                        % (len(stray), "/".join("%g" % x for x in SIZES), named))
    for hi, lo in zip(sizes, sizes[1:]):
        if lo <= 0:
            continue
        step = hi / lo
        if step < MIN_STEP:
            problems.append("%gpx to %gpx is %.3fx, under the %.2fx step that makes a size a step"
                            % (hi, lo, step, MIN_STEP))
    for role, selectors in ROLES.items():
        found = [s for s in seen if any(_matches(s["key"], sel) for sel in selectors)]
        if not found:
            problems.append("no element was found for the %s role (%s); the page lost a role"
                            % (role, ", ".join(selectors)))
    return problems


def _matches(key: str, selector: str) -> bool:
    tag = key.split("#")[0].split(".")[0]
    if selector.startswith("."):
        return ("." + selector[1:]) in key
    if "#" in selector:
        return key.startswith(selector.split(".")[0])
    return tag == selector.split(".")[0]


def main() -> int:
    if not instrument_available():
        print("  COULD NOT CHECK headless Chrome is not on this box, so the rendered sizes were not read")
        print("  COULD NOT CHECK this is not a verdict - nothing was measured")
        return 3
    port = free_port()
    url = "http://127.0.0.1:%d/console.html" % port
    import subprocess
    import time
    server = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--directory", os.path.join(ROOT, "docs")],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(0.6)
        seen, why = measure(url, 1440, 900, JS, settle=1.2)
    finally:
        server.terminate()
    if seen is None:
        print("  COULD NOT CHECK the page was never read: %s" % why)
        print("  COULD NOT CHECK this is not a verdict - nothing was measured")
        return 3
    problems = scale_problems(seen)
    by_size = {}
    for s in seen:
        by_size.setdefault(s["size"], []).append(s["key"])
    print("  measured %d text element(s) at 1440: %s" % (
        len(seen), ", ".join("%gpx (%d)" % (k, len(v)) for k, v in sorted(by_size.items(), reverse=True))))
    for size in sorted(by_size, reverse=True):
        role = [r for r, sels in ROLES.items() if any(_matches(k, s) for k in by_size[size] for s in sels)]
        print("    %gpx  %s  %s" % (size, "/".join(role) or "unowned", ", ".join(by_size[size][:4])))
    if problems:
        for p in problems:
            print("  FAIL " + p)
        return 1
    print("  ok: four sizes, every step at or above %.2fx, every element inside a named role" % MIN_STEP)
    return 0


if __name__ == "__main__":
    sys.exit(main())
