#!/usr/bin/env python3
"""Every measurement written as a sentence has to match the record it names.

check_page.py compares the page's figures against the records. It does not read the sentences, and
the sentences carry measurements: on 2026-12-29 three of them had drifted from the records they cite
(22 confirmed where the record said 24, 387 field hosts where the record said 388, 30 providers with
no name where the record said 29) and no guard could see it.

This holds each sentence to its record. The claim is written as a template with the keys in it, so a
record that moves turns this red instead of leaving the page quietly wrong.

    python3 scripts/check_page_prose.py [--page docs/index.html]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PAGES = [os.path.join(ROOT, "docs", "index.html"), os.path.join(ROOT, "docs", "facts.html")]

DISCOVER = "bench/data/discover.json"
COST = "bench/data/discover-cost.json"
WITH_TABLE = "bench/data/discover-with-table.json"
YIELD = "bench/data/walk-yield.json"
FOLDED = "bench/data/folded-estimate.json"
RETAKE = "bench/data/positive-retake.json"
UNDECIDED = "bench/data/undecided-reasons.json"
PRESENTED = "bench/data/tls-presented.json"
UNREACHED = "bench/data/unreached-targets.json"
RESOLUTION = "bench/data/resolution-stability.json"
DECIDABLE = "bench/data/fingerprint-decidable.json"
PINNED = "bench/data/fetch-via-doh.json"
VANTAGE = "bench/data/vantage.json"

# (record, [(name, key path)], sentence with {name} in it, what it means)
CLAIMS = [
    (DISCOVER, [("confirmed", ["positives", "confirmed"]), ("positives", ["positives", "hosts"])],
     "confirmed {confirmed} of the {positives} labelled positives",
     "the measured channel, with the fingerprint table emptied so nothing can be confirmed from it"),
    (DISCOVER, [("field", ["field", "hosts"]), ("field_confirmed", ["field", "confirmed"])],
     "{field_confirmed} of the {field} field hosts it completed",
     "the field corpus is real company subdomains; a confirmation there would be a false positive"),
    (DISCOVER, [("no_page", ["positives", "decisions", "no_unowned_page_measured"]),
                ("positives", ["positives", "hosts"])],
     "{no_page} of the {positives} had no unregistered-name page to measure",
     "a provider that answers nothing gives the measured channel nothing to compare"),
    (COST, [("hosts", ["hosts"]), ("table", ["table_requests"]),
            ("measured", ["measured_requests"]), ("extra", ["extra_requests"]),
            ("changed", ["verdicts_changed"])],
     "on {hosts} hosts - the first 6 positives and the first 6 field hosts - the table alone spent "
     "{table} HTTP requests and the measured channel spent {measured}, {extra} more, and it changed "
     "{changed} verdicts",
     "what the measured channel costs, counted rather than estimated"),
    (WITH_TABLE, [("by_measurement", ["positives", "confirmed"])],
     "the measured channel confirms {by_measurement}",
     "the same 66 hosts re-checked three days later, when the chains had moved"),
    (UNDECIDED, [("rows", ["rows"]), ("still", ["still_undecided"]),
                 ("tls", ["groups", "TLS verification failed at the provider", "count"]),
                 ("bot", ["groups", "provider answered with a bot challenge; nothing can be concluded",
                          "count"]),
                 ("timeout", ["groups", "the provider did not answer in time", "count"])],
     "{rows} rows the block called undecidable are still undecidable in {still} cases, and the reasons "
     "collapse to a few causes: {tls} failed TLS verification at the provider, {bot} were answered "
     "with a bot challenge, and {timeout} timed out",
     "the causes behind the undecidable rows, which the page used to state as a bare count"),
    (UNDECIDED, [("tls", ["groups", "TLS verification failed at the provider", "count"]),
                 ("bot", ["groups", "provider answered with a bot challenge; nothing can be concluded",
                          "count"]),
                 ("tls_provider", ["groups", "TLS verification failed at the provider", "providers",
                                   "azure-cloudapp"]),
                 ("bot_provider", ["groups",
                                   "provider answered with a bot challenge; nothing can be concluded",
                                   "providers", "zendesk"])],
     "The mass is not spread across the web: {tls_provider} of the TLS failures are at "
     "azure-cloudapp and {bot_provider} of the bot challenges are at zendesk",
     "two providers carry most of the undecidable block, which is a different statement from "
     "'the web is hard to read'"),
    (PRESENTED, [("not_named", ["groups", "the certificate does not name the host", "count"]),
                 ("rows", ["rows"]),
                 ("cloudvault", ["presented_names", "*.cloudvault.m-files.com"]),
                 ("testcloud", ["presented_names", "*.testcloud.m-files.com"])],
     "{not_named} of the {rows} rows present a certificate that does not name the host: "
     "{cloudvault} of them *.cloudvault.m-files.com and {testcloud} *.testcloud.m-files.com",
     "what the certificate the provider presents actually names, read without trusting it"),
    (PRESENTED, [("verifies", ["verifies_in_this_pass"]), ("no_handshake", ["no_handshake"])],
     "{verifies} rows verify in this pass, so the certificate is not what stops them, and "
     "{no_handshake} complete no handshake at all",
     "a cause that is re-taken rather than assumed: the TLS failure is not stable across passes"),
    (UNREACHED, [("noresolve", ["groups", "the CNAME target does not resolve", "count"]),
                 ("silent", ["groups", "the target resolves and nothing answers on 443", "count"]),
                 ("above", ["groups", "the target resolves and answers; the failure is above it",
                            "count"])],
     "{noresolve} end at a CNAME target that does not resolve at all, {silent} at a target that "
     "resolves and never answers on 443, and {above} at a target that answers, where the failure is "
     "somewhere above the target",
     "one step past the host for the rows that never reach a certificate, which is what separates a "
     "chain ending at nothing from a machine that is there and not serving"),
    (RESOLUTION, [("never", ["reasked_never_resolves"])],
     "{never} never give an address at all",
     "the names that do not answer at all when asked twenty times, not once"),
    (RESOLUTION, [("nxdomain", ["example", "nxdomain"]), ("attempts", ["example", "attempts"]),
                  ("disagree", ["doh", "undecided_that_disagree_between_attempts"]),
                  ("undecided", ["undecided", "hosts"]),
                  ("control", ["doh", "control_that_disagree_between_attempts"])],
     "{nxdomain} of {attempts} attempts answered NXDOMAIN and the rest answered NOERROR for one of "
     "those rows on 2026-12-29, and {disagree} of the {undecided} undecidable rows gave a different "
     "status on a second attempt, against {control} in the matching control",
     "the same question put to the resolver the tool actually uses, which is not the machine's"),
    (RESOLUTION, [("previous_disagree", ["previous", "undecided_that_disagree_between_attempts"]),
                  ("undecided", ["undecided", "hosts"]),
                  ("previous_control", ["previous", "control_that_disagree_between_attempts"])],
     "The count moves between passes - {previous_disagree} of {undecided} and {previous_control} of "
     "the control in the pass before this one",
     "the numbers move between passes; a measurement that hid that would be the reason it exists"),
    (DECIDABLE, [("undecidable", ["undecidable"]), ("entries", ["entries"])],
     "{undecidable} of the {entries} entries cannot be decided by the measured channel",
     "a third of the fingerprint table is inconclusive, which is a number worth stating on the page "
     "that admits things"),
    (PINNED, [("reached", ["reached"]), ("rows", ["row_count"])],
     "{reached} of the {rows} could be reached",
     "the fetch pinned to the address DoH gave, with the name kept in SNI and Host"),
    (PINNED, [("cert", ["certificate_failures"]), ("none", ["no_address_at_all"])],
     "they split into {cert} that presented a certificate not naming the host and {none} with no "
     "address at all",
     "what stopped each of those fetches; the split is this pass's, because the names flap"),
    (VANTAGE, [("differ", ["differ_in_observation"]), ("table", ["entries_in_table"]),
               ("here", ["here_matched_while_runner_differed"]), ("redirected", ["runner_redirected"])],
     "{differ} of the {table} entries answered the nightly's runner and this machine differently: "
     "{here} of those match the fingerprint when probed from here, and {redirected} of them answered "
     "the runner with a redirect",
     "the same entries probed from two vantages; a verdict that flips on the prober's IP is one a "
     "reader would act on"),
    (RETAKE, [("measured", ["measured_at"]), ("dangling", ["dangling"]), ("changed", ["changed"])],
     "Measured on 2026-12-24 over 66 names; re-checked on {when} (UTC), {changed} of the 66 had "
     "moved since the table was taken and {dangling} now read as dangling",
     "the positive set decays; the table is a same-day comparison, and this is how far the names "
     "have moved since. The two counts are separate facts about the same 66 hosts - how many moved, "
     "and how many read as dangling today - and adding them was the mistake this sentence used to "
     "make: 28 plus 46 on 66 hosts is not a partition",
     {"when": ("date", "measured"), "changed": ("count", "changed")}),
    (FOLDED, [("corpus", ["corpus_size"])],
     "what the {corpus} corpus domains would yield",
     "the corpus size the folded estimate is projected onto"),
    (YIELD, [("window", ["window"]), ("first_hosts", ["first_window", "hosts"]),
             ("first_candidates", ["first_window", "hosts_into_a_provider"]),
             ("last_hosts", ["last_window", "hosts"]),
             ("last_candidates", ["last_window", "hosts_into_a_provider"])],
     "the first {window} companies walked contributed {first_hosts} hostnames and {first_candidates} "
     "candidates, the last {window} contributed {last_hosts} and {last_candidates}",
     "the yield at the top and the bottom of the walk, which is what the walk was worth",
     {}),
    (WITH_TABLE, [("when", ["measured_at"])],
     "On the same 66 hosts re-checked on {when}, three days after they were generated",
     "the date of the re-check; a date is a claim about when a measurement was taken",
     {"when": ("date", "when")}),
]


def read_pages(paths):
    return " ".join(read_page(path) for path in paths)


def read_page(path):
    with open(path, encoding="utf-8") as fh:
        html = fh.read()
    text = re.sub(r"<script\b.*?</script>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<style\b.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)


def resolve(doc, keys):
    value = doc
    for key in keys:
        if isinstance(value, dict) and key in value:
            value = value[key]
        elif isinstance(value, list) and isinstance(key, int):
            value = value[key]
        else:
            raise KeyError(".".join(keys))
    return value


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--page", action="append", default=None)
    args = ap.parse_args(argv)
    text = read_pages(args.page or DEFAULT_PAGES)
    problems = []
    checked = 0
    for claim in CLAIMS:
        record, keys, template, meaning = claim[:4]
        derived = claim[4] if len(claim) > 4 else {}
        path = os.path.join(ROOT, record)
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            problems.append("%s: the record the sentence cites is missing or unreadable" % record)
            continue
        values = {}
        missing = False
        for name, key_path in keys:
            try:
                values[name] = resolve(doc, key_path)
            except KeyError:
                problems.append("%s: no %s for the sentence about %s"
                                % (record, ".".join(key_path), meaning))
                missing = True
        if missing:
            continue
        for name, derivation in derived.items():
            op, left = derivation[0], derivation[1]
            if op == "sum":
                values[name] = values[left] + values[derivation[2]]
            elif op == "date":
                values[name] = str(values[left])[:10]
            elif op == "count":
                values[name] = len(values[left])
            else:
                problems.append("%s: unknown derivation %r" % (record, op))
        sentence = template.format(**values)
        checked += 1
        if sentence not in text:
            # The record's sentence, not the page's: this prints what the record says so the fix is
            # a matter of copying it, and so a reader can see which side moved.
            shown = sentence if len(sentence) <= 200 else sentence[:200] + "..."
            problems.append("the page does not say: %r (from %s)" % (shown, record))
    for problem in problems:
        print("FAIL " + problem)
    if problems:
        return 1
    print("%d sentences about measurements match the records they cite" % checked)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
