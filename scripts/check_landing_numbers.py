#!/usr/bin/env python3
"""Hold the landing page's typed numbers to the records that produce them.

docs/index.html is the one page in this repository that is not generated: its prose is deliberate
and hand-written, and so are its numbers. Every other page is rendered from bench/results.json, so a
record change moves it; the landing page has to be edited by hand, and eight guards read it without
any of them knowing which number came from which record.

This closes the gap for the numbers that can be named. Each claim below is a value the page states
and the record it must equal, compared as parsed values rather than as strings - a percentage
formatted to one decimal place never equals the raw rate it came from, and comparing text would have
reported twelve correct numbers as unowned.

    python3 scripts/check_landing_numbers.py
    python3 scripts/check_landing_numbers.py --self-test

A number the page states and this file does not name is not covered: the count printed at the end is
how much of the page is held, and it only goes up.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "docs", "index.html")
RESULTS = os.path.join(ROOT, "bench", "results.json")
SCAN = os.path.join(ROOT, "bench", "data", "field-cnames.json")


def page_text() -> str:
    with open(PAGE, encoding="utf-8") as fh:
        raw = fh.read()
    # Only the visible text is a claim: a number inside style, script or an attribute is a layout
    # constant or a value the page computes, and holding those to a record would be noise.
    for block in re.findall(r"<style[^>]*>.*?</style>|<script[^>]*>.*?</script>", raw, re.S):
        raw = raw.replace(block, " ")
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw))


# The page's own names for the tools, which are not the record's ids.
SHOWN = {"dangle": "dangle", "subzy": "subzy", "subjack": "subjack -a",
         "nuclei": "nuclei http/takeovers"}


def expected(results: dict) -> list:
    """(what it is, the string the page must carry) for every claim this file names."""
    out = []
    s = results["sensitivity"]
    for tool in s.get("tools") or []:
        rate = "%.1f%%" % (tool["rate"] * 100)
        low, high = ("%.1f" % (x * 100) for x in tool["ci95"])
        out.append(("%s detection rate" % tool["tool"], rate))
        out.append(("%s interval low" % tool["tool"], low))
        out.append(("%s interval high" % tool["tool"], high))
        # The whole row, as one claim: the tool's name, what it detected, its rate and both ends of
        # its interval. Held together because a row whose numbers each appear somewhere on the page
        # can still be a row that describes a different measurement.
        name = SHOWN.get(tool["tool"], tool["tool"])
        quiet = {t["tool"]: t for t in (results.get("quietness") or {}).get("tools") or []}
        q = quiet.get(tool["tool"])
        if q is not None:
            out.append(("%s row" % tool["tool"],
                        "%s %d %s %s&ndash;%s%% %d %.1f%%"
                        % (name, tool["reported"], rate, low, high,
                           q["flagged"], q["rate"] * 100)))
        else:
            out.append(("%s row" % tool["tool"],
                        "%s %d %s %s&ndash;%s%%" % (name, tool["reported"], rate, low, high)))
    fp = results.get("fingerprint_liveness") or {}
    if fp:
        out.append(("fingerprint matched of entries",
                    "%d of %d matched, %d drifted, %d unprobeable"
                    % (fp.get("matched", 0), fp.get("entries", 0),
                       fp.get("drifted", 0), fp.get("unprobeable", 0))))
    # The verdict table, as one row: every candidate row and what the scan called it. Held whole for
    # the same reason the sensitivity rows are - five numbers that each appear somewhere can still be
    # a row describing a different scan.
    try:
        with open(SCAN, encoding="utf-8") as fh:
            verdicts = (json.load(fh).get("scan") or {}).get("verdicts") or {}
    except (OSError, ValueError):
        verdicts = {}
    if verdicts:
        out.append(("verdict row",
                    "claimed %d not a candidate %d unverifiable %d dead cname %d dangling %d"
                    % (verdicts.get("claimed", 0), verdicts.get("not_a_candidate", 0),
                       verdicts.get("unverifiable", 0), verdicts.get("dead_cname", 0),
                       verdicts.get("dangling", 0))))
    q = results.get("quietness") or {}
    if q.get("hosts"):
        out.append(("noise hosts checked", str(q["hosts"])))
    return out


def problems(text: str, results: dict) -> tuple:
    out = []
    claims = expected(results)
    for what, want in claims:
        if want not in text:
            out.append("the page does not state %s as %r, which is what the record says" % (what, want))
    return out, len(claims)


# How many visible numbers on the page this file does not yet hold. A number that is stated and
# held by nothing is the state this guard exists to remove, so the count is printed on every run and
# only goes down: raising it takes a commit that argues with this comment.
UNHELD_MAX = 33  # adoption 2026-12-30: 37, less the five the verdict row now holds. Only down.


def visible_numbers(text: str) -> set:
    return set(m.group(1).replace(",", "")
               for m in re.finditer(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)(?![\w])", text))


def coverage(text: str, results: dict) -> tuple:
    """(held tokens, unheld tokens) - what the claims actually cover on the page."""
    held = set()
    for _what, want in expected(results):
        held |= visible_numbers(want)
    seen = visible_numbers(text)
    return seen & held, seen - held


def check(text: str, results: dict) -> int:
    out, count = problems(text, results)
    covered, unheld = coverage(text, results)
    for line in out:
        print("  FAIL " + line)
    print("landing numbers: %d claim(s) held; %d of %d visible number(s) covered, %d unheld (max %d)"
          % (count, len(covered), len(covered) + len(unheld), len(unheld), UNHELD_MAX))
    if len(unheld) > UNHELD_MAX:
        print("  FAIL %d visible number(s) are held by nothing, over the %d this page allows: a "
              "number that is stated and unheld is a sentence pretending to be a measurement"
              % (len(unheld), UNHELD_MAX))
        return 1
    return 1 if out else 0


def self_test() -> int:
    """The committed page passes, and a record that moved is refused.

    One mutation, because there is one branch: a claim the page no longer agrees with. A branch
    nobody has made fail is a branch that has not been written.
    """
    with open(RESULTS, encoding="utf-8") as fh:
        results = json.load(fh)
    text = page_text()
    if check(text, results) != 0:
        print("self-test: the committed page does not pass, so the rest would measure nothing")
        return 1
    moved = json.loads(json.dumps(results))
    moved["sensitivity"]["tools"][0]["rate"] = 0.9999
    out, _ = problems(text, moved)
    if not any("detection rate" in line for line in out):
        print("self-test: a record that moved was accepted")
        return 1
    print("self-test: a record that moves is refused, because %s" % out[0])
    print("self-test: the committed page passes, and a moved record fails")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true",
                        help="prove the committed page passes and that a moved record is refused")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    with open(RESULTS, encoding="utf-8") as fh:
        results = json.load(fh)
    return check(page_text(), results)


if __name__ == "__main__":
    sys.exit(main())
