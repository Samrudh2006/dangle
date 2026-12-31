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
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
PAGE = os.path.join(ROOT, "docs", "index.html")
RESULTS = os.path.join(ROOT, "bench", "results.json")
SCAN = os.path.join(ROOT, "bench", "data", "field-cnames.json")
DETECTION = os.path.join(ROOT, "bench", "data", "positive-detection.json")
DATA = os.path.join(ROOT, "bench", "data")


# A record the running self-test wants read instead of the file on disk. The self-test used to write
# its broken copy into the real artefact and restore it in a finally - which covers a normal exit and
# an exception, and not a kill. Measured fleet-wide on 2026-12-31: a harness killed at a timeout left
# a page reading "88 content rules" where HEAD says 87, and the next gate run read the tree the
# previous one had corrupted. A harness that never writes has no window to survive and no handler to
# get right.
OVERRIDES = {}


def record(name: str):
    """One bench/data record, or None. A claim whose record is missing is a claim with no source."""
    if name in OVERRIDES:
        return OVERRIDES[name]
    try:
        with open(os.path.join(DATA, name), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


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
        out.append(("bench/results.json /sensitivity/tools[]/rate (%s)" % tool["tool"], rate))
        out.append(("bench/results.json /sensitivity/tools[]/ci95[0] (%s)" % tool["tool"], low))
        out.append(("bench/results.json /sensitivity/tools[]/ci95[1] (%s)" % tool["tool"], high))
        # The whole row, as one claim: the tool's name, what it detected, its rate and both ends of
        # its interval. Held together because a row whose numbers each appear somewhere on the page
        # can still be a row that describes a different measurement.
        name = SHOWN.get(tool["tool"], tool["tool"])
        quiet = {t["tool"]: t for t in (results.get("quietness") or {}).get("tools") or []}
        q = quiet.get(tool["tool"])
        if q is not None:
            out.append(("bench/results.json /sensitivity/tools[] row (%s)" % tool["tool"],
                        "%s %d %s %s&ndash;%s%% %d %.1f%%"
                        % (name, tool["reported"], rate, low, high,
                           q["flagged"], q["rate"] * 100)))
        else:
            out.append(("bench/results.json /sensitivity/tools[] row (%s)" % tool["tool"],
                        "%s %d %s %s&ndash;%s%%" % (name, tool["reported"], rate, low, high)))
    fp = results.get("fingerprint_liveness") or {}
    if fp:
        out.append(("bench/results.json /fingerprint_liveness",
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
        out.append(("bench/data/field-cnames.json /scan/verdicts",
                    "claimed %d not a candidate %d unverifiable %d dead cname %d dangling %d"
                    % (verdicts.get("claimed", 0), verdicts.get("not_a_candidate", 0),
                       verdicts.get("unverifiable", 0), verdicts.get("dead_cname", 0),
                       verdicts.get("dangling", 0))))
    try:
        with open(DETECTION, encoding="utf-8") as fh:
            human = json.load(fh).get("candidates_needing_a_human")
    except (OSError, ValueError):
        human = None
    if human is not None:
        out.append(("bench/data/positive-detection.json /candidates_needing_a_human",
                    "%d more reported as candidates, not findings" % human))
    q = results.get("quietness") or {}
    if q.get("hosts"):
        out.append(("bench/results.json /quietness/hosts", str(q["hosts"])))

    # The field corpus and the sweep that built it: the page states how many corpus domains got
    # through before the free certificate-transparency source started refusing.
    sweep = record("sweep-state.json") or {}
    done = sweep.get("done") or {}
    if done:
        out.append(("bench/data/sweep-state.json /done (domains that completed)",
                    "the %d corpus domains that completed" % len(done)))

    # What the measured channel costs over the table alone, on the twelve hosts the page names.
    cost = record("discover-cost.json") or {}
    if cost.get("table_requests") is not None:
        out.append(("bench/data/discover-cost.json /table_requests /measured_requests "
                    "/extra_requests /verdicts_changed",
                    "on %d hosts - the first %d positives and the first %d field hosts - the table "
                    "alone spent %d HTTP requests and the measured channel spent %d, %d more, and it "
                    "changed %d verdicts"
                    % (cost["hosts"], cost["hosts"] // 2, cost["hosts"] // 2,
                       cost["table_requests"], cost["measured_requests"], cost["extra_requests"],
                       cost.get("verdicts_changed", 0))))

    # What the field hosts cost, and why. The page used to give a reason it had not measured - that
    # their chains end in their own zone - and the record says otherwise: two of the six chain to
    # pages.dev and to Akamai. The cause the record does measure is which part of the engine decided
    # them, so that is the cause the page states and the one held here.
    if cost.get("field") is not None:
        out.append(("bench/data/discover-cost.json /field and /rows[].measured.decided_by",
                    "The %d field hosts cost nothing extra: the fingerprint table decided all %d, so "
                    "the measured channel was never asked"
                    % (cost["field"], cost["field"])))

    # The measured channel with the shipped table in place, on the same 66 positives.
    with_table = (record("discover-with-table.json") or {}).get("positives") or {}
    if with_table.get("confirmed") is not None:
        out.append(("bench/data/discover-with-table.json /positives/confirmed",
                    "the measured channel confirms %d" % with_table["confirmed"]))

    # What the 66 positives looked like to --discover with the table off, by decision. The page
    # states two of those buckets and their sum, so all three come from here or none does.
    bare = (record("discover.json") or {}).get("positives") or {}
    dec = bare.get("decisions") or {}
    if dec:
        out.append(("bench/data/discover.json /positives/decisions/no_unowned_page_measured",
                    "%d of the 66 had no unregistered-name page to measure"
                    % dec.get("no_unowned_page_measured", 0)))
        other = sum(dec.get(k, 0) for k in ("host_differs_from_unowned_page", "unowned_page_unstable",
                                           "unregistered_name_answered_with_success",
                                           "unowned_page_was_a_server_error"))
        out.append(("bench/data/discover.json /positives/decisions (hosts whose page was not the "
                    "unregistered-name page)",
                    "%d hosts served something other than the unregistered-name page" % other))

    # The re-take three days on: how many of the 66 moved, and how many read as dangling today.
    retake = record("positive-retake.json") or {}
    if retake.get("changed") is not None:
        out.append(("bench/data/positive-retake.json /changed and /dangling",
                    "%d of the 66 had moved since the table was taken and %d now read as dangling"
                    % (len(retake["changed"]), retake.get("dangling", 0))))

    # The byte count of the Azure gateway 404 in the Huntington case study.
    azure = record("azure-gateway-404.json") or {}
    if azure.get("body_bytes") is not None:
        out.append(("bench/data/azure-gateway-404.json /body_bytes",
                    "returns a %d-byte %s %d"
                    % (azure["body_bytes"], azure.get("gateway", ""), azure.get("status", 0))))
    return out


def problems(text: str, results: dict) -> tuple:
    out = []
    _covered, uncovered = sentence_coverage(text, results)
    if len(uncovered) > UNCOVERED_SENTENCES_MAX:
        out.append("%d sentence(s) carry a number that no claim covers, over the ceiling of %d: a "
                   "number held by another sentence's claim is not held by its own"
                   % (len(uncovered), UNCOVERED_SENTENCES_MAX))
    claims = expected(results)
    for what, want in claims:
        if want not in text:
            out.append("the page does not state %s as %r, which is what the record says" % (what, want))
    return out, len(claims)


# How many visible numbers on the page this file does not yet hold. A number that is stated and
# held by nothing is the state this guard exists to remove, so the count is printed on every run and
# only goes down: raising it takes a commit that argues with this comment.
UNHELD_MAX = 0  # 2026-12-30: every number on the page is now a claim on a record, or declared prose.

# Sentences carrying a number that no claim covers, as prose. Coverage per number is not coverage per
# sentence: a wrong 3 in a sentence passes whenever another claim also produces a 3. This is the honest
# count on 2026-12-30 and it only goes down.
UNCOVERED_SENTENCES_MAX = 27


# Numbers the page carries as part of its meaning rather than as a claim about the product: a date,
# an HTTP status, a version, a section number, a viewport width. Declaring one is a judgement and the
# reason is the record of who made it - but a declaration is checkable in itself, because otherwise
# it becomes a skip with a nicer name. Each entry names its kind, and validate_declared() holds the
# token to what that kind means. Declaration is per token, not per occurrence: a new sentence using
# the same number inherits the declaration, so the reason says what the number is.
DECLARED = {
    "2026": ("year", "the year in every dated measurement on the page"),
    "12": ("month", "the month in every dated measurement on the page"),
    "24": ("day", "the day of the 2026-12-24 measurement the sensitivity table rests on"),
    "27": ("day", "the day of the 2026-12-27 re-check"),
    "28": ("day", "the day of the 2026-12-28 re-check"),
    "200": ("status", "an HTTP status: a name nobody registered answering 200"),
    "403": ("status", "an HTTP status: a provider refusing with 403"),
    "404": ("status", "an HTTP status: a provider answering 404"),
    "429": ("status", "an HTTP status: a provider rate-limiting"),
    "3.9": ("version", "a Python version the CI matrix runs"),
    "3.12": ("version", "a Python version the CI matrix runs"),
    "22.04": ("version", "the Ubuntu version the CI matrix runs"),
    "1440": ("viewport", "the viewport width the layout guard measures at"),
    "01": ("section", "a section number"), "02": ("section", "a section number"),
    "03": ("section", "a section number"), "04": ("section", "a section number"),
    "05": ("section", "a section number"), "06": ("section", "a section number"),
    "95": ("level", "the confidence level of every interval on the page"),
    "1.0": ("ratio", "a ratio the page states about its own normalisation"),
}


def validate_declared(text: str) -> list:
    """Every declaration has to hold on the page, or it is a skip with a nicer name."""
    out = []
    for token, (kind, reason) in sorted(DECLARED.items()):
        if not reason.strip():
            out.append("%s is declared with no reason" % token)
            continue
        if kind == "status":
            if not (token.isdigit() and 100 <= int(token) <= 599):
                out.append("%s is declared an HTTP status and is not one" % token)
        elif kind == "version":
            if not re.match(r"^\d+(\.\d+)+$", token):
                out.append("%s is declared a version and does not look like one" % token)
        elif kind == "section":
            if not re.match(r"^0\d$", token):
                out.append("%s is declared a section number and is not one" % token)
        elif kind == "viewport":
            if token not in ("390", "768", "1024", "1440"):
                out.append("%s is declared a viewport width and is not one the guards measure at"
                           % token)
        elif kind == "day":
            if not (token.isdigit() and 1 <= int(token) <= 31):
                out.append("%s is declared a day of the month and is not one" % token)
            elif ("-12-%02d" % int(token)) not in text:
                out.append("%s is declared a day of the month and no dated measurement on the page "
                           "carries it" % token)
        elif kind == "month":
            if not (token.isdigit() and 1 <= int(token) <= 12):
                out.append("%s is declared a month and is not one" % token)
        elif kind == "year":
            if not (token.isdigit() and 2000 <= int(token) <= 2100):
                out.append("%s is declared a year and is not one" % token)
        elif kind == "level":
            if token not in ("90", "95", "99"):
                out.append("%s is declared a confidence level and is not one" % token)
        elif kind == "ratio":
            try:
                float(token)
            except ValueError:
                out.append("%s is declared a ratio and is not a number" % token)
        else:
            out.append("%s is declared with an unknown kind %r" % (token, kind))
    return out


SPLIT = ",-\u2013\u2014."  # a number cut in two by one of these is not two claims


def visible_numbers(text: str) -> set:
    """Every number the page shows, counted once.

    A separator inside a number - a thousands comma, a decimal point, a range dash - must not
    manufacture a second claim out of the first one's tail. The guard once reported 25 and 25.8 for
    one rate, and a made-up item on an unheld list is the same fault as a guard that only ever agrees
    with its author: the check generated work instead of finding it. So a token that has a digit on
    the far side of a single separator is half of another token and is dropped, and halves_only()
    asserts that no pair of emitted numbers can sit that close.
    """
    found, out = list(re.finditer(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)(?![\w]|\.\d)", text)), set()
    for m in found:
        a, b = m.start(), m.end()
        head = a >= 2 and text[a - 1] in SPLIT and text[a - 2].isdigit()
        tail = b + 1 < len(text) and text[b] in SPLIT and text[b + 1].isdigit()
        if head or tail:
            continue
        out.add(m.group(1).replace(",", ""))
    return out


def _spans(text: str) -> list:
    return [(m.start(), m.end(), m.group(1)) for m in
            re.finditer(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)(?![\w]|\.\d)", text)]


def halves_only(text: str) -> list:
    """Any pair of numbers the tokenizer emits that one separator apart - the whole class, not one shape.

    Three shapes cut a number in two: a thousands comma (1,543), a range dash (3-5), a decimal point
    (25.8). Asserting on the adjacency catches all three at once, so a fourth shape has to be added
    deliberately rather than found in production.
    """
    spans = _spans(text)
    emitted = [(a, b) for a, b, tok in spans if tok.replace(",", "") in visible_numbers(text)]
    bad = []
    for (a1, b1), (a2, b2) in zip(emitted, emitted[1:]):
        if b1 == a2 and text[b1] in SPLIT:
            bad.append(text[a1:b2])
    return bad


def partition_problems(results: dict) -> list:
    """Every count the page reaches by adding parts has to show the parts are a partition.

    Two numbers out of one record look like two halves of a whole, and that is how the page came to
    say "28 still read the same way and 46 have moved" about 66 hosts: 28 was a subset of the 46.
    A sum is only a claim when the record also states the whole - a total, a remainder, or buckets
    that add up - so the whole is asserted here rather than assumed at the sentence.
    """
    out = []
    fp = results.get("fingerprint_liveness") or {}
    if fp:
        buckets = ("matched", "drifted", "unreachable", "unprobeable", "not_probed_from_here",
                   "mismatched")
        got = sum(fp.get(k, 0) for k in buckets)
        if got != fp.get("entries"):
            out.append("bench/results.json /fingerprint_liveness: its buckets sum to %d, not its %d "
                       "entries, so the page's split of them is not a partition" % (got, fp.get("entries")))
    pos = (record("discover.json") or {}).get("positives") or {}
    dec = pos.get("decisions") or {}
    if dec and pos.get("hosts"):
        got = sum(dec.values())
        if got != pos["hosts"]:
            out.append("bench/data/discover.json /positives/decisions: the buckets sum to %d, not "
                       "its %d hosts, so the page cannot add four of them into one count"
                       % (got, pos["hosts"]))
    return out


def cause_problems() -> list:
    """A reason the page gives for a number has to be the reason the record measures.

    "The 6 field hosts cost nothing extra, because their chains end in their own zone" was a cause
    nobody had checked. Two of the six chain into pages.dev and Akamai, so the sentence was false
    about the thing it named. What the record does say is which part of the engine decided each host,
    and that is now both the page's sentence and this check: if any field host were decided by the
    measured channel, or cost anything extra, the page's reason would stop being true and the guard
    has to say so rather than let the sentence stand.
    """
    cost = record("discover-cost.json") or {}
    field = [r for r in cost.get("rows") or [] if r.get("corpus") == "field"]
    if not field:
        return []
    out = []
    for row in field:
        by = (row.get("measured") or {}).get("decided_by")
        if by != "fingerprint":
            out.append("bench/data/discover-cost.json: %s was decided by %r, not by the fingerprint "
                       "table, so the page's reason for the field hosts costing nothing is false"
                       % (row.get("host"), by))
        if row.get("extra_requests"):
            out.append("bench/data/discover-cost.json: %s cost %d extra request(s), so the page's "
                       "\"cost nothing extra\" is false" % (row.get("host"), row["extra_requests"]))
    if cost.get("field") != len(field):
        out.append("bench/data/discover-cost.json: /field says %r but %d rows are labelled field"
                   % (cost.get("field"), len(field)))
    return out


def sentence_coverage(text: str, results: dict) -> tuple:
    """(sentences a claim covers, sentences carrying a number that no claim covers).

    Coverage per number is not coverage per sentence, and the difference is the fault this file
    exists to catch one level up. A claim holds a token, so a sentence that states a wrong 3 passes
    whenever some other claim also produces a 3 - the number is held, the sentence is not. Counting
    sentences makes that visible: today 18 of 45 sentences carrying a number are a claim's own
    sentence, and the other 27 are prose a person wrote. The count is printed and capped rather than
    declared clean, because it is the honest state and it can only go down.
    """
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]
    carrying = [part for part in sentences if re.search(r"\d", part)]
    claims = [want for _what, want in expected(results)]
    covered = [part for part in carrying if any(want in part for want in claims)]
    return covered, [part for part in carrying if part not in covered]


def coverage(text: str, results: dict) -> tuple:
    """(held tokens, unheld tokens) - what the claims actually cover on the page."""
    held = set()
    for _what, want in expected(results):
        held |= visible_numbers(want)
    seen = visible_numbers(text)
    return seen & held, seen - held - set(DECLARED)


def check(text: str, results: dict) -> int:
    out, count = problems(text, results)
    covered, unheld = coverage(text, results)
    out = out + validate_declared(text)
    out = out + partition_problems(results)
    out = out + cause_problems()
    out = out + ["%s is one number split in two by a separator, not two claims" % pair
                 for pair in halves_only(text)]
    for line in out:
        print("  FAIL " + line)
    covered_sentences, uncovered_sentences = sentence_coverage(text, results)
    print("landing sentences: %d of %d carrying a number are a claim's own sentence, %d are prose "
          "(max %d)"
          % (len(covered_sentences), len(covered_sentences) + len(uncovered_sentences),
             len(uncovered_sentences), UNCOVERED_SENTENCES_MAX))
    print("landing numbers: %d claim(s) held; %d of %d visible number(s) covered, %d declared as "
          "prose, %d unheld (max %d)"
          % (count, len(covered), len(covered) + len(unheld) + len(set(DECLARED) & visible_numbers(text)),
             len(set(DECLARED) & visible_numbers(text)), len(unheld), UNHELD_MAX))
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
    # Assert on the record path, not on the label's prose: the labels now carry file and key, and a
    # test that greps wording breaks silently the next time the wording is improved.
    if not any("/sensitivity/tools[]/rate" in line for line in out):
        print("self-test: a record that moved was accepted")
        return 1
    print("self-test: a record that moves is refused, because %s" % out[0])
    for text, want in (("1,543 hosts", {"1543"}), ("between 3-5 providers", set()),
                       ("a rate of 25.8% here", {"25.8"}), ("66 names", {"66"})):
        got = visible_numbers(text)
        if got != want:
            print("self-test: %r counted as %s, not %s" % (text, sorted(got), sorted(want)))
            return 1
    for text in ("1,543 hosts", "between 3-5 providers", "a rate of 25.8% here"):
        if halves_only(text):
            print("self-test: %r still emits two halves of one number: %s" % (text, halves_only(text)))
            return 1
    if partition_problems(results):
        print("self-test: the committed records do not partition: %s" % partition_problems(results)[0])
        return 1
    broken = json.loads(json.dumps(results))
    broken["fingerprint_liveness"]["matched"] += 1  # now the buckets sum to one more than entries
    if not any("fingerprint_liveness" in line for line in partition_problems(broken)):
        print("self-test: a record whose buckets no longer add up to its total was accepted")
        return 1
    print("self-test: the committed records partition, and a bucket that breaks the total is refused")
    if cause_problems():
        print("self-test: the committed record does not support the page's reason: %s"
              % cause_problems()[0])
        return 1
    real_cost = record("discover-cost.json") or {}
    broken_cost = json.loads(json.dumps(real_cost))
    for row in broken_cost["rows"]:
        if row.get("corpus") == "field":
            row["measured"]["decided_by"] = "differential"
            break
    OVERRIDES["discover-cost.json"] = broken_cost
    try:
        caught = cause_problems()
    finally:
        OVERRIDES.pop("discover-cost.json", None)
    if not any("decided by" in line for line in caught):
        print("self-test: a field host decided by something other than the fingerprint table was "
              "accepted, so the page's reason is unguarded")
        return 1
    print("self-test: a field host decided by another part of the engine is refused, and the record "
          "on disk was never touched")
    print("self-test: 1,543 and 3-5 and 25.8% each count once, and no pair sits one separator apart")
    # The sentence ceiling has to be able to fail, or it is a number printed for nobody.
    global UNCOVERED_SENTENCES_MAX
    real_ceiling = UNCOVERED_SENTENCES_MAX
    try:
        UNCOVERED_SENTENCES_MAX = -1
        out, _ = problems(text, results)
        if not any("no claim covers" in line for line in out):
            print("self-test: a sentence ceiling of -1 was accepted, so the sentence count is not "
                  "checked at all")
            return 1
    finally:
        UNCOVERED_SENTENCES_MAX = real_ceiling
    print("self-test: the sentence ceiling refuses a count over it, and is put back")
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
