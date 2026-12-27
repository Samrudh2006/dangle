#!/usr/bin/env python3
"""The prose claims about limits must match the code that enforces them.

The numbers on the page are guarded against metrics. The sentences are not, and on
2026-12-28 two of them went stale in one night: the request ceiling did not include
the redirect hops the tool had started following, and the console note attributed a
verdict change to a provider when the cause was this repository's own walk. A number
that is guarded and a sentence that is not is a page that is half checked.

This checks the sentences that can be derived from a constant.

    python3 scripts/check_page_claims.py
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import discover, http  # noqa: E402

WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven",
         8: "eight", 9: "nine", 10: "ten", 11: "eleven", 12: "twelve"}
PAGES = ["README.md", os.path.join("docs", "facts.html")]


def request_ceiling() -> int:
    """One GET to the host, two unregistered probes, apex, www and the controls."""
    return 1 + 2 + 2 + discover.CONTROL_NAMES


def main() -> int:
    ceiling = request_ceiling()
    hops = http.MAX_REDIRECTS
    problems = []
    for rel in PAGES:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            problems.append("%s is missing" % rel)
            continue
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        # The sentence itself, not the word anywhere on the page: a page contains
        # "nine" in several places, so a presence check passes when the sentence is
        # wrong. The first version of this guard did exactly that and I proved it by
        # raising CONTROL_NAMES - it still passed.
        found = re.search(r"(\w+) requests at most(?: per host)? before redirects", text, re.I)
        want = WORDS.get(ceiling, str(ceiling))
        if not found:
            problems.append("%s does not state the request ceiling before redirects" % rel)
        elif found.group(1).lower() != want:
            problems.append("%s says '%s requests at most before redirects'; this code enforces %s"
                            % (rel, found.group(1), want))
        hop = re.search(r"at most (\w+|\d+) redirect hops", text, re.I)
        if hop:
            stated = hop.group(1).lower()
            if stated != str(hops) and stated != WORDS.get(hops):
                problems.append("%s says 'at most %s redirect hops'; this code enforces %d"
                                % (rel, hop.group(1), hops))
    for line in problems:
        print("FAIL: %s" % line, file=sys.stderr)
    if problems:
        return 1
    print("the prose limits match the code: %s requests before redirects, at most %d hops"
          % (WORDS.get(ceiling, ceiling), hops))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
