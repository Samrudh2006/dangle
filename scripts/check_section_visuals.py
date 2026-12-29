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

VISUAL = re.compile(r'<img\b|<svg\b|<figure class="(?:chart|shot)[^"]*"|<div class="chain[^"]*"')
SECTION = re.compile(r'<section([^>]*)>(.*?)</section>', re.S)


def sections(html: str):
    out = []
    for attrs, body in SECTION.findall(html):
        m = re.search(r'id="([^"]+)"', attrs)
        out.append((m.group(1) if m else "", body))
    return out


def check(page: str):
    with open(page, encoding="utf-8") as fh:
        html = fh.read()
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
