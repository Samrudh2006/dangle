#!/usr/bin/env python3
"""Every section that claims a visual must contain one, in the built page.

The failure this exists for is an edit that says it added a chart and did not: a script matches
a string, replaces it with something identical, exits zero, the shell chain commits, and the
message says the section has a visual. Two lanes on this job shipped a commit like that in one
morning. The check that catches it is not "did the script exit 0" or "did the commit land" - it
is "does the built file contain the thing the message claimed".

So the expectation is declared here, by section, and the guard reads docs/index.html and counts
what is inside each section's own bounds: an image, an svg, a chart figure, a screenshot figure,
or the chain diagram. A section with fewer visuals than it claims is a red build, and a section
named here that the page does not have is a red build too, so the map cannot rot silently.

The count alone was not enough. A visual that renders nothing counts as one: a figure left in a
comment, a chart figure whose bars were emptied, a screenshot figure whose img lost its src, an
svg with nothing between its tags. Every one of those reads as a present visual to a tag count
and as a caption to the person on the page, which is the same fault one level in. So a counted
visual has to carry something: comments are dropped before anything is counted, a chart figure
must hold a bar, a screenshot figure an image with a source, an img a source, and an svg its
content. Each rule was written by a case that failed on it (tests/test_section_visuals_case.py).
A page whose section tags are not flat is refused rather than parsed: the section map is a flat
list of ids, and a flat regex over nested tags pairs an inner close with an outer open and then
reports sections the page does not have.

A page this guard cannot read is a red build with a sentence, not a traceback: the guard's own
crash says nothing about whether the page has the visual.

    python3 scripts/check_section_visuals.py
    python3 scripts/check_section_visuals.py --page /tmp/broken.html
"""
from __future__ import annotations

import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# section id -> how many visuals it must carry, and what kind the reader is promised
EXPECTED = {
    "hero": (1, "the product capture"),
    "stats": (0, "the four counters, no visual claimed"),
    "rule": (1, "the scan by verdict"),
    "measured": (1, "the detection chart"),
    "fp": (1, "the false positives by tool"),
    "mechanisms": (1, "what the measured channel costs"),
    "limits": (1, "the measured table capture"),
    "run": (1, "the console capture"),
}

COMMENT = re.compile(r"<!--.*?-->", re.S)
VISUAL = re.compile(
    r'<img\b[^>]*>'
    r'|<svg\b[^>]*>(.*?)</svg>'
    r'|<figure class="(?:chart|shot)[^"]*"[^>]*>.*?</figure>'
    r'|<div class="chain[^"]*"[^>]*>.*?</div>',
    re.S)
FIGURE = re.compile(r'<figure class="(chart|shot)[^"]*"[^>]*>(.*?)</figure>', re.S)
BAR = re.compile(r'<span class="bar')
IMG = re.compile(r'<img\b[^>]*>')
SRC = re.compile(r'\ssrc="[^"\s][^"]*"')
SHOT_SRC = re.compile(r'<img\b[^>]*\ssrc="[^"\s][^"]*"')
SVG = re.compile(r'<svg\b[^>]*>(.*?)</svg>', re.S)
CAPTION = re.compile(r'<figcaption>(.*?)</figcaption>', re.S)
SECTION = re.compile(r'<section([^>]*)>(.*?)</section>', re.S)


def sections(html: str):
    out = []
    for attrs, body in SECTION.findall(html):
        m = re.search(r'id="([^"]+)"', attrs)
        out.append((m.group(1) if m else "", body))
    return out


def caption(inner: str) -> str:
    """What the figure says it is, so a refusal names the visual rather than a byte offset."""
    m = CAPTION.search(inner)
    text = re.sub(r"<[^>]+>", " ", m.group(1) if m else inner)
    text = " ".join(text.split())
    return repr(text[:70]) if text else "no caption"


def empty_problems(name: str, body: str) -> list:
    """A visual that renders nothing is not a visual: the tag is there, the reader sees a caption."""
    out = []
    for m in FIGURE.finditer(body):
        kind, inner = m.group(1), m.group(2)
        if kind == "chart" and not BAR.search(inner):
            out.append("EMPTY section %r carries a chart figure with no bar in it - %s"
                       % (name, caption(inner)))
        if kind == "shot" and not SHOT_SRC.search(inner):
            out.append("EMPTY section %r carries a screenshot figure with no image source in it - %s"
                       % (name, caption(inner)))
    for m in IMG.finditer(body):
        if not SRC.search(m.group(0)):
            out.append("EMPTY section %r carries an img with no source: %s"
                       % (name, " ".join(m.group(0).split())[:90]))
    for m in SVG.finditer(body):
        if not m.group(1).strip():
            out.append("EMPTY section %r carries an svg with nothing between its tags" % name)
    return out


def structure_problems(html: str) -> list:
    """The map is flat: one section per id, no section inside another. A page that is not flat is
    refused rather than read, because a flat regex over nested tags pairs an inner close with the
    outer open and then reports sections the page does not have."""
    out = []
    opens = len(re.findall(r"<section\b", html))
    closes = len(re.findall(r"</section>", html))
    if opens != closes:
        out.append("UNBALANCED the page opens %d <section> tag(s) and closes %d" % (opens, closes))
    for attrs, body in SECTION.findall(html):
        if re.search(r"<section\b", body):
            out.append("NESTED a section contains another section, and this guard reads the page flat")
            break
    return out


def check(page: str):
    if not os.path.exists(page):
        return ["MISSING there is no page at %s, and this guard reads the built file" % page], 0
    try:
        with open(page, encoding="utf-8") as fh:
            html = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        return ["UNREADABLE %s could not be read as text: %s" % (page, exc)], 0
    # A visual inside a comment is not on the page. Dropping comments first is what makes the
    # count mean "the reader can see it" rather than "the bytes mention it".
    html = COMMENT.sub("", html)
    structural = structure_problems(html)
    if structural:
        return structural + ["the section map could not be read, so no visual was counted"], 0
    found = sections(html)
    problems = []
    seen = set()
    for index, (sid, body) in enumerate(found):
        name = sid or ("hero" if index == 0 else "stats" if index == 1 else "")
        seen.add(name)
        if name not in EXPECTED:
            problems.append("UNNAMED section %d carries no id this guard knows" % index)
            continue
        want, what = EXPECTED[name]
        got = len(VISUAL.findall(body))
        if got < want:
            problems.append("MISSING section %r has %d visual(s), the page promises %d (%s)"
                            % (name, got, want, what))
        problems.extend(empty_problems(name, body))
    for name in EXPECTED:
        if name not in seen:
            problems.append("GONE section %r is declared here and is not on the page" % name)
    return problems, sum(len(VISUAL.findall(b)) for _, b in found)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--page", default=os.path.join(ROOT, "docs", "index.html"))
    args = ap.parse_args(argv)
    problems, total = check(args.page)
    if problems:
        for p in problems:
            print("  FAIL " + p)
        return 1
    print("ok   %d section(s) checked, %d visual(s) on the page, every section carries what it "
          "promises" % (len(EXPECTED), total))
    return 0


if __name__ == "__main__":
    sys.exit(main())
