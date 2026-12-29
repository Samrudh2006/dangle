#!/usr/bin/env python3
"""Every number drawn in the README header has to be a figure in results/figures.json.

The header said "66 of 66 PROVIDER FINGERPRINTS MATCHED" while the record it draws from said 65 of 66
with 1 unprobeable. Nothing could see it: the numbers on the page are guarded against the records, and
the picture at the top of the README was not. Found 2026-12-29 by main, on the first thing a reader
sees.

The picture is read the way a reader reads it - the big number in each card, the label under it and
the line under that - and each drawn number is resolved to a figure by the label. A drawn number with
no mapping is a failure rather than a skip, so a card cannot be added without saying where its number
comes from, and the alt text has to say the same numbers the picture draws.

    python3 scripts/check_header_svg.py
"""
from __future__ import annotations

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SVG = os.path.join(ROOT, "docs", "img", "dangle-header.svg")
FIGURES = os.path.join(ROOT, "results", "figures.json")
README = os.path.join(ROOT, "README.md")

# label drawn under the big number -> (figure for the big number, figures the sub-line draws)
CARDS = {
    "PROVIDER FINGERPRINTS MATCHED": ("Fingerprints matched",
                                      ["Fingerprints unprobeable", "Fingerprints drifted"]),
    "QUIET HOSTS CHECKED": ("Noise hosts checked", []),
    "CONFIRMED DANGLING": ("Dangling", []),
}


def figures() -> dict:
    with open(FIGURES, encoding="utf-8") as fh:
        return {entry["name"]: str(entry["value"]) for entry in json.load(fh)["figures"]}


def drawn(value: str) -> str:
    """A figure's value as the picture writes it: no thousands separators, "a/b" as "a of b"."""
    return value.replace(",", "").replace("/", " of ")


def texts(svg: str):
    out = []
    for match in re.finditer(r"<text\b([^>]*)>(.*?)</text>", svg, re.S):
        attrs, body = match.group(1), match.group(2)
        size = re.search(r'font-size="([\d.]+)"', attrs)
        out.append({"size": float(size.group(1)) if size else None, "text": body.strip()})
    return out


def numbers_in(text: str):
    return re.findall(r"\d[\d,]*(?:\s+of\s+\d[\d,]*)?", text)


def main() -> int:
    problems = []
    with open(SVG, encoding="utf-8") as fh:
        svg = fh.read()
    known = figures()
    nodes = texts(svg)
    cards = [index for index, node in enumerate(nodes) if node["size"] == 38.0]
    if not cards:
        problems.append("no big numbers found in the header: the picture changed shape")
    drawn_values = set()
    for index in cards:
        big = nodes[index]["text"]
        label = nodes[index + 1]["text"] if index + 1 < len(nodes) else ""
        sub = nodes[index + 2]["text"] if index + 2 < len(nodes) else ""
        drawn_values.add(drawn(big))
        drawn_values.update(drawn(n) for n in numbers_in(sub))
        if label not in CARDS:
            problems.append("the card %r draws %r and no figure is mapped to it" % (label, big))
            continue
        big_figure, sub_figures = CARDS[label]
        if big_figure not in known:
            problems.append("the card %r draws %r and results/figures.json has no %r"
                            % (label, big, big_figure))
        elif drawn(big) != drawn(known[big_figure]):
            problems.append("the card %r draws %r and %r is %r"
                            % (label, big, big_figure, known[big_figure]))
        for name in sub_figures:
            if name not in known:
                problems.append("the card %r names %r on its sub-line and figures.json has no such "
                                "figure" % (label, name))
                continue
            if drawn(known[name]) not in drawn(sub):
                problems.append("the card %r draws %r on its sub-line and %r is %r"
                                % (label, sub, name, known[name]))
        for token in numbers_in(sub):
            if sub_figures and all(drawn(known.get(n, "")) != drawn(token) for n in sub_figures):
                problems.append("the card %r draws %r and no figure accounts for %r"
                                % (label, sub, token))
    # The alt text is what a reader who cannot see the picture is told, so it has to say the same
    # numbers the picture draws.
    with open(README, encoding="utf-8") as fh:
        readme = fh.read()
    alt = re.search(r'alt="([^"]*dangle[^"]*)"', readme)
    if alt:
        for token in numbers_in(alt.group(1)):
            if drawn(token) not in drawn_values:
                problems.append("the README alt text says %r and the header draws %s"
                                % (token, ", ".join(sorted(drawn_values)) or "nothing"))
    for problem in problems:
        print("FAIL " + problem)
    if problems:
        return 1
    print("the header draws %d cards, every number is a figure: %s"
          % (len(cards), ", ".join("%s=%s" % (CARDS[nodes[i + 1]["text"]][0], nodes[i]["text"])
                                   for i in cards)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
