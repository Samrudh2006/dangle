#!/usr/bin/env python3
"""Every limit the README states must name the test or guard that makes it true.

The honest-limits section used to be prose, and prose drifts away from the code without anyone
deciding to lie. Each limit now names its evidence, and this fails when a named test stops
existing - which is how a limit quietly becomes an assertion again.

    python3 scripts/check_limits_backed.py
    python3 scripts/check_limits_backed.py --self-test
"""
from __future__ import annotations

import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
README = os.path.join(ROOT, "README.md")
TESTS = os.path.join(ROOT, "tests")
PAGE = os.path.join(ROOT, "docs", "facts.html")
HEADING = "## Honest limits"
SENTENCE = "**How each of these is checked.**"
# Adoption 2026-12-30: one limit had no test. The number only goes down, and a commit that raises
# it has to argue with this comment. The last one was the caller's timeout being a deadline for the
# whole lookup; tests/test_enumerate_budget.py holds it now, so the count is zero.
MAX_UNTESTED = 0


def bullets(text: str) -> list:
    """The limit sentences, in order, under the heading."""
    out, inside = [], False
    for line in text.splitlines():
        if line.strip() == HEADING:
            inside = True
            continue
        if inside and line.startswith("## "):
            break
        if inside and line.startswith("- "):
            out.append(line[2:].strip())
    return out


def rows(text: str) -> list:
    """(limit, held-by) for every table row under the fixed sentence."""
    out, inside = [], False
    for line in text.splitlines():
        if line.strip().startswith(SENTENCE):
            inside = True
            continue
        if inside:
            if line.startswith("## ") and not line.startswith("## Honest"):
                break
            if not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 2 or set(cells[0]) <= set("-: "):
                continue
            if cells[0].lower() == "limit":
                continue
            out.append((cells[0], cells[1], cells[2] if len(cells) > 2 else "",
                        cells[3] if len(cells) > 3 else ""))
    return out


def suite_tests() -> set:
    names = set()
    for name in sorted(os.listdir(TESTS)):
        if not name.endswith(".py"):
            continue
        try:
            with open(os.path.join(TESTS, name), encoding="utf-8") as fh:
                names.update(re.findall(r"def (test_\w+)", fh.read()))
        except OSError:
            continue
    return names


def page_text() -> str:
    try:
        with open(PAGE, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def problems(readme: str, names: set, page: str = "") -> tuple:
    """(what is wrong, claim count, row count, untested count)."""
    out = []
    limits = bullets(readme)
    table = rows(readme)
    if not limits:
        out.append("no '## Honest limits' bullets: the section this checks is not there")
    if not table:
        out.append("no table under '%s'" % SENTENCE.strip("*"))
    if len(table) < len(limits):
        out.append("%d limit(s) but only %d row(s): a limit with no row is a sentence" %
                   (len(limits), len(table)))
    untested = 0
    for limit, held, first, kind in table:
        named = re.findall(r"`([^`]+)`", held)
        if not named and not held.lower().startswith("untested"):
            out.append("row '%s' names nothing backticked, so nothing holds it" % limit[:60])
        for name in named:
            if name.endswith(".py"):
                if not os.path.exists(os.path.join(ROOT, name)):
                    out.append("row '%s' names %s, which is not in this repository" % (limit[:60], name))
            elif name not in names:
                out.append("row '%s' names %s, which is not a test in tests/" % (limit[:60], name))
        if held.lower().startswith("untested"):
            untested += 1
        # Which test goes red first is a different question from which tests hold the claim: the
        # second is a family, the first is the one that catches a change. It has to be exactly one
        # name, and it has to be one of the family - a first-to-red that holds nothing is a label.
        # A claim about the world cannot be proved by a unit test, so it has to name a measurement
        # script. This is the proposal's fourth question - tool claim or world claim - made
        # refusable instead of advisory. The reverse is not checked: a tool claim may be held by a
        # test or by a guard script, and both are checks of this repository.
        if kind not in ("tool", "world"):
            out.append("row '%s' does not say whether it is a tool claim or a world claim" % limit[:60])
        elif kind == "world":
            if not any(n.endswith(".py") for n in named):
                out.append("row '%s' is a world claim and names no measurement script, so a unit "
                           "test is being asked to prove something about the world" % limit[:60])
        first_named = re.findall(r"`([^`]+)`", first)
        if not first_named:
            out.append("row '%s' does not say which test goes red first" % limit[:60])
        elif len(first_named) > 1:
            out.append("row '%s' names %d tests as going red first; exactly one can be first"
                       % (limit[:60], len(first_named)))
        elif first_named[0] not in named:
            out.append("row '%s' says %s goes red first, but that is not one of the tests holding it"
                       % (limit[:60], first_named[0]))
        if page:
            # The page carries the same claims from the same list. A limit that says one thing in
            # the README and another on the site is two claims with one test behind them, and the
            # page is where a reader who never opens the repository meets them.
            for name in named:
                if name not in page:
                    out.append("row '%s' names %s, which the page does not carry"
                               % (limit[:60], name))
    if untested > MAX_UNTESTED:
        out.append("%d untested limit(s), over the %d this repository allows: a limit with no test is "
                   "a hope, and the count only goes down" % (untested, MAX_UNTESTED))
    return out, len(limits), len(table), untested


def check(text: str) -> int:
    out, claims, count, untested = problems(text, suite_tests(), page_text())
    for line in out:
        print("  FAIL " + line)
    if out:
        return 1
    print("limits: %d claim(s), %d row(s), %d untested (max %d)"
          % (claims, count, untested, MAX_UNTESTED))
    return 0


def self_test() -> int:
    """The committed text passes, and each way of breaking it is refused.

    Two mutations because they take two branches: a test name that does not exist and a script
    path that does not exist. A branch nobody has made fail is a branch that has not been written.
    """
    with open(README, encoding="utf-8") as fh:
        text = fh.read()
    if check(text) != 0:
        print("self-test: the committed README does not pass, so the rest would measure nothing")
        return 1
    ok = True
    broken_test = text.replace("`test_a_hop_to_another_host_is_refused`",
                               "`test_a_test_that_does_not_exist`", 1)
    if broken_test == text:
        print("self-test: could not break a test name, so the branch is unproven")
        ok = False
    else:
        out, _, _, _ = problems(broken_test, suite_tests(), page_text())
        if not any("test_a_test_that_does_not_exist" in line for line in out):
            print("self-test: a missing test name was accepted")
            ok = False
        else:
            print("self-test: a missing test name is refused, because %s" % out[0])
    broken_script = text.replace("`scripts/check_nightly_freshness.py`",
                                 "`scripts/a_script_that_does_not_exist.py`", 1)
    if broken_script == text:
        print("self-test: could not break a script path, so the branch is unproven")
        ok = False
    else:
        out, _, _, _ = problems(broken_script, suite_tests(), page_text())
        if not any("a_script_that_does_not_exist" in line for line in out):
            print("self-test: a missing script path was accepted")
            ok = False
        else:
            print("self-test: a missing script path is refused, because %s" % out[0])
    page = page_text()
    # A name that appears once on the page: the first-to-red column repeats the first name of each
    # family, so removing one of those would leave the claim's evidence still visible and the
    # mutation would prove nothing. The second name of the redirect family appears only in its
    # held-by list.
    broken_page = page.replace("test_a_public_name_resolving_to_the_metadata_address_is_refused",
                               "a name the page lost", 1)
    if broken_page == page:
        print("self-test: could not break the page, so that branch is unproven")
        ok = False
    else:
        out, _, _, _ = problems(text, suite_tests(), broken_page)
        if not any("which the page does not carry" in line for line in out):
            print("self-test: a page that stopped naming its evidence was accepted")
            ok = False
        else:
            print("self-test: a page that stops naming its evidence is refused, because %s" % out[0])
    print("self-test: the mapping passes, and a missing test, script or page name fails" if ok
          else "self-test: FAILED")
    return 0 if ok else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true",
                        help="prove the committed mapping passes and that each way of breaking it fails")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    with open(README, encoding="utf-8") as fh:
        return check(fh.read())


if __name__ == "__main__":
    sys.exit(main())
