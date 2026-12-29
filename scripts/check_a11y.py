#!/usr/bin/env python3
"""The structural things a keyboard or screen-reader visitor needs, checked on every page.

Measured 2026-12-29: the console's second heading was an h3 under an h1, so a screen reader's
outline of the page skipped a level, and no page declared a focus ring of its own. The contrast
guard covers colour; this covers the shape.

    python3 scripts/check_a11y.py
    This compares the committed record with a fresh measurement and fails when they differ; it
    never rewrites the record. To re-record deliberately, run it with --write and commit the
    result - a check that writes is a renderer, and this repository has been bitten by that.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _record import settle  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECORD = os.path.join(ROOT, "bench", "data", "a11y.json")
PAGES = ["docs/index.html", "docs/console.html", "docs/facts.html", "site/index.html"]


def body_of(html):
    at = html.find("<body")
    return html[at:] if at != -1 else html


def headings(html):
    return [(int(m.group(1)), re.sub(r"<[^>]+>", "", m.group(2)).strip())
            for m in re.finditer(r"<h([1-6])[^>]*>(.*?)</h\1>", html, re.S)]


def controls(html):
    """Form controls, with whether each one has a name a screen reader can announce."""
    out = []
    labels = set(re.findall(r'<label[^>]*for="([^"]+)"', html))
    for match in re.finditer(r"<(input|button|select|textarea)([^>]*)>(?:(.*?)</\1>)?", html, re.S):
        tag, attrs, inner = match.group(1), match.group(2), match.group(3) or ""
        ident = (re.search(r'id="([^"]+)"', attrs) or [None, None])[1]
        named = ("aria-label" in attrs or "aria-labelledby" in attrs
                 or (ident in labels) or bool(re.sub(r"<[^>]+>", "", inner).strip())
                 or (re.search(r'type="(hidden|submit)"', attrs) is not None))
        out.append({"tag": tag, "id": ident, "named": named})
    return out


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true",
                    help="rewrite the committed record with this measurement, deliberately; the default "
                         "is to compare the record against it and fail when they differ")
    args = ap.parse_args(argv)
    problems, measured = [], []
    for rel in PAGES:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            problems.append("%s is missing" % rel)
            continue
        with open(path, encoding="utf-8") as fh:
            html = fh.read()
        body = body_of(html)
        linked = re.findall(r'<link[^>]+rel="stylesheet"[^>]+href="([^"]+)"', html)
        heads = headings(body)
        h1s = [text for level, text in heads if level == 1]
        if len(h1s) != 1:
            problems.append("%s has %d h1 headings (%s); a page needs exactly one"
                            % (rel, len(h1s), ", ".join(h1s) or "none"))
        previous = None
        for level, text in heads:
            if previous is not None and level > previous + 1:
                problems.append("%s jumps from h%d to h%d at %r, so a screen reader's outline skips "
                                "a level" % (rel, previous, level, text[:50]))
            previous = level
        if "<main" not in body:
            problems.append("%s has no <main>, so there is no landmark to skip to" % rel)
        unnamed = [c for c in controls(body) if not c["named"]]
        for control in unnamed:
            problems.append("%s has a <%s%s> with no accessible name"
                            % (rel, control["tag"], (" id=" + control["id"]) if control["id"] else ""))
        if re.search(r"outline\s*:\s*(none|0)", html):
            problems.append("%s removes the focus outline" % rel)
        # A rule inside a declaration block is text a browser throws away, and a check that only
        # looks for the string cannot tell the two apart. This is how a :focus-visible line was
        # inserted inside :root on 2026-12-29 and reported as present by the same guard.
        for css_name, css_text in [(rel, html)] + [
                (href, open(os.path.join(ROOT, "docs", href), encoding="utf-8").read())
                for href in linked if os.path.exists(os.path.join(ROOT, "docs", href))]:
            if css_name.endswith(".css") or "<style" in css_text:
                # A custom-property block is a declaration list: nothing may open a brace inside it.
                # Nested selectors are legitimate elsewhere (media queries), so the check is aimed
                # at the one shape that silently eats a rule: a selector written inside :root.
                for match in re.finditer(r"(?:^|\})\s*([^{}]*?):root[^{}]*\{", css_text):
                    open_at = match.end() - 1
                    depth, index = 0, open_at
                    while index < len(css_text):
                        if css_text[index] == "{":
                            depth += 1
                            if depth == 2:
                                problems.append("%s writes a rule inside the :root declaration block "
                                                "at offset %d; a browser drops it and every "
                                                "declaration after it, so finding the text proves "
                                                "nothing" % (css_name, index))
                                break
                        elif css_text[index] == "}":
                            depth -= 1
                            if depth == 0:
                                break
                        index += 1
        # A page can carry its focus ring in a linked stylesheet, which is where the landing page's
        # lives; looking only at the page's own bytes would report a ring that is there as missing.
        ring = ":focus-visible" in html
        for href in linked:
            css = os.path.join(ROOT, "docs", href)
            if os.path.exists(css) and ":focus-visible" in open(css, encoding="utf-8").read():
                ring = True
        measured.append({"file": rel, "h1": len(h1s), "headings": len(heads),
                         "main": "<main" in body, "controls": len(controls(body)),
                         "unnamed_controls": len(unnamed), "focus_ring": ring,
                         "stylesheets": linked})

    doc = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "method": "read the served HTML: one h1, no skipped heading levels, a main landmark, a name "
                  "on every form control, and a focus ring that is not removed",
        "pages": measured,
    }
    problem = settle(doc, RECORD, args.write, "scripts/check_a11y.py")
    if problem:
        problems.append(problem)
    for problem in problems:
        print("FAIL " + problem)
    if problems:
        return 1
    print("%d pages: one h1 each, no skipped heading levels, a main landmark, every form control "
          "named, and a focus ring on %d of them"
          % (len(measured), sum(1 for row in measured if row["focus_ring"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
