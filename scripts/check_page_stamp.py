#!/usr/bin/env python3
"""The motion layer's safety net has a contract, and this holds it.

system.js is copied into six repositories and fifteen pages, and until 2026-12-31 nothing compared the
copies. dangle's had three faults at once: `setTimeout(finishAll, 450)` on two consecutive lines, a header
claiming a 1.2 s timer that the code did not use, and a net that revealed the whole page - which finishes
every stagger below the fold before a reader scrolls to it. A fourth was worse than all three: the classes
the script adds were read by no stylesheet, so nothing was ever hidden and the page had no reveal at all
while the script went on revealing it.

So the contract is checked here rather than remembered:

  * the net's delay is one constant, declared once and used once, and its number appears nowhere else;
  * the header states what the timer does and carries no delay of its own to drift;
  * the net is scheduled once, from the constant;
  * the net reveals only what is on screen when it fires, so the stagger below the fold still plays;
  * every class the motion layer adds is read by a stylesheet on every page that loads it.

    python3 scripts/check_page_stamp.py
    python3 scripts/check_page_stamp.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "docs", "system.js")
PAGES = os.path.join(ROOT, "docs", "*.html")

SCHEDULE = re.compile(r"setTimeout\(\s*([A-Za-z_$][\w$]*)\s*,\s*([A-Za-z_$][\w$]*)\s*\)")
DECLARED = re.compile(r"\bvar\s+([A-Za-z_$][\w$]*)\s*=\s*(\d+)\s*;")
DELAY_IN_PROSE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:ms|msec|s|sec|secs|second|seconds)\b", re.I)
ADDS_CLASS = re.compile(r"(?:classList\.add|className\s*=)\s*\(?\s*'([\w-]+)'")


def header_of(text):
    """The leading block comment, which is what a reader of the file sees first."""
    match = re.match(r"\s*/\*(.*?)\*/", text, re.S)
    return match.group(1) if match else ""


def function_body(text, name):
    """The braced body of `function <name>(...)`, by counting braces."""
    match = re.search(r"function\s+%s\s*\(" % re.escape(name), text)
    if not match:
        return None
    start = text.find("{", match.end())
    if start < 0:
        return None
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return None


def stylesheets(pages):
    """[(page, css text)] for every page that loads the script, plus that page's linked files.

    Per page, not pooled: a class read by one page's stylesheet and not another's is unstyled on the page
    nobody looked at, and a pooled check cannot tell the difference.
    """
    out = []
    for page in pages:
        with open(page, encoding="utf-8") as fh:
            html = fh.read()
        if "system.js" not in html:
            continue
        css = list(re.findall(r"<style[^>]*>(.*?)</style>", html, re.S))
        for href in re.findall(r'<link[^>]+href="([^"]+\.css)"', html):
            try:
                with open(os.path.join(os.path.dirname(page), href), encoding="utf-8") as fh:
                    css.append(fh.read())
            except OSError:
                continue
        out.append((page, "\n".join(css)))
    return out


def net_timers(script):
    """[(function, constant, body)] for every timer whose callback reveals something.

    The terminal typewriter is also a `setTimeout(fn, CONSTANT)`; it types text and reveals nothing, so it
    is not the net. A guard that took the first timer in the file would have read the typewriter's body and
    reported its business as the net's fault - measured on 2026-12-31, when it did exactly that.
    """
    found = []
    for name, constant in SCHEDULE.findall(script):
        body = function_body(script, name) or ""
        if "reveal(" in body or "classList.add('in')" in body:
            found.append((name, constant, body))
    return found


def problems(script, pages=()):
    """Everything wrong with one copy of the motion layer, as sentences."""
    out = []
    nets = net_timers(script)
    if not nets:
        out.append("no timer in this file reveals anything: the safety net is either missing or not "
                   "scheduled from a constant, so there is nothing to hold to a contract")
    if len(nets) > 1:
        out.append("%d timers reveal (%s): the net is one timer, scheduled once, or the delay a reader "
                   "is told about is not the delay that runs"
                   % (len(nets), ", ".join(name for name, _constant, _body in nets)))
    if nets:
        net_name, constant, body = nets[0]
        declarations = re.findall(r"\b%s\s*=\s*(\d+)\s*;" % re.escape(constant), script)
        if len(declarations) != 1:
            out.append("%s is assigned a number %d times (%s): the net's delay is one constant, declared "
                       "once" % (constant, len(declarations), ", ".join(declarations) or "nowhere"))
        else:
            delay = declarations[0]
            uses = len(re.findall(r"(?<![\w.])%s(?![\w.])" % re.escape(delay), script))
            if uses != 1:
                out.append("the net's delay %s appears %d times in the file: declared once, used once, "
                           "and nowhere else, or the header and the code can drift apart" % (delay, uses))
        scheduled = re.findall(r"setTimeout\(\s*%s\s*," % re.escape(net_name), script)
        if len(scheduled) != 1:
            out.append("%s is passed to setTimeout %d times: the net is scheduled once"
                       % (net_name, len(scheduled)))
        # A second route to the same timer is the same fault wearing another name: two listeners that both
        # schedule the net, or a wrapper called from two places, reveal the page twice over.
        arms = re.findall(r"addEventListener\([^)]*\b(\w+)\b\s*\)", script)
        for arm in set(arms):
            if re.search(r"setTimeout\(\s*%s\s*," % re.escape(net_name),
                         function_body(script, arm) or ""):
                if arms.count(arm) != 1:
                    out.append("%s is registered to schedule the net %d times: the net is scheduled once, "
                               "from one place" % (arm, arms.count(arm)))
        guarded = True
        for line in body.splitlines():
            acts = ("reveal(" in line or "classList.add('in')" in line
                    or ".textContent =" in line or ".style.width =" in line)
            if acts and "onScreen(" not in line:
                guarded = False
                out.append("the net acts on %r without asking whether it is on screen: a net that reveals "
                           "the whole page finishes every stagger below the fold"
                           % line.strip()[:80])
        if guarded and "onScreen(" not in body and "getBoundingClientRect" not in body:
            out.append("the net never asks what is on screen: it cannot be revealing only what a reader "
                       "can see")

    if "finishAll" in script:
        out.append("finishAll is still in the file: the net that revealed everything is the fault this "
                   "contract exists for, and a name that survives in a comment invites it back")

    header = header_of(script)
    stated = DELAY_IN_PROSE.search(header)
    if stated:
        out.append("the header states a delay (%r) that the code does not read: state what the timer does "
                   "and leave the number to the constant" % stated.group(0))

    added = sorted(set(ADDS_CLASS.findall(script)))
    for page, css in stylesheets(pages):
        for name in added:
            if not re.search(r"\.%s\b" % re.escape(name), css):
                out.append("the script adds %r and %s has no rule for it: a class nothing reads is a "
                           "comment, and the reveal it was meant to drive never happens"
                           % (name, os.path.relpath(page, ROOT)))
    return out


def self_test():
    """Plant each fault in a copy and require a refusal, then require the real file to pass."""
    with open(SCRIPT, encoding="utf-8") as fh:
        script = fh.read()
    pages = sorted(glob.glob(PAGES))
    planted = []

    def plant(what, mutate):
        mutated = mutate(script)
        if mutated == script or mutated == "":
            planted.append((what, "the fault was not planted: the text it replaces is not in the file"))
            return
        found = problems(mutated, pages)
        if not found:
            planted.append((what, "the copy with this fault was accepted"))

    plant("a header that states a delay",
          lambda s: s.replace("Hiding is opt-in", "A 1.2 s timer hides and then reveals. Hiding is opt-in", 1))
    plant("the delay's number written a second time",
          lambda s: s.replace("  function armNet() { setTimeout(net, NET); }",
                              "  function armNet() { setTimeout(net, 450); setTimeout(net, NET); }", 1))
    plant("the net's timer written a second time",
          lambda s: s.replace("  function armNet() { setTimeout(net, NET); }",
                              "  function armNet() { setTimeout(net, NET); setTimeout(net, NET); }", 1))
    plant("a second route to the same timer",
          lambda s: s.replace("  else window.addEventListener('load', armNet);",
                              "  else window.addEventListener('load', armNet);\n"
                              "  window.addEventListener('pageshow', armNet);", 1))
    plant("a net that reveals without asking what is on screen",
          lambda s: s.replace("if (onScreen(armed[i])) reveal(armed[i]);", "reveal(armed[i]);", 1))
    plant("a class no stylesheet reads",
          lambda s: s.replace("  function reveal(el) { if (el) el.classList.add('in'); }",
                              "  function reveal(el) { if (el) el.classList.add('in'); }\n"
                              "  document.documentElement.classList.add('mo-ghost');", 1))
    plant("the old net still named",
          lambda s: s.replace("  function armNet() { setTimeout(net, NET); }",
                              "  /* finishAll used to do this */\n"
                              "  function armNet() { setTimeout(net, NET); }", 1))
    if planted:
        for what, why in planted:
            print("self-test: %s was accepted - %s" % (what, why))
        return 1
    if problems(script, pages):
        print("self-test: the real file was refused: %s" % problems(script, pages)[0])
        return 1
    print("self-test: %d planted fault(s) refused - %s - and the real file accepted"
          % (7, "; ".join(["header delay", "number twice", "timer twice", "a second route to the timer",
                           "unguarded reveal", "unread class", "the old name"])))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true",
                    help="plant each fault in a copy of the motion layer and require a refusal")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        with open(SCRIPT, encoding="utf-8") as fh:
            script = fh.read()
    except OSError as exc:
        print("cannot decide: %s cannot be read (%s)" % (os.path.relpath(SCRIPT, ROOT), exc))
        return 3
    pages = sorted(glob.glob(PAGES))
    found = problems(script, pages)
    if found:
        for line in found:
            print("FAIL " + line)
        return 1
    loading = stylesheets(pages)
    added = sorted(set(ADDS_CLASS.findall(script)))
    delay = net_timers(script)[0][1]
    print("docs/system.js: the net's delay is %s, declared once and used once; the net is scheduled once "
          "from it and reveals only what is on screen; the header states no delay; and the %d class(es) "
          "the motion layer adds are read by the stylesheets of the %d page(s) that load it"
          % (delay, len(added), len(loading)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
