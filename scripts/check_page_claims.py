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

import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import discover, http  # noqa: E402

WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven",
         8: "eight", 9: "nine", 10: "ten", 11: "eleven", 12: "twelve"}
PAGES = ["README.md", os.path.join("docs", "facts.html")]


def record_claims():
    """(date, refused) for the measured-channel paragraph, from the record it cites.

    That paragraph used to date nothing and to assert a certificate-transparency
    refusal that had ended, both typed against a state that later moved. The page
    derives both from the record it cites, bench/data/discover.json, so this reads the
    same file - it read bench/results.json's copy of that run, which is a different
    snapshot of it, and after a fresh run the page was right and the guard was wrong.
    results.json stays as the fallback for a checkout that predates the split.
    """
    import json
    path = os.path.join(ROOT, "bench", "data", "discover.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            disc = json.load(fh)
    else:
        with open(os.path.join(ROOT, "bench", "results.json"), encoding="utf-8") as fh:
            disc = (json.load(fh).get("discovery") or {})
    control = disc.get("ct_control") or {}
    refused = control.get("refused")
    if isinstance(refused, bool):
        refused = {"certificate transparency": control.get("reason") or "refused"} if refused else {}
    return (disc.get("measured_at", "")[:10], bool(refused))


def request_ceiling() -> int:
    """One GET to the host, two unregistered probes, apex, www and the controls."""
    return 1 + 2 + 2 + discover.CONTROL_NAMES


def second_attempt_claims():
    """A negative answer gets a second attempt, and the page has to say how long it waits.

    The sentence is a claim about the code: the tool asks again before a negative decides a verdict,
    and it names the wait. Both come from engine.SECOND_ATTEMPT_DELAY, so changing the delay without
    changing the page fails here instead of leaving the page describing a tool that no longer exists.
    """
    from dangle import engine
    page_path = os.path.join(ROOT, "docs", "facts.html")
    if not os.path.exists(page_path):
        return []
    with open(page_path, encoding="utf-8") as fh:
        page = fh.read()
    seconds = engine.SECOND_ATTEMPT_DELAY
    if float(seconds) != int(seconds) or int(seconds) not in WORDS:
        return ["SECOND_ATTEMPT_DELAY is %r, which the page's sentence cannot state in words" % seconds]
    want = "a second attempt %s second%s later" % (WORDS[int(seconds)], "" if int(seconds) == 1 else "s")
    if want not in page:
        return ["docs/facts.html does not say \"%s\", which is what the engine does before a negative "
                "answer decides a verdict" % want]
    return []


def verify_claims():
    """The page's "measured day" sentence has to be the verify record's own numbers.

    It said "66 of 66 matched, 0 drifted" after a run that matched 65 and drifted 1. A nightly
    claim that is not read back from the record is a sentence that stays true only until a provider
    changes its mind, which is the event the sentence exists to report.
    """
    import json
    record = os.path.join(ROOT, "bench", "data", "fingerprints-verify.json")
    page_path = os.path.join(ROOT, "docs", "index.html")
    if not os.path.exists(record) or not os.path.exists(page_path):
        return []
    with open(record, encoding="utf-8") as fh:
        summary = (json.load(fh) or {}).get("summary") or {}
    with open(page_path, encoding="utf-8") as fh:
        page = fh.read()
    entries, matched = summary.get("entries"), summary.get("matched")
    drifted, unprobeable = summary.get("drifted"), summary.get("unprobeable")
    if None in (entries, matched, drifted, unprobeable):
        return []
    want = "%d of %d matched, %d drifted, %d unprobeable" % (matched, entries, drifted, unprobeable)
    problems = [] if want in page else ["docs/index.html does not say \"%s\" about the fingerprint "
                                        "verify record" % want]
    # Every page that states the verify result in prose, not just the one with a stat block: a
    # nightly red went stale in the prose while the number beside it was guarded, and the lesson is
    # only worth writing down if the guard covers the places a reader trusts.
    unreachable = summary.get("unreachable")
    for rel in ("README.md", os.path.join("docs", "facts.html")):
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        if "Fingerprint liveness" not in text and "drifted" not in text:
            continue
        for needle in ("%d drifted" % drifted, "%d unprobeable" % unprobeable,
                       "%d unreachable" % (unreachable or 0)):
            if needle not in text:
                problems.append("%s does not state \"%s\" from the verify record" % (rel, needle))
    return problems


def rescan_delta_claims():
    """Every host the delta record names has to be named on the page, with the same counts.

    The paragraph exists so a reader can tell a rule change from the internet moving under a
    record. A page that names three of the eleven, or the old counts, is worse than one that names
    none: it looks complete.
    """
    import json
    record = os.path.join(ROOT, "bench", "data", "rescan-delta.json")
    page_path = os.path.join(ROOT, "docs", "facts.html")
    if not os.path.exists(record) or not os.path.exists(page_path):
        return []
    with open(record, encoding="utf-8") as fh:
        doc = json.load(fh)
    with open(page_path, encoding="utf-8") as fh:
        page = fh.read()
    problems = []
    for change in doc.get("changed") or []:
        if change["host"] not in page:
            problems.append("docs/facts.html does not name %s, which the delta record says changed "
                            "from %s to %s" % (change["host"], change["before"], change["after"]))
    counts = (doc.get("counts") or {})
    for key in ("claimed", "not_a_candidate", "unverifiable"):
        before = (counts.get("before") or {}).get(key)
        after = (counts.get("after") or {}).get(key)
        if before is None or after is None:
            continue
        if ("%s became %s" % (before, after)) not in page:
            problems.append("docs/facts.html does not say %s became %s for %s" % (before, after, key))
    return problems


def scope_claims():
    """The page's chain-requirement bullet, against the record it cites.

    The sentence says the apex answers with addresses and no CNAME, that the tool calls it
    not_a_candidate for a named reason, and that the same provider behind a CNAME is a finding.
    Each of those is a field in bench/data/scope-probes.json, so a probe that starts answering
    differently fails here instead of leaving the page describing a tool that no longer exists.
    """
    import json
    rel = "docs/index.html"
    path = os.path.join(ROOT, rel)
    record = os.path.join(ROOT, "bench", "data", "scope-probes.json")
    if not os.path.exists(path) or not os.path.exists(record):
        return []
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if "bench/data/scope-probes.json" not in text:
        return []
    with open(record, encoding="utf-8") as fh:
        doc = json.load(fh)
    problems = []
    if not doc.get("address_only_is_invisible"):
        problems.append("%s says an address-only host is invisible; the record no longer shows it"
                        % rel)
    if not doc.get("same_provider_behind_a_cname_is_a_finding"):
        problems.append("%s says the same provider behind a CNAME is a finding; the record shows "
                        "otherwise" % rel)
    reason = doc.get("apex_reason")
    if reason and reason not in text:
        problems.append("%s does not name the reason the record gives (%s)" % (rel, reason))
    verdict = doc.get("apex_verdict")
    if verdict and ("<span class=\"mono\">%s</span>" % verdict) not in text:
        problems.append("%s does not state the apex verdict the record gives (%s)" % (rel, verdict))
    return problems


def main(argv=None) -> int:
    global ROOT
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=ROOT,
                    help="the repository to check (a case copies the pages and breaks a sentence)")
    args = ap.parse_args(argv)
    ROOT = os.path.abspath(args.root)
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
    date, refused = record_claims()
    for rel in PAGES:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path) or not date:
            continue
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        # Only the pages that talk about this record at all: facts.html renders the
        # same numbers without that paragraph, and a guard that demands a sentence
        # the page was never meant to carry fails on a correct page.
        if "bench/data/discover.json" not in text:
            continue
        if "run on %s" % date not in text:
            problems.append("%s does not date the measured-channel record (%s)" % (rel, date))
        says_refused = "control was refused" in text
        if refused and not says_refused:
            problems.append("%s does not say the certificate-transparency control was refused, and the "
                            "record it cites says it was" % rel)
        if not refused and says_refused:
            problems.append("%s says the certificate-transparency control was refused, and the record it "
                            "cites says it was answered" % rel)

    problems.extend(second_attempt_claims())
    problems.extend(scope_claims())
    problems.extend(rescan_delta_claims())
    problems.extend(verify_claims())

    for line in problems:
        print("FAIL: %s" % line, file=sys.stderr)
    if problems:
        return 1
    print("the prose limits match the code: %s requests before redirects, at most %d hops"
          % (WORDS.get(ceiling, ceiling), hops))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
