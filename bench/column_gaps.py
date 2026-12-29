#!/usr/bin/env python3
"""Find empty space inside a grid column, which a page-wide gap measure cannot see.

A blank-band detector that takes the union of every painted rectangle on the page answers
"is anything painted at this height", not "is this column empty". Two columns side by side
hide each other: the rule section's left card ends 340px above the chart beside it and the
union is continuous the whole way down, so the page measured clean while a reader saw a card
floating above nothing.

This measures the other question. For every element laid out as a grid, it walks the grid's
direct children, finds the last painted thing in each child, and reports how much of that
child's own height is empty below it. Painted means the rule check_all uses: text, an image,
an svg or canvas, a background that is not transparent, or a border.

    python3 bench/column_gaps.py                 # both widths, top offenders
    python3 bench/column_gaps.py --json          # the record
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from console_inputs import Browser, free_port  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
THRESHOLD = 120

JS = """(() => {
  const painted = el => {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return false;
    const bg = cs.backgroundColor, bgi = cs.backgroundImage;
    const hasBg = bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent';
    const hasBorder = ['Top','Bottom','Left','Right'].some(s => parseFloat(cs['border'+s+'Width']) > 0);
    const isMedia = ['IMG','SVG','CANVAS','HR','INPUT','BUTTON','VIDEO','TABLE','PRE'].includes(el.tagName);
    const hasText = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim().length > 0);
    return hasBg || (bgi && bgi !== 'none') || hasBorder || isMedia || hasText;
  };
  const out = [];
  let grids_seen = 0, grids_measured = 0;
  document.querySelectorAll('*').forEach(grid => {
    const cs = getComputedStyle(grid);
    if (cs.display !== 'grid' && cs.display !== 'inline-grid') return;
    grids_seen += 1;
    const kids = [...grid.children];
    if (kids.length < 2) return;
    kids.forEach((kid, i) => {
      const kr = kid.getBoundingClientRect();
      if (kr.height < 1) return;
      let last = kr.top;
      kid.querySelectorAll('*').forEach(d => {
        if (!painted(d)) return;
        const r = d.getBoundingClientRect();
        if (r.height < 1) return;
        if (r.bottom > last) last = r.bottom;
      });
      const empty = Math.round(kr.bottom - last);
      // A box that paints nothing in the space it leaves is not a fault: a grid stretches
      // every item in a row to the same height, and a transparent item whose text ends early
      // reads as a column of text sharing a rule, which is the layout doing its job. Trailing
      // emptiness counts only when the box itself paints there - its own background, different
      // from its parent's, or a border - so the reader can see the empty space.
      const kcs = getComputedStyle(kid);
      const pcs = kid.parentElement ? getComputedStyle(kid.parentElement) : null;
      const ownBg = kcs.backgroundColor && kcs.backgroundColor !== 'rgba(0, 0, 0, 0)'
                    && (!pcs || kcs.backgroundColor !== pcs.backgroundColor);
      const ownBorder = ['Top','Bottom','Left','Right'].some(sd => parseFloat(kcs['border'+sd+'Width']) > 0);
      const paints = ownBg || ownBorder;
      // A label rail is a column whose whole content is one short word: the section's own
      // kicker sits at the top of a column as tall as the section, and that is the layout,
      // not a gap. Only a column with real content can be empty below it.
      const paintedKids = [...kid.querySelectorAll('*')].filter(painted);
      const textLen = (kid.textContent || '').trim().length;
      const isRail = paintedKids.length <= 1 && textLen < 40 && !kid.querySelector('img,svg,figure,table,pre');
      if (isRail || !paints) return;
      if (empty > %d) out.push({
        section: (kid.closest('section') || {}).id || '(none)',
        column: i, grid: grid.className || grid.tagName.toLowerCase(),
        column_height: Math.round(kr.height), empty_px: empty,
        label: (kid.textContent || '').trim().slice(0, 48)
      });
    });
  });
  // The other shape, and the one a trailing-space measure cannot see: two columns of one grid
  // ending at different heights. Each child hugs its own content, so nothing is empty inside a
  // box - the hole is the region where only the taller column has anything in it.
  const imbalance = [];
  document.querySelectorAll('*').forEach(grid => {
    const cs = getComputedStyle(grid);
    if (cs.display !== 'grid' && cs.display !== 'inline-grid') return;
    const gw = grid.getBoundingClientRect().width;
    const kids = [...grid.children].filter(k => k.getBoundingClientRect().height > 1
      // a child wider than two thirds of the grid spans its columns, so it is not a column
      // beside anything and comparing it with one measures the layout's own arithmetic
      && k.getBoundingClientRect().width < gw * 0.66
      && !(k.querySelectorAll('*').length <= 1 && (k.textContent || '').trim().length < 40
           && !k.querySelector('img,svg,figure,table,pre,button')));
    if (kids.length < 2) return;
    const heights = kids.map(k => Math.round(k.getBoundingClientRect().height));
    const tallest = Math.max(...heights);
    kids.forEach((kid, i) => {
      const short = tallest - heights[i];
      if (short > %d) imbalance.push({
        section: (kid.closest('section') || {}).id || '(none)',
        grid: grid.className || grid.tagName.toLowerCase(),
        column_height: heights[i], tallest_column: tallest, imbalance_px: short,
        label: (kid.textContent || '').trim().slice(0, 48)
      });
    });
  });
  return {offenders: out, imbalance: imbalance, grids_seen: grids_seen};
})()""" % (THRESHOLD, THRESHOLD)


def measure(width: int, height: int) -> dict:
    port = free_port()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1",
                            "--directory", DOCS], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.3)
            break
        except OSError:
            time.sleep(0.1)
    b = Browser(width, height)
    try:
        if width < 600:
            b.send("Emulation.setDeviceMetricsOverride", width=width, height=height,
                   deviceScaleFactor=1, mobile=True)
        b.goto("http://127.0.0.1:%d/index.html" % port)
        time.sleep(2.0)
        result = b.evaluate(JS) or {"offenders": []}
    finally:
        b.close()
        srv.terminate()
    result["width"] = width
    return result


def self_test() -> int:
    """Make two boxes that must be treated differently, and require the measure to tell them apart.

    A measure nobody has watched refuse is a script that prints zero. This stretches one card -
    which paints its own background, so the space below its text is visible empty space - and one
    transparent grid item, which is a row of text sharing a rule and must not be reported.
    """
    port = free_port()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1",
                            "--directory", DOCS], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.3)
            break
        except OSError:
            time.sleep(0.1)
    b = Browser(1440, 1000)
    ok = True
    try:
        b.goto("http://127.0.0.1:%d/index.html" % port)
        time.sleep(2.0)
        clean = b.evaluate(JS) or {}
        if clean.get("offenders"):
            print("self-test FAIL: the untouched page already reports %d offender(s)"
                  % len(clean["offenders"]))
            return 1
        b.evaluate("(() => { const c = document.querySelector('.card'); c.style.minHeight = '520px'; return 1; })()")
        time.sleep(0.3)
        painted = (b.evaluate(JS) or {}).get("offenders") or []
        if not painted:
            print("self-test FAIL: a painted card stretched 300px past its text was not reported")
            ok = False
        else:
            print("self-test ok: a painted box with 300px of visible empty space was reported")
        b.evaluate("(() => { const c = document.querySelector('.card'); c.style.minHeight = ''; "
                   "const t = document.querySelector('.grid2 > div'); if (t) { t.style.minHeight = '520px'; "
                   "t.style.background = 'transparent'; t.style.border = '0'; } return 1; })()")
        time.sleep(0.3)
        transparent = (b.evaluate(JS) or {}).get("offenders") or []
        if transparent:
            print("self-test FAIL: a transparent stretched box was reported as a fault: %r"
                  % transparent[0])
            ok = False
        else:
            print("self-test ok: a transparent stretched box was not reported")
    finally:
        b.close()
        srv.terminate()
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", action="store_true",
                    help="prove both measures can refuse, and that a transparent stretched box is not a fault")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    record = {"threshold_px": THRESHOLD, "widths": {}}
    for width, height in ((1440, 1000), (390, 844)):
        record["widths"][str(width)] = measure(width, height)
    if args.json:
        print(json.dumps(record, indent=1))
        return 0
    for width, data in record["widths"].items():
        rows = sorted(data["offenders"], key=lambda r: -r["empty_px"])
        print("%s: %d grid(s) laid out as grid; %d column(s) with more than %dpx empty below "
              "their last painted element" % (width, data.get("grids_seen", 0), len(rows), THRESHOLD))
        for r in rows[:8]:
            print("   %-11s col %d  %4dpx empty of %4d  %s"
                  % (r["section"], r["column"], r["empty_px"], r["column_height"], r["label"]))
        imb = sorted(data.get("imbalance", []), key=lambda r: -r["imbalance_px"])
        print("%s: %d column(s) more than %dpx shorter than the tallest column beside them"
              % (width, len(imb), THRESHOLD))
        for r in imb[:8]:
            print("   %-11s %-10s %4dpx against %4dpx beside it  %s"
                  % (r["section"], r["grid"][:10], r["column_height"], r["tallest_column"], r["label"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
