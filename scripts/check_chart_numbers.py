#!/usr/bin/env python3
"""Check every bar in every chart against the record it is drawn from - the number and the width.

A guard on the figure is not a guard on the picture of the figure. On 29 December the page's
charts were hand-written HTML: a caption, one row per tool, a bar width in a style attribute
and a number in a span. Every number in them was also a figure with a source, so the figures
guard was green - and none of it read the chart. Changing a row's number from 2 to 3 left all
thirty guards green, which is the same failure as D-32 (a header SVG drawn from a number that
had moved) one layer down.

So each chart names its record in its caption, and this guard resolves the record and compares
three things per row:

  NUMBER   the value printed beside the bar
  WIDTH    the bar's width, which must be the row's share of the chart's largest row
  LABEL    the aria-label's restatement of the same numbers, because a screen reader gets the
           label and never sees the bars

A chart whose caption names no record is refused: an unowned chart is a picture nothing checks.

    python3 scripts/check_chart_numbers.py
    python3 scripts/check_chart_numbers.py --page /tmp/broken.html     # used by check_all --self-test
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# caption prefix -> (record, path to the tool list, key inside each tool object)
SOURCES = {
    "Labelled targets found": ("bench/results.json", ("sensitivity", "tools"), "reported"),
    "Real subdomains flagged": ("bench/results.json", ("quietness", "tools"), "flagged"),
}

# How a chart row names a tool when it is not the tool's own name: the page prints the flags
# it was run with, which is the honest label for a measurement and not a name in the record.
ALIASES = {"subjack-a": "subjack"}

FIGURE = re.compile(r'<figure class="chart"[^>]*aria-label="([^"]*)"[^>]*>(.*?)</figure>', re.S)
CAPTION = re.compile(r"<figcaption>(.*?)</figcaption>", re.S)
ROW = re.compile(r'<div class="row">\s*<span>(.*?)</span>.*?width:\s*([\d.]+)%.*?'
                 r'<span class="n">([\d,]+)</span>', re.S)


def tools_for(record, path, key):
    with open(os.path.join(ROOT, record), encoding="utf-8") as fh:
        node = json.load(fh)
    for step in path:
        node = node[step]
    return {t["tool"]: t[key] for t in node}


def check(page_path):
    with open(page_path, encoding="utf-8") as fh:
        html = fh.read()
    problems, charts, rows_checked = [], 0, 0
    for label, body in FIGURE.findall(html):
        charts += 1
        cap_match = CAPTION.search(body)
        caption = re.sub(r"<[^>]+>", "", cap_match.group(1)).strip() if cap_match else ""
        source = next((v for k, v in SOURCES.items() if caption.startswith(k)), None)
        if source is None:
            problems.append("chart %r names no record in SOURCES, so nothing checks it" % caption)
            continue
        values = tools_for(*source)
        rows = ROW.findall(body)
        if not rows:
            problems.append("chart %r has no row this guard can read" % caption)
            continue
        largest = max(values.values()) or 1
        for tool, width, printed in rows:
            rows_checked += 1
            name = re.sub(r"<[^>]+>", "", tool).strip()
            name = ALIASES.get(name, name)
            if name not in values:
                problems.append("chart %r row %r is not a tool in %s"
                                % (caption, name, source[0]))
                continue
            want = values[name]
            got = int(printed.replace(",", ""))
            if got != want:
                problems.append("NUMBER chart %r row %r prints %d, %s says %d"
                                % (caption, name, got, source[0], want))
            share = round(100.0 * want / largest, 0)
            if abs(float(width) - share) > 1.0:
                problems.append("WIDTH chart %r row %r is %s%%, the share is %d%%"
                                % (caption, name, width, round(share)))
        for name, want in values.items():
            if not any(ALIASES.get(re.sub(r"<[^>]+>", "", t).strip(), re.sub(r"<[^>]+>", "", t).strip()) == name for t, _, _ in rows):
                continue
            if re.search(r"\b%s\b[^0-9]{0,40}%d\b" % (re.escape(name), want), label) is None:
                problems.append("LABEL chart %r does not restate %s as %d for a screen reader"
                                % (caption, name, want))
    if charts == 0:
        problems.append("no chart found on the page; this guard would pass on nothing")
    return problems, charts, rows_checked


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--page", default=os.path.join(ROOT, "docs", "index.html"))
    args = ap.parse_args(argv)
    problems, charts, rows = check(args.page)
    if problems:
        for p in problems:
            print("  FAIL " + p)
        return 1
    print("ok   %d chart(s), %d row(s) checked against their records, numbers and widths"
          % (charts, rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
