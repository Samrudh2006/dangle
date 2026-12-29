#!/usr/bin/env python3
"""Every colour the pages use for text has to be readable on the colour it sits on.

Measured 2026-12-29: the console's amber and the facts page's "undecided" state were #9a7420 on
cream, 3.92:1, and the secondary text was rgba(42,33,27,.58), 3.87:1 - both below the 4.5:1 that
normal-size text needs. Nobody had measured them; the palette was chosen by eye and the eye was
close enough to look right.

The ratio is computed from the declared custom properties, with an alpha colour blended over the
paper it sits on. Rule colours are not text and are named as such rather than quietly skipped.

    python3 scripts/check_contrast.py
    This compares the committed record with a fresh measurement and fails when they differ; it
    never rewrites the record. To re-record deliberately, run it with --write and commit the
    result - a check that writes is a renderer, and this repository has been bitten by that.
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _record import settle  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECORD = os.path.join(ROOT, "bench", "data", "contrast.json")
MINIMUM = 4.5
# Custom properties that are not text: the surfaces themselves, the rules between things, and the
# font stacks. Listed here so the exclusion is visible in the diff rather than implied by a regex.
NOT_TEXT = {"paper", "card", "cream", "line", "line2", "rule", "rule2", "mono", "sans",
            "serif", "te"}

SOURCES = [("docs/console.html", "light"), ("docs/index.html", "dark"), ("docs/facts.html", "light"),
           ("site/index.html", "light"), ("docs/theme.css", "light")]


def parse_colour(value):
    value = value.strip()
    m = re.match(r"^#([0-9a-fA-F]{6})$", value)
    if m:
        h = m.group(1)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)), 1.0
    m = re.match(r"^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)$", value)
    if m:
        rgb = tuple(int(round(float(m.group(i)))) for i in (1, 2, 3))
        return rgb, float(m.group(4)) if m.group(4) else 1.0
    return None, None


def blend(fg, alpha, bg):
    return tuple(round(alpha * f + (1 - alpha) * b) for f, b in zip(fg, bg))


def luminance(rgb):
    def channel(value):
        value = value / 255.0
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(rgb[0]) + 0.7152 * channel(rgb[1]) + 0.0722 * channel(rgb[2])


def ratio(fg, bg):
    a, b = luminance(fg), luminance(bg)
    high, low = max(a, b), min(a, b)
    return (high + 0.05) / (low + 0.05)


def blocks(text):
    """Every `{...}` block that declares custom properties, as (selector, {name: value})."""
    for match in re.finditer(r"([^{}]*)\{([^{}]*)\}", text):
        body = match.group(2)
        if "--" not in body:
            continue
        values = dict(re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;}]+)", body))
        if values:
            # The selector is the last thing written before the brace; everything above it is the
            # rest of the file, which reads as a selector when a regex says "anything before {".
            selector = [line.strip() for line in match.group(1).splitlines() if line.strip()]
            yield (selector[-1] if selector else ":root"), values


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true",
                    help="rewrite the committed record with this measurement, deliberately; the default "
                         "is to compare the record against it and fail when they differ")
    args = ap.parse_args(argv)
    problems, measured = [], []
    for rel, theme in SOURCES:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            problems.append("%s is missing" % rel)
            continue
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for selector, values in blocks(text):
            paper_name = "paper" if "--paper" in values else ("cream" if "--cream" in values else None)
            if not paper_name:
                continue
            paper, _ = parse_colour(values["--" + paper_name])
            if paper is None:
                continue
            for name, raw in values.items():
                key = name[2:]
                if key in NOT_TEXT or key == paper_name:
                    continue
                colour, alpha = parse_colour(raw)
                if colour is None:
                    continue
                shown = blend(colour, alpha, paper) if alpha < 1 else colour
                value = ratio(shown, paper)
                measured.append({"file": rel, "selector": selector or ":root", "name": key,
                                 "colour": raw, "on": values["--" + paper_name],
                                 "ratio": round(value, 2), "passes": value >= MINIMUM})
                if value < MINIMUM:
                    problems.append("%s %s --%s (%s on %s) is %.2f:1, below the %.1f:1 normal text needs"
                                    % (rel, selector or ":root", key, raw, values["--" + paper_name],
                                       value, MINIMUM))
    doc = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "minimum": MINIMUM,
        "method": "contrast ratio from the declared custom properties; an alpha colour is blended "
                  "over the paper it sits on, and rule and surface colours are named as not-text",
        "measured": measured,
    }
    problem = settle(doc, RECORD, args.write, "scripts/check_contrast.py")
    if problem:
        problems.append(problem)
    for problem in problems:
        print("FAIL " + problem)
    if problems:
        return 1
    worst = min(measured, key=lambda row: row["ratio"]) if measured else None
    print("%d text colours measured; the lowest is %s --%s at %.2f:1"
          % (len(measured), worst["file"], worst["name"], worst["ratio"]) if worst
          else "no text colours found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
