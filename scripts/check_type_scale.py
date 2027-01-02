#!/usr/bin/env python3
"""Every page's type scale: adjacent steps of at least 1.10x, and nothing below 12px.

On 2 January the console set text at 30, 16, 14, 13 and 12px and the landing page at nine sizes,
with 14, 13 and 12 inside 1.17x of each other. The hierarchy the sizes were meant to carry was not
there: a reader had to read the words to know which were captions. The fix is not to spread 12, 13
and 14 further apart but to stop having three of them.

The rule this guard holds is the two things that are actually true of a working scale - every
adjacent step is at least 1.10x, and no size is below 12px - and not a count of sizes. A guard that
asserts "seven sizes" fails the first time a page legitimately needs an eighth, and the next person
weakens it rather than thinking. The count is an outcome of the rule, not the rule.

It reads the rendered page, because a size that only exists in the stylesheet is a size nobody sees,
and it names the roles it found on the console, so a new element with an unassigned size arrives as
an unowned role rather than passing quietly.

    python3 scripts/check_type_scale.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../bench")
try:
    from console_inputs import Browser, free_port  # noqa: E402
except ModuleNotFoundError as exc:
    print("  COULD NOT CHECK this guard reads computed sizes off the built pages in headless Chrome "
          "and cannot import %r; install websocket-client to run it" % exc.name)
    print("  COULD NOT CHECK this is not a verdict - nothing was measured")
    sys.exit(3)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_grid_display import instrument_available, measure  # noqa: E402

PAGES = ("index.html", "console.html", "facts.html")
MIN_STEP = 1.10
MIN_PX = 12
# The console's roles, by the selector each one lives on. The brand is 16 mono 700 and is
# deliberately NOT a step in the scale: a wordmark is a mark, not a reading size, and folding it in
# would make a reader's hierarchy pay for a logo.
ROLES = {
    "headline": ("h1",),
    "prose": ("p.lede", ".limits li"),
    "mark": (".brand",),
    "reading": ("#out", "#in", "button"),
    "caption": (".status", ".back", ".hint", ".limits h2", "footer", ".term-bar"),
}

JS = """(() => {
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


def scale_problems(seen, roles=None) -> list:
    """What is wrong with one page's measured scale, in sentences.

    Pure, so a case can hand it the old nine-size landing scale or an 11.5px label without driving a
    browser: the decision is what has to be proved, and the browser is only how the numbers arrive.
    """
    seen = seen or []
    if not seen:
        return ["no text element was measured; this guard examined nothing"]
    problems = []
    sizes = sorted({s["size"] for s in seen}, reverse=True)
    small = [s for s in seen if s["size"] < MIN_PX]
    if small:
        named = ", ".join("%s at %gpx" % (s["key"], s["size"]) for s in small[:6])
        problems.append("%d text element(s) sit below the %gpx floor: %s"
                        % (len(small), MIN_PX, named))
    for hi, lo in zip(sizes, sizes[1:]):
        if lo <= 0:
            continue
        step = hi / lo
        if step < MIN_STEP:
            problems.append("%gpx to %gpx is %.3fx, under the %.2fx step that makes a size a step"
                            % (hi, lo, step, MIN_STEP))
    for role, selectors in (roles or {}).items():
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


def page_scale(seen) -> dict:
    """The sizes, the steps between them, and which roles sit at each size - the sentence a reader
    of the report needs, as data so the report cannot drift from the check."""
    by_size = {}
    for s in seen or []:
        by_size.setdefault(s["size"], []).append(s["key"])
    sizes = sorted(by_size, reverse=True)
    return {"sizes": sizes,
            "steps": [round(a / b, 3) for a, b in zip(sizes, sizes[1:]) if b > 0],
            "roles": {size: sorted(set(by_size[size])) for size in sizes}}


def main() -> int:
    if not instrument_available():
        print("  COULD NOT CHECK headless Chrome is not on this box, so the rendered sizes were not read")
        print("  COULD NOT CHECK this is not a verdict - nothing was measured")
        return 3
    port = free_port()
    server = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(port), "--directory", os.path.join(ROOT, "docs")],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    failures = 0
    unread = 0
    try:
        time.sleep(0.6)
        for page in PAGES:
            seen, why = measure("http://127.0.0.1:%d/%s" % (port, page), 1440, 900, JS, settle=1.2)
            if seen is None:
                print("  COULD NOT CHECK %s was never read: %s" % (page, why))
                unread += 1
                continue
            scale = page_scale(seen)
            print("  %s: %d text element(s), sizes %s, steps %s" % (
                page, len(seen), "/".join("%g" % s for s in scale["sizes"]),
                " / ".join("%.3f" % s for s in scale["steps"])))
            for size in scale["sizes"]:
                print("    %gpx  %s" % (size, ", ".join(scale["roles"][size][:5])))
            problems = scale_problems(seen, ROLES if page == "console.html" else None)
            for p in problems:
                print("  FAIL %s: %s" % (page, p))
            failures += 1 if problems else 0
    finally:
        server.terminate()
    if unread:
        print("  COULD NOT CHECK %d page(s) could not be read - that is not a pass" % unread)
        return 3
    if failures:
        return 1
    print("  ok: every page keeps adjacent steps at or above %.2fx and no text below %gpx"
          % (MIN_STEP, MIN_PX))
    return 0


if __name__ == "__main__":
    sys.exit(main())
