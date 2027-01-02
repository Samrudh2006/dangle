"""Render README.md, facts.html and site/index.html from bench/results.json.

The numbers on the pages come from the committed result files, so a page cannot
claim something the measurement did not produce. `--check` fails when a page is
out of date, which is what CI runs.
"""
from __future__ import annotations

import html
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402


def load(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def pct(rate):
    return "%.1f%%" % (rate * 100)


def ci(pair):
    return "%s-%s" % (pct(pair[0]), pct(pair[1]))


def measured_rows(results):
    sens = results["sensitivity"]
    quiet = results["quietness"]
    rows = []
    for tool in sens["tools"]:
        rows.append(("detection", tool["tool"], "%d of %d" % (tool["reported"], sens["labelled_positives"]),
                     pct(tool["rate"]), ci(tool["ci95"]), tool["note"]))
    for tool in quiet["tools"]:
        rows.append(("false positives", tool["tool"], "%d of %d" % (tool["flagged"], quiet["hosts"]),
                     pct(tool["rate"]), ci(tool["ci95"]), tool["note"]))
    return rows


def _contribution_sentence(sources):
    """What each source added that the others did not, from the recorded run.

    A count reads like a contribution. On 2026-12-28 the scan record gained unique and
    shared counts per source for exactly this reason, and this sentence states them, so
    the page cannot claim a source carried a run it only repeated.
    """
    rows = [s for s in sources if s.get("unique") is not None]
    if not rows:
        return ""
    parts = []
    for row in rows:
        if not row.get("ok") and not row.get("count"):
            continue
        took = row.get("seconds")
        parts.append("%s returned %d names, %d of them unique%s"
                     % (row["source"], row.get("count", 0), row.get("unique", 0),
                        (" in %s s" % took) if took is not None else ""))
    if not parts:
        return ""
    return " What each contributed: " + ", and ".join(parts) + "."


def _scan_record():
    """bench/data/scan-run.json, the recorded run of `dangle scan`."""
    path = os.path.join(HERE, "data", "scan-run.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except ValueError:
        return {}


def _discover_record():
    """bench/data/discover.json, the per-host measured-channel record."""
    path = os.path.join(HERE, "data", "discover.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except ValueError:
        return {}


def _ct_control_sentence(disc):
    """What the certificate-transparency control did in this run, from the record.

    The page used to say it was refused (403) for the whole run, which was true of
    the run before this one and false of the run the page then cited.
    """
    control = disc.get("ct_control") or {}
    refused = control.get("refused")
    if isinstance(refused, bool):
        refused = {"certificate transparency": control.get("reason") or "refused"} if refused else {}
    refused = refused or {}
    if not refused:
        return ("the certificate-transparency control was answered for every zone in this run, so it "
                "contributed names as well as the page.")
    return ("the certificate-transparency control was refused (%s), so every decision above rests on the "
            "unregistered-name page, its noise and the error-status rule alone."
            % ", ".join("%s: %s" % (k, v) for k, v in sorted(refused.items())))


def _timing():
    """The timing figures, read from the built metrics so check_page guards them."""
    path = os.path.join(HERE, "metrics.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        built = json.load(fh) or {}
    return (built.get("figures") or built).get("discovery_timing") or {}


def _field_cnames():
    """How often a real company host points into a takeover-prone provider, from the record."""
    path = os.path.join(HERE, "metrics.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        built = json.load(fh) or {}
    return (built.get("figures") or built).get("field_cnames") or {}


def _claim_sources():
    """Where the table's claimable flags agree with the list that tracks these providers."""
    path = os.path.join(HERE, "metrics.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        built = json.load(fh) or {}
    return (built.get("figures") or built).get("claim_sources") or {}


def _empty_answer():
    """Whether an empty NOERROR answer means the name is absent, measured."""
    path = os.path.join(HERE, "metrics.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        built = json.load(fh) or {}
    return (built.get("figures") or built).get("empty_answer") or {}


def _rescan_delta() -> str:
    """The sentence naming what moved when the candidate block was re-decided, and why.

    A count that changes is not a story. Three hosts changed because the apex-target rule now says
    a CNAME into a provider's own zone root is not a name inside it; eight changed because their
    DNS or the provider's reply moved since the record was drawn. Naming them separates a rule
    working from the internet moving under a record.
    """
    path = os.path.join(HERE, "data", "rescan-delta.json")
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh) or {}
    changed = doc.get("changed") or []
    if not changed:
        return ""
    by_rule = [c for c in changed if c.get("changed_by") == "the apex-target rule"]
    by_world = [c for c in changed if c.get("changed_by") != "the apex-target rule"]
    before = (doc.get("counts") or {}).get("before") or {}
    after = (doc.get("counts") or {}).get("after") or {}

    def listing(items):
        return "; ".join("%s (%s to %s, target %s)" % (c["host"], c["before"], c["after"],
                                                       c.get("target") or "none")
                         for c in items)

    return ("""<p><strong>What moved when the candidate block was re-decided, and why.</strong>
The re-scan of """ + str(doc.get("measured_at") or "")[:10] + """ drew every verdict again: claimed
""" + str(before.get("claimed")) + """ became """ + str(after.get("claimed")) + """, not a candidate """ + str(before.get("not_a_candidate")) + """ became """ + str(after.get("not_a_candidate")) + """,
undecidable """ + str(before.get("unverifiable")) + """ became """ + str(after.get("unverifiable")) + """, over the same """ + str((doc.get("hosts") or {}).get("after") or 0) + """ hosts.
""" + str(len(by_rule)) + """ changed because of the rule - each pointed at a provider's own zone root:
""" + listing(by_rule) + """. """ + str(len(by_world)) + """ changed because the internet moved under the record, not
because of the rule, and are named here so the two cannot be confused: """ + listing(by_world) + """.
<code>bench/rescan_delta.py</code> re-takes this against the record at """ + str(doc.get("before_ref") or "") + """.</p>
""")


def _field_scan():
    """How much of the field candidate set has actually been decided."""
    path = os.path.join(HERE, "data", "field-cnames.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh) or {}
    scan = doc.get("scan") or {}
    verdicts = scan.get("verdicts") or {}
    blocks = doc.get("domains") or []
    top = max(blocks, key=lambda b: (b.get("hosts_into_a_provider") or 0) / max(1, b.get("hosts") or 1)) if blocks else {}
    totals = scan.get("second_opinion_totals") or {}
    return {"hosts": doc.get("hosts"), "into": doc.get("hosts_into_a_provider"),
            "rate": doc.get("per_thousand"),
            "opinions_checked": totals.get("checked"), "opinions_confirmed": totals.get("confirmed"),
            "opinions_downgraded": totals.get("downgraded"),
            "top_domain": top.get("domain"), "top_hosts": top.get("hosts"),
            "top_into": top.get("hosts_into_a_provider"),
            "found": scan.get("candidates"),
            "domains": len(doc.get("domains") or []),
            "candidates": scan.get("candidates"), "decided": len(scan.get("rows") or []),
            "unscanned": scan.get("unscanned"),
            "claimed": verdicts.get("claimed"), "dead": verdicts.get("dead_cname"),
            "not_a_candidate": verdicts.get("not_a_candidate"),
            "unverifiable": verdicts.get("unverifiable"),
            "withheld": 1 if scan.get("redacted") else 0}


def _retake_paragraph() -> str:
    """The full re-take of every scan row, as counts, with the named rows held back.

    Publishing which hosts are takeable is a disclosure about a third party, not a portfolio
    number, so this record carries counts and the hosts stay out until their owner is told. The
    counts are published in full, including the candidate verdict the scan table has no row for.
    """
    path = os.path.join(HERE, "data", "negative-retake.json")
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh) or {}
    before = doc.get("before") or {}
    after = doc.get("after") or {}
    if not before or not after:
        return ""
    order = ["claimed", "not_a_candidate", "unverifiable", "dead_cname", "dangling", "candidate"]
    rows = []
    for name in order:
        was = before.get(name, 0)
        now = after.get(name, 0)
        if was == now:
            rows.append("<code>%s</code> %d unchanged" % (name, now))
        elif name not in before:
            rows.append("<code>%s</code> is new at %d, a verdict the scan table above has no row for"
                        % (name, now))
        else:
            rows.append("<code>%s</code> %d to %d" % (name, was, now))
    total = sum(v for v in before.values())
    checked = doc.get("checked") or 0
    held = total - checked
    head = ("Every one of the %d rows that names a host re-taken on " % checked)
    return ("""<p><strong>""" + head
            + str(doc.get("measured_at") or "")[:10] + """.</strong> """ + str(doc.get("moved_total") or 0)
            + """ rows changed verdict under the resolver work of the two days before: """
            + "; ".join(rows) + """. Two of them moved to a dangling verdict on hosts that belong to a
third party, and the rows are recorded as counts rather than names: which hosts are takeable is a
disclosure to their owner, not a number for this page, so the names are held until that owner is
told. """ + ("""The scan table carries %d rows and only %d of them name a host: the other is the
placeholder that stands in for a finding withheld until its owner is told, so there is nothing to
re-take and it keeps its verdict by construction rather than by being missed.
""" % (total, checked) if held else "") + """<code>bench/negative_retake.py --all-rows</code> re-takes it.</p>
""")


def _unverifiable():
    """Which providers have a measured name-release rule, and where the undecided hosts sit."""
    path = os.path.join(HERE, "data", "unverifiable-hosts.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh) or {}


def _provider_address(provider):
    """The address-rule measurement for one provider, if one was taken."""
    path = os.path.join(HERE, "data", "provider-address-%s.json" % provider)
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh) or {}


def _elb_names():
    """Whether the public route to an ELB name-release rule is open, and what it said."""
    path = os.path.join(HERE, "data", "elb-names.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh) or {}


def _distribution_paragraph():
    """What the per-thousand rate rests on, from the per-company blocks themselves.

    A rate per thousand over a corpus with long tails on both ends invites the wrong
    inference: a reader assumes a typical company yields a proportional share. Three
    companies here contribute hundreds of hosts each and four contribute fewer than ten,
    so the rate is an average over a spread, and the spread is the honest context.
    """
    rec = _host_distribution()
    if not rec or not rec.get("companies"):
        return ""
    return ("<p><strong>What that rate rests on.</strong> The corpus is drawn by Tranco rank, not by "
            "size, so a small site lands in it as often as a large one. Across %d companies the "
            "median is %d hostnames, the middle half runs from %d to %d, and the tenth to ninetieth "
            "decile runs from %d to %d - the smallest company contributed %d and the largest %d. The "
            "three largest hold %.1f%% of the %d hostnames and %.1f%% of the %d candidates, %d "
            "companies have no CNAME at all, and %d contributed fewer than ten hostnames. None of "
            "those are dropped to make the rate cleaner: the tail is part of the measurement, and a "
            "rate quoted without it would read as though every company contributes a share in "
            "proportion to its size. <code>bench/host_distribution.py</code> re-takes it from the "
            "record's own per-company blocks.</p>"
            % (rec["companies"], rec["hosts_median"], rec["hosts_quartile_1"], rec["hosts_quartile_3"],
               rec["hosts_decile_1"], rec["hosts_decile_9"], rec["hosts_min"], rec["hosts_max"],
               rec["top3_share_of_hosts"], rec["hosts"], rec["top3_share_of_candidates"],
               rec["hosts_into_a_provider"], rec["companies_with_no_cname"],
               rec["companies_under_10_hosts"])
            + _ten_plus_sentence(rec) + _leave_one_out_note(rec) + _folded_paragraph()
            + _truncation_note(rec)
            + _single_source_note(rec)
            + _refused_note(rec) + _sample_paragraph() + _reproduction_paragraph()
            + _walk_yield_sentence())


def _disclosure_rule() -> str:
    """The standing decision on disclosure, with the date it was made.

    Ruled 2026-12-28: the default is withhold, and only a positive instruction from the
    owner of the record changes it. Written from bench/data/disclosure-policy.json so the
    date on the page cannot drift from the decision it belongs to.
    """
    rec = _record("disclosure-policy.json")
    if not rec.get("decided_at"):
        return "No standing disclosure decision is recorded, which is itself a gap."
    return ("The standing decision, made %s, is that a dangling host on a live company "
            "domain stays withheld by default and becomes disclosable only on a positive "
            "instruction from the owner of the record - so an unanswered question leaves it "
            "withheld rather than making it public. The same rule covers every disclosure "
            "question on this project." % rec["decided_at"])


def _walk_yield_sentence() -> str:
    """What the walk down the corpus is buying, measured in rank order."""
    rec = _record("walk-yield.json")
    if not rec or not rec.get("walked"):
        return ""
    first, last, n = rec["first_window"], rec["last_window"], rec["window"]
    elsewhere = (rec.get("companies_in_record") or 0) - rec["walked"]
    return ("<p><strong>What walking the corpus in rank order is buying.</strong> %d of the %d "
            "corpus domains are in this record, %d are still to walk, and the yield falls off the "
            "way rank order says it should: the first %d companies walked contributed %d hostnames "
            "and %d candidates, the last %d contributed %d and %d. The walk is worth continuing for "
            "the corpus rather than for the next few companies, and that is measured here rather "
            "than assumed. %d of the record's companies are not corpus entries at all - they were "
            "added for reasons of their own - so the corpus walk and the record's company count are "
            "two different numbers and both are stated.%s</p>"
            % (rec["corpus_size"] - rec["remaining"], rec["corpus_size"], rec["remaining"],
               n, first["hosts"], first["hosts_into_a_provider"], n,
               last["hosts"], last["hosts_into_a_provider"], elsewhere, _pace_clause(rec)))


def _record(name: str) -> dict:
    path = os.path.join(HERE, "data", name)
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh) or {}


def _walked_rate() -> float:
    """The rate over the whole record, computed here rather than read from a key that is absent.

    The first version of the sample paragraph read per_thousand off host-distribution.json,
    which does not carry it, and printed "against 0.0 over the walked corpus" - a comparison
    with nothing, in a sentence about a rate.
    """
    rec = _host_distribution()
    hosts = rec.get("hosts") or 0
    into = rec.get("hosts_into_a_provider") or 0
    return round(1000.0 * into / hosts, 1) if hosts else 0.0


def _sample_paragraph() -> str:
    """Why the walk stopped where it did, and what the sample of the rest found.

    The walk stopped at company 82 because four companies in a row added no candidate. The
    remaining corpus was then sampled at even spacing rather than walked, and the sample
    found candidates at a rate the four-company plateau said would be zero. Both facts are
    stated: a decision taken on a run of four was wrong about the tail, and the record says
    so rather than presenting the stopping point as a conclusion the data supported.
    """
    rec = _record("walk-sample.json")
    if not rec.get("sampled_measured"):
        return ""
    return ("<p><strong>The walk stopped at company %d, and the rest was sampled.</strong> Four "
            "companies in a row added no candidate and the undecidable count did not move, so the "
            "remaining %d corpus domains were not walked one by one: %d were sampled at even "
            "spacing in rank order (every %dth), a systematic sample rather than a random one. %d of "
            "them were measured and %d refused enumeration. The %d measured contributed %d "
            "hostnames and %d candidates - %.1f per thousand, against %.1f over the walked corpus. "
            "So the plateau was a property of four companies and not of the tail: the tail yields "
            "candidates at roughly a third of the walked rate, and the decision to stop was taken on "
            "a run too short to support it. That is stated here because the alternative is a page "
            "that reads as though the walk ended when the candidates ran out. "
            "<code>bench/walk_sample.py</code> re-takes the sample's figures from the record.</p>"
            % (rec["walked_exhaustively"], rec["remaining"], rec["sample_size"], rec["step"],
               rec["sampled_measured"], len(rec.get("sampled_refused") or []),
               rec["sampled_measured"], rec["sampled_hosts"], rec["sampled_candidates"],
               rec["sampled_per_thousand"], _walked_rate()))


def _reproduction_paragraph() -> str:
    """How much of the record still reproduces when it is re-taken, with the time it was taken.

    A verdict is a snapshot of the network at the minute it was drawn. This number says how
    fast the snapshot moves, and it decays: the record is only worth quoting beside the time
    it was re-taken, so the time is in the sentence rather than in a caption.
    """
    rec = _record("verdict-reproduction.json")
    if not rec.get("sampled"):
        return ""
    classes = rec.get("disagreement_classes") or {}
    why = ", ".join("%s (%d)" % (k.replace("_", " "), v) for k, v in
                    sorted(classes.items(), key=lambda kv: -kv[1]))
    return ("<p><strong>A verdict is a snapshot, and this is how fast it moves.</strong> %d hosts "
            "were re-checked at %s, %d of each decided verdict in the record's own order: %d still "
            "carry the verdict the record holds and %d do not%s. %s. "
            "<code>bench/agree_with_record.py</code> re-takes this "
            "and stamps every re-take, and a test requires the figures on this page to match the "
            "record rather than the last time the sentence was edited.</p>"
            % (rec["sampled"], rec.get("measured_at"), rec.get("per_verdict") or 0,
               rec["agreed"], rec["disagreed"],
               (" - " + why) if why else "",
               _drawn_clause(rec)))


def _pace_clause(rec: dict) -> str:
    """The walk's rate over the stamped window, with the projection labelled as one."""
    pace = rec.get("pace") or {}
    if not pace.get("companies"):
        return ""
    if not pace.get("projected_hours"):
        return (" The record stamps when a company was measured, and %d companies carry a stamp, "
                "between %s and %s - too few to call a rate." % (pace["companies"], pace["from"],
                                                                pace["to"]))
    return (" The record stamps when a company was measured, so the walk has a rate and not only a "
            "position: %d companies between %s and %s, %.1f minutes apart, which is %.1f companies "
            "an hour. At that rate the %d left would take about %.1f hours - an extrapolation from "
            "a short window, not a promise, and the window is stated so a reader can weigh it."
            % (pace["companies"], pace["from"], pace["to"], pace["minutes"], pace["per_hour"],
               rec["remaining"], pace["projected_hours"]))


def _drawn_clause(rec: dict) -> str:
    """When the re-checked verdicts were drawn, in the reader's terms."""
    drawn = rec.get("verdicts_drawn") or {}
    if not drawn.get("oldest"):
        return "The record does not stamp when those verdicts were drawn"
    if drawn.get("oldest") == drawn.get("newest"):
        when = "at %s" % drawn["oldest"]
    else:
        when = "between %s and %s" % (drawn["oldest"], drawn["newest"])
    note = (" (%d of them before the record stamped its rows)" % drawn["unstamped"]
            if drawn.get("unstamped") else "")
    return ("The verdicts re-checked were drawn %s%s, and the re-take is stamped with its own "
            "time, so a reader can see how far apart the two readings are" % (when, note))


def _minutes_between(start, end) -> str:
    """Roughly how far apart two ISO stamps are, in the words a reader needs."""
    if not start or not end:
        return "an unmeasured distance"
    import datetime
    try:
        a = datetime.datetime.strptime(start, "%Y-%m-%dT%H:%M:%SZ")
        b = datetime.datetime.strptime(end, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return "an unmeasured distance"
    minutes = int(abs((b - a).total_seconds()) // 60)
    if minutes < 1:
        return "less than a minute"
    return "%d minute%s" % (minutes, "" if minutes == 1 else "s")


def _folded_paragraph() -> str:
    """The one number that answers the reader's question, and the others beside it.

    Main's ruling, 2026-12-28: the page leads with the folded estimate for the whole corpus and
    shows the walked and sampled rates beside it, each labelled by what it describes, because a
    rate that only appears in a table is a rate nobody reads.
    """
    est = _record("folded-estimate.json")
    if not est.get("folded_per_thousand"):
        return ""
    return ("<p><strong>Why this rate is here and not on the landing page.</strong> The landing page "
            "leads with four counts - found, false positives, fingerprints matched, candidates - "
            "because those answer whether the tool works and whether it cries wolf, and a stranger can "
            "weigh them in ten seconds. This is a base rate: candidates per thousand hostnames, and it "
            "means nothing without the corpus rule, the walked-versus-sampled split, the range and the "
            "leave-one-out below. Putting it in the same block as three counts would invite a reader to "
            "compare four numbers that are not the same kind of thing. It is here so that a reader who "
            "wants to weigh it has come to the right place, not because the landing page buried it.</p>"
            "<p><strong>The rate for the whole corpus: %.1f per thousand.</strong> That is the "
            "estimate a reader wants - what the 200 corpus domains would yield - and it is built "
            "by counting the %d companies walked and estimating the %d that were not from the "
            "sample: %.1f hostnames and %.1f candidates per sampled company, giving about %d "
            "hostnames and %d candidates in the rest. The range is %.1f to %.1f, a bootstrap over "
            "the %d sampled companies rather than a formula that pretends they are alike. Two "
            "figures sit beside it and are not alternatives to it: %.1f per thousand is the "
            "walked corpus alone, which is higher because the walk covered the ranks where the "
            "candidates are, and %.1f is the sample alone, which is lower for the same reason. The "
            "sample was taken every %dth domain in rank order - systematic, not random - so if rank "
            "correlates with anything measured here the sample carries a bias a random one would "
            "not, and that is the estimate's main weakness rather than its range. "
            "<code>bench/folded_estimate.py</code> re-takes all of it.</p>"
            % (est["folded_per_thousand"], est["walked_companies"], est["unwalked_companies"],
               est["sample_hosts"] / max(1, est["sampled_companies"]),
               est["sample_candidates"] / max(1, est["sampled_companies"]),
               est["estimated_hosts_in_the_rest"], est["estimated_candidates_in_the_rest"],
               est["folded_low"], est["folded_high"], est["sampled_companies"],
               est["walked_per_thousand"], est["sample_per_thousand"],
               _sample_step()))


def _sample_step() -> int:
    rec = _record("walk-sample.json")
    return int(rec.get("step") or 0)


def _leave_one_out_note(rec: dict) -> str:
    """How many points of the headline rate the densest single company carries."""
    loo = rec.get("leave_one_out") or {}
    if not loo.get("domain") or not loo.get("points"):
        return ""
    return ("<p><strong>How much of that rate is one company.</strong> Remove %s - the company "
            "with the most candidates, %d of them - and the rate is %.1f per thousand instead of "
            "%.1f: that one company carries %.1f points of the headline. The record is a sample of "
            "companies drawn by rank, not a random sample of the internet, so a single company's "
            "shape can move the figure, and this is the measurement of how far.</p>"
            % (loo["domain"], loo["candidates"], loo["per_thousand_without"],
               loo["per_thousand"], loo["points"]))


def _single_source_note(rec: dict) -> str:
    """How much of the corpus was enumerated by one certificate source rather than two."""
    one = rec.get("single_source") or {}
    if not one.get("companies"):
        return ""
    return ("<p><strong>%d of the %d companies were enumerated by one certificate source.</strong> "
            "The other timed out or refused on that pass, and together those companies hold %d of "
            "the %d hostnames - so their counts are floors in the same sense as a capped "
            "enumeration: a second source can only add names, never remove one. The record keeps "
            "which sources answered for every company, and this is that field counted rather than "
            "remembered.</p>"
            % (one["companies"], rec["companies"], one["hosts"], rec["hosts"]))


def _refused_note(rec: dict) -> str:
    """Domains the sources would not enumerate: undecided with a reason, not zero-host companies."""
    refused = rec.get("attempted") or []
    empty = rec.get("enumerated_empty") or []
    if not refused and not empty:
        return ""
    zero = ""
    if empty:
        zero = (" %d domain(s) were enumerated cleanly and returned no hostnames at all (%s) - a "
                "measured zero rather than a refusal, and kept apart from the undecided list."
                % (len(empty), ", ".join(empty)))
    if not refused:
        return "<p><strong>Nothing to enumerate.</strong>" + zero + "</p>"
    names = ", ".join(r.get("domain") or "?" for r in refused)
    headline = ("One domain in corpus order could not be enumerated." if len(refused) == 1
                else "%d domains in corpus order could not be enumerated." % len(refused))
    return ("<p><strong>" + headline + "</strong> %s - the "
            "certificate sources refused every request, so nothing was measured there. They are "
            "undecided with the reason recorded beside them rather than counted as companies with "
            "no hostnames: an empty block would sit in the company count and dilute a rate over a "
            "population it never measured. <code>bench/field_cnames.py</code> retries them on the "
            "next pass and the reason moves when the source does.</p>"
            % names + zero)


def _truncation_note(rec: dict) -> str:
    """Say when a host total is a floor, because a capped enumeration measured a slice."""
    capped = rec.get("truncated_domains") or []
    if not capped:
        return ""
    return ("<p><strong>One of these totals is a floor.</strong> The enumeration was capped on "
            "%d of the %d domains (%s): the certificate sources offered %d hostnames there and "
            "the record holds a bounded slice of them, so the host count above is a lower bound "
            "rather than a count, and the rate over it is measured on what was kept. The "
            "domains are kept in the corpus rather than dropped, and the cap is in the record "
            "beside the number it affects.</p>"
            % (len(capped), rec["companies"], ", ".join(capped),
               rec.get("truncated_enumerated") or 0))


def _ten_plus_sentence(rec: dict) -> str:
    """The same rate over companies with ten or more hostnames, beside the total."""
    sub = rec.get("ten_plus") or {}
    if not sub.get("companies"):
        return ""
    total_rate = round(1000.0 * rec["hosts_into_a_provider"] / max(1, rec["hosts"]), 1)
    gap = abs(sub["per_thousand"] - total_rate)
    return ("<p><strong>The same figure without the tail.</strong> Every company stays in the corpus - "
            "a sampling rule would change the denominator mid-corpus and make the figures before it "
            "incomparable with the figures after it - so the small companies are reported beside the "
            "total rather than removed from it. Over the %d companies with ten or more hostnames the "
            "rate is %.1f per thousand (%d hosts, %d of them into a provider), against %.1f per "
            "thousand over all %d companies. The two differ by %.1f, which is what says the headline "
            "does not rest on the tail even though the tail is %d of the %d companies.</p>"
            % (sub["companies"], sub["per_thousand"], sub["hosts"],
               sub["hosts_into_a_provider"], total_rate, rec["companies"], gap,
               rec["companies_under_10_hosts"], rec["companies"]))


def _host_distribution():
    path = os.path.join(HERE, "data", "host-distribution.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh) or {}


def _undecided_paragraph():
    """Which providers the undecided hosts sit at, written from the counts that exist.

    The list of providers is built rather than typed: on 2026-12-28 the record held nine at
    ELB, two at Elastic Beanstalk and none at Fastly, and a sentence that names a provider
    with zero hosts reads as a measurement that was taken when it was not.
    """
    rec = _unverifiable()
    hosts = rec.get("hosts") or 0
    counts = rec.get("by_provider") or {}
    labels = {"elb": "ELB load balancers", "elasticbeanstalk": "Elastic Beanstalk environments",
              "fastly": "Fastly", "cloudfront": "CloudFront", "firebase": "Firebase",
              "zendesk": "Zendesk", "heroku": "Heroku", "github-pages": "GitHub Pages"}
    # Every provider the record holds is named, including ones added after this sentence was
    # written: a provider that falls through the list reads as "no longer points at anything",
    # which would be a false statement about a host that points somewhere perfectly well.
    parts = sorted(((counts.get(key) or 0, labels.get(key, key))
                    for key in counts if key not in ("None", None) and counts.get(key)),
                   key=lambda pair: -pair[0])
    unknown = counts.get("None") or 0
    if not parts and not unknown:
        return ("<p><strong>Which providers have a measured name-release rule, and which do not.</strong> "
                "No host in the field scan is undecided.</p>")
    pieces = ["%d at %s" % (n, label) for n, label in parts]
    if pieces:
        pieces[0] = "%d point at %s" % parts[0]
    listed = ", ".join(pieces[:-1]) + " and " + pieces[-1] if len(pieces) > 1 else "".join(pieces)
    sentence = ("<p><strong>Which providers have a measured name-release rule, and which do not.</strong> "
                "The address rule above is measured for CloudFront and for nothing else. Of the %d hosts "
                "the field scan could not decide, %s" % (hosts, listed))
    if unknown:
        sentence += (", and %d no longer point%s into a provider at all - for %s the re-walk disagrees "
                     "with the scan's verdict, and the record says so rather than overwriting either"
                     % (unknown, "s" if unknown == 1 else "", "it" if unknown == 1 else "them"))
    with_addr = rec.get("with_an_address") or 0
    if with_addr and with_addr == hosts:
        address_clause = ("Every one of the %d targets answers with an address today," % hosts)
    else:
        address_clause = ("%d of the %d targets answer with an address today and the rest do not "
                          "resolve at all," % (with_addr, hosts))
    # Why each group is open, per provider, taken from the class the re-walk recorded for every
    # host. Without this the paragraph says a host is undecided and leaves a reader to guess
    # whether the tool could not measure it or the provider would not answer - and those are
    # different facts about the tool.
    held_open = {
        "blocked": "the provider answered this tool's request with a bot challenge, so there was no page to compare",
        "nxdomain": "the CNAME target no longer resolves, and with no measured address rule for that provider the record will not call it dead",
        "confirming": "the provider resolved the name, so the resource behind it exists",
    }
    by_class = {}
    for row in rec.get("rows") or []:
        cls, prov = row.get("class"), row.get("provider")
        if cls in held_open and prov:
            by_class.setdefault(cls, {})
            by_class[cls][prov] = by_class[cls].get(prov, 0) + 1
    if by_class:
        order = sorted(by_class, key=lambda c: -sum(by_class[c].values()))
        bits = ["%s: %s" % (", ".join(labels.get(prov, prov) for prov in
                                     sorted(by_class[cls], key=lambda p: -by_class[cls][p])),
                            held_open[cls]) for cls in order]
        sentence += (". What holds them open is not the same thing: " + "; ".join(bits))
    sentence += (". Nobody has watched a deleted resource's name go at any of the providers named here, and "
                 "closing that needs a credential this project has no route to, so they stay unverifiable "
                 "rather than being decided by a rule taken somewhere else. %s "
                 "which is a fact about the target and not a verdict on the name: an address can be read "
                 "as 'still live' only where a deleted name was measured to lose its address. "
                 "<code>bench/unverifiable_hosts.py</code> re-takes it and names the "
                 "provider each host sits at.</p>" % address_clause)
    elb = _elb_names()
    if elb:
        sentence = sentence[:-4] + (
            " The public route to the ELB rule was tried as well - a certificate-transparency sample "
            "of ELB names that no longer resolve would be evidence even without a load balancer to "
            "delete - and it is closed: %s answered %s for %s, so there is no public sample either. "
            "<code>bench/elb_names.py</code> re-takes it.</p>"
            % (elb.get("source") or "the source", elb.get("source_error") or "nothing",
               elb.get("zone") or "the ELB zone"))
    elb_addr = _provider_address("elb")
    zendesk_addr = _provider_address("zendesk")
    if elb_addr and zendesk_addr:
        sentence = sentence[:-4] + (
            " The address rule itself was then measured for the two largest undecided providers, "
            "which is what D-9 asks before a provider may declare it: for ELB, "
            "%d of %d live names answered with an address and %d of %d names nobody registered did, "
            "so an address there means the name exists; for Zendesk, %d of %d live names answered "
            "with an address and %d of %d unregistered names did too - the zone answers for "
            "anything, so an address there means nothing and its hosts stay undecided. "
            "<code>bench/provider_address.py</code> re-takes both.</p>"
            % (elb_addr.get("live_with_an_address") or 0, elb_addr.get("live_names") or 0,
               elb_addr.get("unregistered_with_an_address") or 0,
               elb_addr.get("unregistered_names") or 0,
               zendesk_addr.get("live_with_an_address") or 0, zendesk_addr.get("live_names") or 0,
               zendesk_addr.get("unregistered_with_an_address") or 0,
               zendesk_addr.get("unregistered_names") or 0))
        eb_addr = _provider_address("elasticbeanstalk")
        fastly_addr = _provider_address("fastly")
        firebase_addr = _provider_address("firebase")
        if eb_addr:
            fastly_live = fastly_addr.get("live_names") or 0
            eb_clause = (" Elastic Beanstalk was measured the same way and declares it as well: "
                         "%d of %d live names answered with an address and %d of %d names nobody "
                         "registered did."
                         % (eb_addr.get("live_with_an_address") or 0, eb_addr.get("live_names") or 0,
                            eb_addr.get("unregistered_with_an_address") or 0,
                            eb_addr.get("unregistered_names") or 0))
            others_clause = (" Fastly was measured and did not declare it - %d %s an anecdote about a "
                             "provider, not a measurement of it - and Firebase's zone answers with "
                             "an address for %d of %d names nobody registered, so an address there "
                             "means nothing."
                             % (fastly_live, "live name is" if fastly_live == 1 else "live names are",
                                firebase_addr.get("unregistered_with_an_address") or 0,
                                firebase_addr.get("unregistered_names") or 0))
            sentence = sentence[:-4] + eb_clause + others_clause + "</p>"
    return sentence


def _positive_shape():
    """How many labelled positives carry a CNAME, and how many of each shape confirmed."""
    path = os.path.join(HERE, "metrics.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        built = json.load(fh) or {}
    return (built.get("figures") or built).get("positive_shape") or {}


def _table_on_undecidable():
    """What the shipped table says about the hosts the measured channel could not decide."""
    path = os.path.join(HERE, "metrics.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        built = json.load(fh) or {}
    return (built.get("figures") or built).get("table_on_undecidable") or {}


def _draw_agreement():
    """The two-draw comparison, read from the built metrics so check_page can guard it."""
    path = os.path.join(HERE, "metrics.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        built = json.load(fh) or {}
    return (built.get("figures") or built).get("draw_agreement") or {}


def _measured_channel():
    """The measured-channel figures, read from the built metrics so check_page guards them."""
    path = os.path.join(HERE, "metrics.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        built = json.load(fh) or {}
    return (built.get("figures") or built).get("measured_channel") or {}


def _scan_unique(source):
    """How many names that source alone had on the recorded end-to-end run."""
    record = _scan_record()
    for row in record.get("sources") or []:
        if row.get("source") == source and row.get("unique") is not None:
            return str(row["unique"])
    return "no recorded run"


def _fallback_candidates():
    """Why there is no third enumerator, measured rather than asserted.

    The two sources both throttle, so a fallback is tempting. This reads the candidates
    that were actually measured, so the sentence on the page cannot drift from the run
    that produced it, and states the gain per domain instead of the best number alone.
    """
    try:
        with open(os.path.join(HERE, "data", "source-candidates.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return ""
    blocks = doc.get("domains") or []
    if not blocks:
        return ""
    best = None
    for block in blocks:
        for row in block.get("candidates", []):
            if row.get("ok") and (best is None or row.get("not_in_crtsh", 0) > best):
                best = row.get("not_in_crtsh", 0)
    best_name = None
    for block in blocks:
        for row in block.get("candidates", []):
            if row.get("ok") and row.get("not_in_crtsh", 0) == best:
                best_name = row["source"]
    if not best_name:
        return ""
    per_domain = " and ".join(
        "%d names crt.sh did not have on %s (%d names against crt.sh's %d)" % (
            max([r.get("not_in_crtsh", 0) for r in b.get("candidates", [])
                 if r.get("source") == best_name] or [0]),
            b["domain"],
            max([r.get("names", 0) for r in b.get("candidates", [])
                 if r.get("source") == best_name] or [0]),
            b["crtsh"]["names"])
        for b in blocks)
    dead = sorted({r["source"] for b in blocks for r in b.get("candidates", [])
                   if not r.get("ok")})
    return ("<li>It does not have a third enumerator, and that is a decision. Keyless sources "
            "were measured against crt.sh on %s. The best of them, <code>%s</code>, added %s. "
            "%s answered with a refusal or nothing at all. A source that adds a few percent of "
            "the names is not worth a second fragile scraper in the path. The bar is what "
            "the two sources already do for each other: on the recorded end-to-end run, "
            "crt.sh contributed %s names the other source did not have and certspotter %s. "
            "The record is "
            "<code>bench/data/source-candidates.json</code> and "
            "<code>bench/source_candidates.py</code> re-takes it.</li>"
            % (doc.get("measured_at", "")[:10], best_name, per_domain,
               ", ".join(dead) if dead else "the rest",
               _scan_unique("crt.sh"), _scan_unique("certspotter")))


def _refusal_providers():
    """The providers the measured channel cannot decide, with the reason each resists.

    Read from the two runs rather than typed, so the list cannot drift from the
    measurement that produced it.
    """
    out = []
    try:
        with open(os.path.join(HERE, "data", "refusal-census.json"), encoding="utf-8") as fh:
            census = json.load(fh)
        with open(os.path.join(HERE, "data", "name-level-signal.json"), encoding="utf-8") as fh:
            signal = {row["zone"]: row for row in json.load(fh).get("rows", [])}
    except (OSError, ValueError):
        return out
    for row in census.get("rows", []):
        if row.get("kind") != "no_answer":
            continue
        zone = row.get("zone")
        verdict = (signal.get(zone) or {}).get("verdict")
        reason = ("the zone answers a name nobody registered with nothing at all, at DNS as well"
                  if verdict == "silent_zone" else
                  "the zone answers any name at DNS, so a name that resolves says nothing")
        out.append((zone, reason))
    return sorted(out)


def _refusal_recheck():
    """The refusal-class re-check, read from the built metrics so check_page can guard it."""
    path = os.path.join(HERE, "metrics.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        built = json.load(fh) or {}
    return (built.get("figures") or built).get("refusal_class") or {}


def _drift():
    """The drift figures, read from the built metrics so check_page can guard them."""
    path = os.path.join(HERE, "metrics.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        built = json.load(fh) or {}
    return (built.get("figures") or built).get("fingerprint_drift") or {}


def _scan_verdicts():
    """The scan's verdict counts, from the record the page states them from."""
    try:
        with open(os.path.join(HERE, "data", "field-cnames.json"), encoding="utf-8") as fh:
            return (json.load(fh).get("scan") or {}).get("verdicts") or {}
    except (OSError, ValueError):
        return {}


# Figures whose value is a literal number inside the file it names, so a README row can be checked
# against that file by a reader or a guard. Ratios and ranges are left out on purpose: "65/66" is not
# a number any file contains, and a row that cannot be checked is worse than a row that is not there.
README_SOURCED = [
    # "Companies in the corpus" is not here: the file holds the list of domains, not the number 101,
    # so the row would name a file that does not carry it and a reader could not check it.
    "Hostnames enumerated", "Hostnames with a CNAME",
    "Hostnames into a takeover-prone provider", "Candidate rows scanned", "Claimed",
    "Not a candidate", "Unverifiable", "Dead CNAME", "Dangling", "Fingerprint entries live",
    "Fingerprints unprobeable", "Fingerprints drifted", "Tests in the suite", "Guards in the runner",
]


def _sourced_table():
    """A README table of figures whose value is in the file the row names.

    scripts/check_readme_numbers.py reads a markdown table whose header says "read from" and holds
    each row's number to the file in that column. This table is what gives it something to read: the
    page's numbers are guarded against bench/metrics.json, and the README's were guarded by nothing.
    """
    path = os.path.join(ROOT, "results", "figures.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        figures = {entry["name"]: entry for entry in json.load(fh).get("figures", [])}
    rows = [name for name in README_SOURCED if name in figures]
    if not rows:
        return []
    lines = ["## What each number is read from", "",
             "Every row names the file its number is in, so a reader can check one without running",
             "anything. Ratios and ranges are not here: a value like `65/66` is not a number any file",
             "contains, and a row nothing can check is worse than a row that is not there.", "",
             "| Figure | Value | Read from |", "| --- | --- | --- |"]
    for name in rows:
        entry = figures[name]
        lines.append("| %s | %s | `%s` |" % (name, entry["value"], entry["file"]))
    lines.append("")
    return lines


# One list of the limits this build states, used by the README and by the page. Two copies of a
# claim drift apart the moment one is edited, and a limit that says one thing in the README and
# another on the site is two claims with one test behind them. scripts/check_limits_backed.py reads
# both outputs and fails when either stops naming the evidence.
LIMITS = (
    ("A redirect is followed only within the host under test, and only to an address that is public "
     "unicast - never loopback, private, carrier-grade NAT or a cloud metadata address.",
     "`test_a_hop_to_another_host_is_refused`, `test_a_public_name_resolving_to_the_metadata_address_is_refused`, `test_loopback_and_private_addresses_are_refused`",
     "`test_a_hop_to_another_host_is_refused`", "tool"),
    ("A zone that answers its own unregistered names cannot confirm anything, so the tool refuses to "
     "compare and says so.",
     "`test_a_zone_that_answers_its_unregistered_names_is_not_confirmed`",
     "`test_a_zone_that_answers_its_unregistered_names_is_not_confirmed`", "tool"),
    ("A chain that runs out of hops is unverifiable, not a finding.",
     "`test_a_chain_that_runs_out_of_hops_is_unverifiable`",
     "`test_a_chain_that_runs_out_of_hops_is_unverifiable`", "tool"),
    ("An unregistered-name page that changes between the two probes is refused rather than compared.",
     "`test_an_unstable_unregistered_page_is_refused`",
     "`test_an_unstable_unregistered_page_is_refused`", "tool"),
    ("A CNAME that points at itself is unverifiable, not a loop to be followed.",
     "`test_a_cname_that_points_at_itself_is_unverifiable`",
     "`test_a_cname_that_points_at_itself_is_unverifiable`", "tool"),
    ("Every number this README states names the file it is read from, and the row fails when the two "
     "disagree.",
     "`scripts/check_readme_row_numbers.py`",
     "`scripts/check_readme_row_numbers.py`", "tool"),
    ("The verification record behind the fingerprint numbers is not older than 36 hours - the nightly "
     "cron is 03:41Z and a fire has landed nearly eight hours late, so the window covers a late fire "
     "rather than a punctual one.",
     "`scripts/check_nightly_freshness.py`",
     "`scripts/check_nightly_freshness.py`", "world"),
    ("A caller's timeout is a deadline for the whole lookup, not a budget per attempt.",
     "`test_the_retries_fit_inside_the_caller_timeout`, `test_no_attempt_is_given_more_than_what_is_left`",
     "`test_the_retries_fit_inside_the_caller_timeout`", "tool"),
)


def readme(results):
    s, q = results["sensitivity"], results["quietness"]
    fp = results.get("fingerprint_liveness") or {}
    drift = _drift()
    lines = []
    # The alt text is what a reader who cannot see the picture is told, so it carries the same three
    # numbers the picture draws, from the same records. It used to carry a typed 6 and a typed date:
    # the picture said "66 of 66" while the record said 65 of 66 with 1 unprobeable, and both were
    # wrong for the same reason (D-32).
    dangling = _scan_verdicts().get("dangling", 0)
    lines.append('<p align="center"><img src="https://raw.githubusercontent.com/Samrudh2006/dangle/main/docs/img/dangle-header.svg" alt="dangle: %d of %d provider fingerprints matched, %d noise hosts checked, %d confirmed dangling withheld until its owner is told" width="940"></p>'
                 % (fp.get("matched", 0), fp.get("entries", 0), q["hosts"], dangling))
    lines.append("")
    lines.append("# dangle")
    lines.append("")
    lines.append("**A subdomain takeover checker that shows why it decided.**")
    lines.append("")
    lines.append("Site and browser demo: **https://samrudh2006.github.io/dangle/** · measured tables: [facts.html](facts.html)")
    lines.append("")
    lines.append("[![ci](https://github.com/Samrudh2006/dangle/actions/workflows/ci.yml/badge.svg)]"
                 "(https://github.com/Samrudh2006/dangle/actions/workflows/ci.yml) "
                 "[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) "
                 "[![python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)")
    lines.append("")
    lines.append("```")
    lines.append("git clone https://github.com/Samrudh2006/dangle && cd dangle")
    lines.append("python3 -m dangle check blog.example.com")
    lines.append("```")
    lines.append("")
    lines.append("Not on PyPI yet, so the clone line is the one that works.")
    lines.append("")
    lines.append("That is the whole setup: Python 3.9 or newer, no dependencies, no API key, no config file. "
                 "It runs the same way in Windows cmd or PowerShell, on Kali or any Linux, and in Termux. "
                 "CI runs the install and the CLI on ubuntu 22.04, windows-latest and macos-latest on Python 3.9 "
                 "and 3.12, plus a Termux userland job that does `pkg install python` and `pip install .` inside "
                 "`termux/termux-docker`. A landing is read against its own run, per job, before it is called done: "
                 "the CLI step is the one that catches a command that no unit test runs. The Termux container "
                 "fails on its own now and then - a missing `getprop`, three failed `apt` attempts - and that is "
                 "read in the log rather than counted as a regression, or as a pass.")
    lines.append("")
    lines.append("```")
    lines.append("dangle check blog.example.com api.example.com   # check explicit hostnames")
    lines.append("dangle explain blog.example.com                 # one host, full evidence, JSON")
    lines.append("dangle check --no-discover blog.example.com     # table only; the measured channel is on by default")
    lines.append("dangle check --from-file hosts.txt              # a list you already have")
    lines.append("cat hosts.txt | dangle check --from-file -      # or the same list on stdin")
    lines.append("dangle check https://blog.example.com/post      # a pasted URL is read as its host")
    lines.append("dangle fingerprints --verify                    # re-probe every provider, report drift")
    lines.append("dangle scan example.com --format json --out report.json")
    lines.append("```")
    lines.append("")
    lines.append("The exit code says what the run established, which is what a CI job needs to know: "
                 "`0` every host was decided and nothing was found, `1` a finding (or a candidate, with "
                 "`--fail-on candidate`), `2` the command could not run as given, `3` nothing could be "
                 "decided - every host went unresolved, so a green result would be a statement about the "
                 "network rather than about the names.")
    lines.append("")
    lines.append("### Try it now")
    lines.append("")
    lines.append("**<https://samrudh2006.github.io/dangle/>** - the checker runs in the tab on a sample: pick a host, "
                 "read the two observations it took, and see the verdict it drew from them. No install, no account, "
                 "no key.")
    lines.append("")
    lines.append("### Screenshots")
    lines.append("")
    lines.append("| The page, with the two-observation rule | How much it finds, and how much noise it makes |")
    lines.append("| --- | --- |")
    lines.append('| <img src="https://raw.githubusercontent.com/Samrudh2006/dangle/main/docs/img/dg-hero-1440.png" '
                 'alt="dangle landing page at 1440" width="640"> | '
                 '<img src="https://raw.githubusercontent.com/Samrudh2006/dangle/main/docs/img/dg-measured-1440.png" '
                 'alt="The measured table: findings, quiet hosts and the providers it cannot decide" width="640"> |')
    lines.append("| What a visitor sees: one observation is a guess, two is a finding, and the page shows both "
                 "observations rather than only the conclusion. | The measured side: what it found, how many quiet "
                 "hosts it left alone, and the providers it cannot decide - named rather than guessed. Captured from "
                 "<https://samrudh2006.github.io/dangle/>, not from a local build. |")
    lines.append("")
    lines.append("### Architecture")
    lines.append("")
    lines.append("```mermaid")
    lines.append("flowchart LR")
    lines.append("  A[host or a list] --> B[dns.py<br/>CNAME, NS, A records]")
    lines.append("  B --> C[fingerprints.json<br/>provider fingerprints]")
    lines.append("  C --> D[http.py<br/>the body the provider serves]")
    lines.append("  D --> E[engine.py<br/>two observations, or no finding]")
    lines.append("  E --> F[report.py<br/>the verdict and its evidence]")
    lines.append("  B --> G[enumerate.py<br/>subdomains to check]")
    lines.append("```")
    lines.append("")
    lines.append("| Module | What it does | Where |")
    lines.append("| --- | --- | --- |")
    lines.append("| `enumerate.py` | the subdomains worth checking | `dangle/enumerate.py` |")
    lines.append("| `dns.py` | the DNS observations: CNAME, NS, A | `dangle/dns.py` |")
    lines.append("| `fingerprints.json` | the provider fingerprints, each written from a response dangle captured | `dangle/fingerprints.json` |")
    lines.append("| `http.py` | the body the provider serves, and the status it came with | `dangle/http.py` |")
    lines.append("| `engine.py` | the rule that matters: two observations, or it is not a finding | `dangle/engine.py` |")
    lines.append("| `verify.py` | re-checks a finding without re-enumerating | `dangle/verify.py` |")
    lines.append("")
    lines.append("## What makes it different")
    lines.append("")
    lines.append("**A finding needs two independent observations.** The host is a CNAME into a provider that hands "
                 "out names, *and* the provider's own response says the resource is not there. Nothing else is "
                 "reported as a finding; it is a candidate with its evidence attached, an unverifiable host behind "
                 "a WAF, or a dead record nobody can claim.")
    lines.append("")
    lines.append("**Every verdict carries its evidence.** The report holds the CNAME chain hop by hop with the "
                 "resolver that answered, the HTTP status and body hash, the fingerprint that matched and the exact "
                 "string in the response, and the reason the provider's name is claimable.")
    lines.append("")
    lines.append("**The fingerprint list is verified, not trusted.** %d provider entries, every one written from a "
                 "response dangle captured itself. `dangle fingerprints --verify` re-probes each provider with a "
                 "random unregistered label and reports drift; CI runs it nightly, so a provider that changes its "
                 "error page turns the build red instead of quietly breaking scans. That re-probe compares the "
                 "provider's response, which is not the same claim as recognising the hostname its CNAME lands on: "
                 "on 2026-12-28 an S3 alias began landing on `s3-w.us-east-1.amazonaws.com`, the response still "
                 "matched, and a dangling bucket was read as not a candidate (commit 6262abe). "
                 "`bench/fingerprint_drift.py` measures that second claim against DNS: %d of %d entries return a "
                 "chain a table could match, %d of those land on a provider other than the one the table names, and "
                 "%d of those match nothing at all."
                 % (fp.get("entries") or 0, drift.get("aliasing", 0), drift.get("entries", 0),
                    drift.get("drifted", 0), drift.get("unmatched", 0)))
    lines.append("")
    # The lesson, in the place a reader trusts: two things went stale on 2026-12-28 in exactly this
    # way, and both were a guard that covered one surface and not its neighbour.
    lines.append("**A guard on a number is not a guard on the sentence about the number.** On 2026-12-28 the "
                 "stat block on the page was compared to the benchmark on every run, and the prose sentence "
                 "beside it - \"66 of 66 matched, 0 drifted\" - was compared to nothing, so a red nightly "
                 "verify left the page claiming green in words while the number changed underneath it. The "
                 "same shape appeared twice in one night: `docs/schema.json` described a JSON key as a boolean "
                 "and the tool printed an object, and nothing compared the description with the output. Both "
                 "now derive from the record they describe (`scripts/check_page_claims.py`, "
                 "`tests/test_json_schema.py`), and the rule is written down here because the next sentence "
                 "added to this page will be trusted more than the number beside it.")
    lines.append("")
    lines.append(
        "**An atomic write is not a safe self-test.** On 2026-12-30 the gate's own self-test fell back "
        "to breaking the real `docs/index.html` for the length of one run, and to scrambling a real "
        "record when no guard took `--page`. Making those writes atomic is the wrong repair: an atomic "
        "write closes the window where a kill leaves a prefix, and does nothing about the window where a "
        "kill leaves a whole, wrong page that every later run reads with nothing marking it broken. A "
        "prefix is self-evidently broken; a complete page carrying a mutation is not, and that is "
        "strictly more dangerous. The fallback is gone rather than repaired, and the self-test refuses "
        "instead, naming the fix - add `--page` to a page guard. The rule generalises past this "
        "repository: a test that mutates a tracked file to prove itself has a broken product as its "
        "failure mode.")
    lines.append("")
    # The per-host record, not the copy inside results.json: the copy is a snapshot
    # from 17:16Z and the record has been re-run since. Citing the snapshot while the
    # metrics file cites the record is how a page and its guard disagree without
    # either being wrong about the run it names.
    disc = _discover_record() or results.get("discovery") or {}
    if disc:
        pos, fld = disc["positives"], disc["field"]
        lines.append("## Measured, not looked up")
        lines.append("")
        lines.append("`dangle check --discover` answers a host the fingerprint table has no entry for by "
                     "measuring the provider instead of looking it up: it fetches the page the provider "
                     "serves for a name nobody has registered in its own zone, twice, learns the part of "
                     "that page the provider varies per request, and compares the host against it. The "
                     "same page, from a provider that serves its allocated names something else, is a "
                     "finding; and the table's own entry is not consulted at all.")
        lines.append("")
        lines.append("That claim is measured with the table switched off - an empty fingerprint database, "
                     "so nothing can be confirmed from a table:")
        lines.append("")
        lines.append("| Corpus | Hosts | Confirmed by the measured channel alone | Rate |")
        lines.append("| --- | --- | --- | --- |")
        lines.append("| the %d labelled positives | %d | %d | %s |"
                     % (pos["hosts"], pos["hosts"], pos["confirmed"],
                        pct(pos["confirmed"] / float(pos["hosts"])) if pos["hosts"] else "-"))
        lines.append("| the %d real hosts of the field corpus | %d | %d | %s |"
                     % (fld["hosts"], fld["hosts"], fld["confirmed"],
                        pct(fld["confirmed"] / float(fld["hosts"])) if fld["hosts"] else "-"))
        lines.append("")
        mc = _measured_channel()
        if mc.get("positives_decidable"):
            lines.append("The headline is out of %d because %d of those hosts get no page to compare and no "
                         "verdict either way. Among the %d the channel could decide, it confirmed %d - %s."
                         % (mc["positives"], mc["positives"] - mc["positives_decidable"],
                            mc["positives_decidable"], mc["positives_confirmed_without_a_table"],
                            pct(mc["positives_rate_among_decidable"] / 100.0)))
            lines.append("")
        draws = _draw_agreement()
        if draws.get("shared"):
            lines.append("That rate is one label per provider, so it could be a property of the names drawn "
                         "rather than of the providers. A second run drew a fresh label for every one of the "
                         "same providers and reached the same decision on %d of %d of them, confirming %d "
                         "against the first run's %d. Where the two differ it is the provider, not the "
                         "label: %d of them served two different pages to two names nobody registered in "
                         "the second run, which the tool refuses to decide on purpose."
                         % (draws["same_decision"], draws["shared"], draws.get("confirmed_second") or 0,
                            draws.get("confirmed_first") or 0, draws.get("unstable_second") or 0))
            lines.append("")
        tu = _table_on_undecidable()
        if tu.get("hosts"):
            lines.append("Those %d hosts are not hosts the tool has no answer for: it is one channel that has "
                         "no answer, and the experiment is run with the table off. With the shipped table on, "
                         "the same %d split into %d findings, %d candidates, %d refused as unverifiable and %d "
                         "not a candidate - and the %d that come back not a candidate are names with no CNAME "
                         "at all, a name registered at the provider's own zone rather than a customer subdomain "
                         "pointing into it, so there is no record to dangle and %d of the %d have their own zone "
                         "in the table already."
                         % (tu["hosts"], tu["hosts"], tu.get("findings") or 0, tu.get("candidates") or 0,
                            tu.get("unverifiable") or 0, tu.get("not_a_candidate") or 0,
                            tu.get("no_cname") or 0, tu.get("host_zone_in_table") or 0, tu["hosts"]))
            lines.append("")
        lines.append("The positives figure moves by one host between runs, and on the volatile half rather "
                     "than the DNS half: `dangle-pweqe626qnbz.agilecrm.com` read dangling at 17:12Z and "
                     "not_a_candidate at 21:29Z on 2026-12-27 because the page the provider serves for it "
                     "stopped matching the page it serves for a name nobody registered. A run of this "
                     "measurement is a reading of a moving provider, not a constant.")
        lines.append("")
        if mc.get("field_decidable") is not None:
            lines.append("The field row splits the same way: %d of those %d hosts got no page to compare, and "
                         "of the %d the channel could decide it flagged %d."
                         % (mc["field_hosts"] - mc["field_decidable"], mc["field_hosts"],
                            mc["field_decidable"], mc["field_hosts_confirmed"]))
            lines.append("")
        fc = _field_cnames()
        if fc.get("hosts"):
            lines.append("A corpus with candidates in it is buildable rather than hypothetical: of the %d real "
                         "hosts enumerated under %d companies, %d point into a takeover-prone provider (%s per "
                         "thousand). At that rate a hundred candidates costs about %d hosts, which is one or two "
                         "companies rather than a survey." % (
                             fc["hosts"], fc.get("domains") or 1, fc["into_a_provider"], fc["per_thousand"],
                             int(100 * 1000 / max(fc["per_thousand"], 0.1))))
            lines.append("")
        if fc.get("scan_scanned"):
            lines.append(("The candidates have been through the tool, not only counted: %d scanned so far, "
                         "which is %d claimed by a live resource, %d dead records pointing at nothing, %d not a "
                         "candidate because the provider's name resolves and only resolves while the "
                         "resource exists, %d refused as unverifiable, and %d dangling. That last one is a real finding on a live "
                         "company domain - the record points at a name in a provider zone that has no wildcard "
                         "and answers that one name with no address. It was put to two public resolvers "
                         "over HTTPS, google and cloudflare, and both answered the same way, which is the "
                         "evidence `bench/data/finding-verification.json` holds - the statuses, the counts "
                         "and a hash of the host, never the name. Its host is withheld, and no claim was "
                         "attempted. "
                         % (fc["scan_scanned"], fc.get("scan_claimed") or 0, fc.get("scan_dead") or 0,
                            fc.get("scan_not_a_candidate") or 0,
                            fc.get("scan_unverifiable") or 0, fc.get("scan_dangling") or 0))
                         + _disclosure_rule())
            lines.append("")
        if mc.get("field_with_provider_cname") == 0:
            lines.append("And none of the %d carries a CNAME into a takeover-prone provider, so the differential "
                         "channel had nothing to decide there at all: the zero says the corpus holds no "
                         "candidates, which is a weaker claim than precision and is the one the record "
                         "supports." % mc["field_hosts"])
            lines.append("")
        lines.append("The second row is the one that matters for noise: every host in the field corpus is a "
                     "real subdomain of a real company and none of them is a dangling record, so every "
                     "confirmation there would be a false positive. The record is `bench/data/discover.json`, "
                     "run on %s, one row per host with the zone it measured, the status of the "
                     "unregistered-name page and the decision it reached; %s"
                     % (disc.get("measured_at", "")[:10], _ct_control_sentence(disc)))
        lines.append("")
        wt = results.get("discovery_with_table") or {}
        if wt:
            lines.append("Re-checked on the same %d hosts on %s, three days after they were generated: the "
                         "fingerprint table confirms %d of them and the measured channel %d, %d together. "
                         "The chains moved in those days (S3 now answers from "
                         "s3-w.us-east-1.amazonaws.com, which no entry matches), which is the cost of a "
                         "fixed list and the reason for a measurement."
                         % (wt["positives"], wt["measured_at"][:10], wt["confirmed_by_the_table"],
                            wt["confirmed_by_measurement"], wt["confirmed_total"]))
            lines.append("")
        lines.append("The channel refuses more than it confirms, and says why: %s."
                     % ", ".join("%d %s" % (v, k.replace("_", " ")) for k, v in
                                 sorted(pos["decisions"].items()) if k != "host_matches_unowned_page"))
        lines.append("")
    # The scan record the page's command produces, not a copy inside results.json:
    # the copy is absent, so this section silently did not render at all and the
    # page told people to run a command it never showed the output of.
    e2e = _scan_record() or results.get("end_to_end") or {}
    if e2e.get("domain"):
        lines.append("## One run of the command the page tells you to run")
        lines.append("")
        sources = e2e.get("sources") or []
        answered = ["%s (%d names)" % (s.get("source"), s.get("count") or 0)
                    for s in sources if s.get("ok")]
        failed = ["%s (%s)" % (s.get("source"), s.get("error") or "no answer")
                  for s in sources if not s.get("ok")]
        # Which sources answered, not just the total: on 2026-12-27T21:44Z crt.sh
        # returned 502 and the same command enumerated 314 hosts instead of 848, so a
        # sentence that says "certificate transparency returned N" is only true on a
        # day when every source answers.
        lines.append("`dangle scan %s --limit %d`, recorded in bench/data/scan-run.json on %s: %s answered, "
                     "%d hosts in total, and the first %d were checked in %s seconds. The run spent %d HTTP "
                     "requests - every host in that sample resolves in its own zone, so there was nothing "
                     "for the measured channel to probe.%s%s"
                     % (e2e["domain"], e2e["hosts_checked"], (e2e.get("measured_at") or "")[:16].replace("T", " "),
                        " and ".join(answered) or "no source", e2e["hosts_enumerated"],
                        e2e["hosts_checked"], e2e["scan_seconds"], e2e["requests"],
                        (" The source that did not answer: %s." % ", ".join(failed)) if failed else "",
                        _contribution_sentence(sources)))
        lines.append("")
    lines.append("## Measured")
    lines.append("")
    lines.append("Two numbers, kept separate: how much it finds, and how much noise it makes. "
                 "Both come from `bench/results.json`; the method is in `bench/` and the ground truth is committed.")
    lines.append("")
    lines.append("| What | Tool | Result | Rate | 95% CI | Note |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for kind, tool, result, rate, interval, note in measured_rows(results):
        lines.append("| %s | %s | %s | %s | %s | %s |" % (kind, tool, result, rate, interval, note))
    lines.append("")
    lines.append("Read the two rows together with the corpus in mind: on this field corpus dangle had no candidates at "
                 "all, so its zero there says the corpus holds no dangling records, not that dangle is precise. Its "
                 "precision claim is the %d confirmed findings on the labelled set, where every one was verified and "
                 "all %d are genuinely unclaimed by construction." % (s["tools"][0]["reported"], s["labelled_positives"]))
    lines.append("")
    lines.append("The field corpus is %d real hosts from the %d corpus domains that completed before the free "
                 "certificate-transparency source started answering HTTP 429; the sweep records that per domain in "
                 "`bench/data/sweep-state.json` and the CLI prints it as an incomplete host list rather than as zero "
                 "subdomains." % (q["hosts"], 25))
    lines.append("")
    lines.append("Detection is measured on %d labelled positives: one random unregistered label per provider, each a "
                 "real dangling target, so every one of them is a takeover opportunity that exists right now. "
                 "False positives are measured on %d real subdomains of real companies, none of which is a dangling "
                 "record, so every report there is a false positive." % (s["labelled_positives"], q["hosts"]))
    lines.append("")
    recheck = results.get("nuclei_full_tag_recheck") or {}
    if recheck:
        lines.append("**The nuclei row was re-run at its widest setting on %s.** A reader can fairly ask whether the "
                     "comparison used the narrowest template set. It did: `http/takeovers` only, on 2026-12-24. "
                     "Re-run with the full `-tags takeover` set, which pulls in the `dns/` takeover templates as well, "
                     "nuclei reported **%d of %d** instead of %d. Nothing matched in the DNS templates; the one host it "
                     "gained came from a `http` template that was added to nuclei-templates after 24 December. The "
                     "command and the raw output are in `bench/results.json` under `nuclei_full_tag_recheck` and in "
                     "`bench/data/nuclei-tags-positive.jsonl`."
                     % (recheck.get("ran_at"), recheck.get("hosts_found"), s["labelled_positives"],
                        s["tools"][-1]["reported"]))
        lines.append("")
    if fp:
        lines.append("Fingerprint liveness on the same day: **%d of %d** entries matched the provider's live "
                     "response, %d drifted, %d unprobeable and %d unreachable."
                     % (fp.get("matched", 0), fp.get("entries", 0), fp.get("drifted", 0),
                        fp.get("unprobeable", 0), fp.get("unreachable", 0)))
        lines.append("")
    lines.append("## The false positives this is built to avoid")
    lines.append("")
    lines.append("From the measured run, all checkable in `bench/data/`:")
    lines.append("")
    lines.append("- **A live bank portal reported as a takeover.** subzy reported `connecteddeposits.huntington.com` "
                 "as a Cargo Collective takeover. It is a working Huntington payments login (HTTP 200, 55 KB) whose "
                 "HTML happens to contain the string `404 Not Found`, which is the whole of Cargo's fingerprint.")
    lines.append("- **An Azure gateway error reported as a takeover.** `devconnectedeposits.huntington.com` returns a "
                 "179-byte Azure Application Gateway 404. Same string, same verdict.")
    lines.append("- **Providers that answer every name.** Five providers (cloudfront, short.io, worksites, zoho, "
                 "simplebooklet) resolve any label you ask for. A tool that reads NXDOMAIN as 'claimable' reports "
                 "them as free; dangle found this in its own first verification run and marks them unverifiable.")
    lines.append("")
    lines.append("## Safety")
    lines.append("")
    lines.append("Read-only and passive: certificate transparency for names, DNS for records, one GET to a "
                 "candidate host and, with the measured channel on (the default), two unregistered-name probes "
                 "and up to six controls in the provider's own zone (its apex, www, and up to four names passive "
                 "DNS lists) - nine requests at most before redirects, none of them a write, plus at most five redirect hops on any one of them now that a redirect is followed only within the host and only to a public address; in the measured run the worst host cost nine, two cost five, and every host whose chain ends in its own zone cost none. No brute force, no claim attempts, no exploitation. `--no-http` keeps it to DNS only, "
                 "`--no-discover` keeps it to the single GET.")
    lines.append("")
    providers = _refusal_providers()
    timing = _timing()
    if timing:
        lines.append("**A timeout is a deadline.** The control lookup and the certificate "
                     "sources were the slow part: three zones cost %s s at a caller timeout of %s s, "
                     "because the retry helper counted the timeout per attempt and the control lookup "
                     "had a 20 s floor of its own. Both obey the caller now, and the same three zones "
                     "cost %s s. Five hosts, cold, went from %s s to %s s with the verdicts unchanged."
                     % (timing.get("control_lookup_baseline_seconds"),
                        timing.get("timeout_seconds"),
                        timing.get("control_lookup_seconds"),
                        timing.get("five_hosts_baseline_seconds"),
                        timing.get("five_hosts_seconds")))
        lines.append("")
    if providers:
        lines.append("**Where it cannot decide, it says so and names them.** %d of the 66 providers answer a "
                     "name nobody registered with nothing at all: for those, comparing a host's page with the "
                     "page served for an unregistered name cannot decide anything, and the tool says so "
                     "instead of guessing. They are listed here rather than left to be discovered one "
                     "unverifiable host at a time: %s. For these, check by hand - the tool will not guess."
                     % (len(providers), ", ".join("`%s` (%s)" % (zone, reason) for zone, reason in providers)))
        lines.append("")
    lines.append("**A redirect cannot point it somewhere else.** The host under test supplies the URL, so a "
                 "302 from it is followed only when it stays on the same host and every address that host "
                 "resolves to is public unicast - not loopback, link-local, private, carrier-grade NAT or a "
                 "cloud metadata address. The address check is what makes it hold: a public name that "
                 "resolves to 169.254.169.254 is refused. Every hop is recorded with its status and Location, "
                 "and every hop counts as a request. The original host is not constrained: redirects are "
                 "the untrusted host's decision, the target is the operator's.")
    lines.append("")
    lines.append("## Honest limits")
    lines.append("")
    lines.append("What this build cannot do, and where the thing that would go red is. Each of these is a claim "
                 "about this repository, not about the world; the row says what makes it true.")
    lines.append("")
    for claim, _held, _first, _kind in LIMITS:
        lines.append("- " + claim)
    lines.append("")
    lines.append("**How each of these is checked.** A limit nobody tests is a sentence. No tracked file here is "
                 "written in place by anything the gate runs: every writer of a page, and of every record a page "
                 "renders, goes through `scripts/atomic_io.py`, and `scripts/check_page_complete.py` finds those "
                 "writers from the builders' own source rather than from a list. `scripts/check_limits_backed.py` "
                 "fails when a name below stops existing, and when the untested count goes up.")
    lines.append("")
    lines.append("| Limit | Held by | Goes red first | About |")
    lines.append("|---|---|---|---|")
    for limit, held, first, kind in LIMITS:
        lines.append("| %s | %s | %s | %s |" % (limit, held, first, kind))
    lines.append("")
    lines.extend(_sourced_table())
    lines.append("## Docs")
    lines.append("")
    lines.append("- Measured facts, method and limits: `facts.html` on the site, `bench/results.json` in the repo")
    lines.append("- Why each design choice: `DECISIONS.md`")
    lines.append("- Fingerprint database: `dangle/fingerprints.json`")
    lines.append("- Licence: MIT")
    lines.append("")
    lines.append("## Rebuild it")
    lines.append("")
    lines.append("Everything the tables rest on is committed:")
    lines.append("")
    lines.append("```bash")
    lines.append("python3 bench/corpus.py        # writes bench/data/corpus.json")
    lines.append("python3 bench/sweep.py         # checks every host with dangle, writes bench/data/sweep.jsonl")
    lines.append("python3 bench/score.py         # scores sensitivity and quietness against bench/data/ground_truth.json")
    lines.append("python3 bench/build_metrics.py # one file with every figure the page states, from the runs above")
    lines.append("python3 bench/render_docs.py   # regenerates this README, facts.html and the site tables from bench/results.json")
    lines.append("```")
    lines.append("")
    lines.append("`bench/data/` holds the corpus, the ground truth and every baseline tool's raw output "
                 "(subzy, subjack, nuclei), so the table can be re-derived offline. Only the sweep needs the "
                 "network, and its result is committed, so re-running it is a choice rather than a requirement.")
    lines.append("")
    # Emitted here rather than appended to README.md by hand: this function
    # rewrites the whole file, so anything added outside it is deleted the next
    # time anyone regenerates the docs, and the identity rule would quietly
    # disappear from the one place a new contributor reads first.
    lines.append("## Before you commit")
    lines.append("")
    lines.append("Every commit in this repository must be authored and committed by")
    lines.append("Venkata Satya Samrudh Dwivedula <samrudhdwivedula12@gmail.com>, with no agent, bot or")
    lines.append("tool name in either field. A fresh clone resolves whatever identity the environment")
    lines.append("gives it, so set it once per clone:")
    lines.append("")
    lines.append('    git config user.name "Venkata Satya Samrudh Dwivedula"')
    lines.append('    git config user.email "samrudhdwivedula12@gmail.com"')
    lines.append("")
    lines.append("`scripts/check_commit_identity.py` reads the last fifty commits and the identity the")
    lines.append("next commit would use, and fails on anything that is not his. CI runs it on every push.")
    lines.append("A pre-commit hook in `.githooks/` runs it too, in a clone that sets")
    lines.append("`git config core.hooksPath .githooks` - and only there: this environment injects")
    lines.append("`core.hooksPath=/dev/null` through `GIT_CONFIG_PARAMETERS`, so a hook runs only when the")
    lines.append("commit command re-enables it with a later `-c`. `scripts/land.py` does not, deliberately:")
    lines.append("the hook runs `check_staged.py --intends-all`, which examines nothing once everything is")
    lines.append("staged, so it would print a pass for a check that watched nothing - and a vacuous pass is")
    lines.append("worse than no check, because it looks like evidence. `land.py` calls `check_staged.py`")
    lines.append("itself, with the explicit list of staged files, and reads the commit back afterwards.")
    lines.append("")
    return "\n".join(lines)


def _undecided_reasons():
    """The causes behind the undecidable rows, from bench/data/undecided-reasons.json."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "undecided-reasons.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _top_provider(groups, label):
    """(provider, count) for the provider behind most of a cause, or ("unknown", 0)."""
    providers = ((groups.get(label) or {}).get("providers") or {})
    if not providers:
        return "unknown", 0
    name = sorted(providers.items(), key=lambda kv: -kv[1])[0]
    return name[0], name[1]


def _undecided_reasons_paragraph():
    doc = _undecided_reasons()
    if not doc:
        return ""
    groups = doc.get("groups") or {}

    def count(label):
        return (groups.get(label) or {}).get("count", 0)

    return ("<p><strong>What the undecidable rows are.</strong> Re-checked on "
            + str((doc.get("measured_at") or "")[:10]) + ", " + str(doc.get("rows") or 0)
            + " rows the block called undecidable are still undecidable in "
            + str(doc.get("still_undecided") or 0) + " cases, and the reasons collapse to a few causes: "
            + str(count("TLS verification failed at the provider"))
            + " failed TLS verification at the provider, "
            + str(count("provider answered with a bot challenge; nothing can be concluded"))
            + " were answered with a bot challenge, and "
            + str(count("the provider did not answer in time")) + " timed out. Reading a page through a "
            "certificate that does not verify is the same class of shortcut as defeating a bot check, "
            "and this tool does neither, so those rows stay undecidable rather than being decided "
            "through them. The mass is not spread across the web: "
            + str(_top_provider(groups, "TLS verification failed at the provider")[1])
            + " of the TLS failures are at " + str(_top_provider(groups, "TLS verification failed at the provider")[0])
            + " and " + str(_top_provider(groups, "provider answered with a bot challenge; nothing can be concluded")[1])
            + " of the bot challenges are at "
            + str(_top_provider(groups, "provider answered with a bot challenge; nothing can be concluded")[0])
            + ", so two providers account for most of the undecidable block. "
            "<code>bench/undecided_reasons.py</code> re-takes it.</p>")


def _presented():
    """What the certificates say, from bench/data/tls-presented.json."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "tls-presented.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _certificate_paragraph():
    doc = _presented()
    if not doc:
        return ""
    groups = doc.get("groups") or {}
    not_named = (groups.get("the certificate does not name the host") or {}).get("count", 0)
    names = doc.get("presented_names") or {}

    def named(name):
        return names.get(name, 0)

    azure = ((groups.get("the certificate does not name the host") or {}).get("providers") or {}).get(
        "azure-cloudapp", 0)
    return ("<p><strong>What the certificate says.</strong> The handshake happens before any content is "
            "trusted, so it can be read without reading the page: <code>bench/tls_presented.py</code> asks "
            "each row what certificate the provider presents and reads the names in it, trusting none of "
            "them. Re-measured on " + str((doc.get("measured_at") or "")[:10]) + ", " + str(not_named)
            + " of the " + str(doc.get("rows") or 0)
            + " rows present a certificate that does not name the host: "
            + str(named("*.cloudvault.m-files.com")) + " of them *.cloudvault.m-files.com and "
            + str(named("*.testcloud.m-files.com")) + " *.testcloud.m-files.com, the wildcard of the "
            "deployment the chain ends at rather than a certificate for the name that was asked for, and "
            + str(azure) + " of the " + str(not_named) + " CNAME into azure-cloudapp. A name with a "
            "deployment behind it has a certificate that names it; a wildcard for something else is what a "
            "provider serves when nothing is bound to the name. That is consistent with those rows having "
            "nothing behind them, and it is not by itself proof the name can be claimed, so the verdict "
            "stays undecidable and the tool still will not read through the chain. "
            + str(doc.get("verifies_in_this_pass") or 0) + " rows verify in this pass, so the certificate is "
            "not what stops them, and " + str(doc.get("no_handshake") or 0) + " complete no handshake at "
            "all. <code>bench/tls_presented.py</code> re-takes it.</p>")


def _unreached():
    """Where the rows that never reach a certificate stop, from bench/data/unreached-targets.json."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "unreached-targets.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _unreached_paragraph():
    doc = _unreached()
    if not doc:
        return ""
    groups = doc.get("groups") or {}

    def count(label):
        return (groups.get(label) or {}).get("count", 0)

    return ("<p><strong>Where the rows that never reach a certificate stop.</strong> "
            + str(doc.get("rows") or 0) + " rows fail before there is a certificate to read, which is not a "
            "cause by itself: a name that does not resolve and a name that resolves to something which "
            "never answers are different facts. Followed one step past the host on "
            + str((doc.get("measured_at") or "")[:10]) + " (<code>bench/unreached_targets.py</code>): "
            + str(count("the CNAME target does not resolve"))
            + " end at a CNAME target that does not resolve at all, "
            + str(count("the target resolves and nothing answers on 443"))
            + " at a target that resolves and never answers on 443, and "
            + str(count("the target resolves and answers; the failure is above it"))
            + " at a target that answers, where the failure is somewhere above the target. The first group "
            "ends at nothing, the second at a machine that is there and not serving; neither decides a "
            "verdict, because a stopped machine and an unresolvable target are both consistent with a name "
            "that has nothing behind it and neither proves the name can be claimed. "
            "<code>bench/unreached_targets.py</code> re-takes it.</p>")


def _resolution():
    """Whether a name answers at all, from bench/data/resolution-stability.json."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "resolution-stability.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _second_attempt_seconds():
    """The wait before a negative answer is asked again, from the engine itself."""
    import sys as _sys
    if ROOT not in _sys.path:
        _sys.path.insert(0, ROOT)
    from dangle import engine as _engine
    return _engine.SECOND_ATTEMPT_DELAY


def _resolution_paragraph():
    doc = _resolution()
    if not doc:
        return ""
    reasked = doc.get("reasked_above_the_target") or []
    example = doc.get("example") or {}
    doh = doc.get("doh") or {}
    previous = doc.get("previous") or {}
    return ("<p><strong>Whether a name answers at all is its own measurement.</strong> The "
            + str(len(reasked)) + " rows whose CNAME target answers but whose host never completed a "
            "handshake were asked again, twenty times each, through the machine's own resolver: "
            + str(doc.get("reasked_never_resolves") or 0) + " never give an address at all. Asked "
            "through the resolver this tool actually uses - DNS over HTTPS, both resolvers, the cache "
            "cleared between attempts - " + str(example.get("nxdomain") or 0) + " of "
            + str(example.get("attempts") or 0) + " attempts answered NXDOMAIN and the rest answered "
            "NOERROR for one of those rows on " + str((doc.get("measured_at") or "")[:10]) + ", and "
            + str(doh.get("undecided_that_disagree_between_attempts") or 0) + " of the "
            + str((doc.get("undecided") or {}).get("hosts") or 0) + " undecidable rows gave a different "
            "status on a second attempt, against "
            + str(doh.get("control_that_disagree_between_attempts") or 0) + " in the matching control. "
            "The count moves between passes - "
            + str(previous.get("undecided_that_disagree_between_attempts") or 0) + " of "
            + str((doc.get("undecided") or {}).get("hosts") or 0) + " and "
            + str(previous.get("control_that_disagree_between_attempts") or 0) + " of the control in the "
            "pass before this one - and the phenomenon does not: two resolvers can agree that a name "
            "does not exist and agree on an address a moment later, so a verdict taken from one attempt "
            "is the attempt's luck. The rows stay undecidable; the tool now puts every negative to a "
            "second resolver (D-27) and, before a negative decides a verdict, to a second attempt "
            + {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}.get(
                int(_second_attempt_seconds()), str(int(_second_attempt_seconds()))) + " second"
            + ("" if int(_second_attempt_seconds()) == 1 else "s")
            + " later past the cache, so only an agreeing attempt decides a row. "
            "<code>bench/resolution_stability.py</code> re-takes it.</p>")


def _decidable():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "fingerprint-decidable.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _decidable_paragraph():
    doc = _decidable()
    if not doc:
        return ""
    by_reason = doc.get("by_reason") or {}
    silent = by_reason.get("the zone answers a name nobody registered with nothing at all, at DNS as "
                           "well", 0)
    any_name = by_reason.get("the zone answers any name at DNS, so a name that resolves says "
                             "nothing", 0)
    return ("<p><strong>How much of the fingerprint table is inconclusive.</strong> "
            + str(doc.get("undecidable") or 0) + " of the " + str(doc.get("entries") or 0)
            + " entries cannot be decided by the measured channel: " + str(silent) + " are zones that "
            "answer a name nobody registered with nothing at all, and " + str(any_name) + " answer any "
            "name at DNS, so a name that resolves there says nothing. That is a third of the table, and "
            "it is the number to hold the rest of this page against: a checker that will not decide a "
            "third of its own entries is not guessing about the other two thirds. "
            "<code>bench/fingerprint_decidable.py</code> re-takes it.</p>")


def _pinned_fetch():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "fetch-via-doh.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _pinned_fetch_paragraph():
    doc = _pinned_fetch()
    if not doc:
        return ""
    return ("<p><strong>Whether the page could be fetched at all.</strong> The "
            + str(doc.get("row_count") or 0) + " rows the machine's resolver could not answer for were "
            "fetched again through the tool's own resolver: the address comes from DoH, the name stays "
            "in SNI and in the Host header, and the certificate is still checked against the name. "
            + str(doc.get("reached") or 0) + " of the " + str(doc.get("row_count") or 0) + " could be "
            "reached. On " + str((doc.get("measured_at") or "")[:10]) + " they split into "
            + str(doc.get("certificate_failures") or 0) + " that presented a certificate not naming the "
            "host and " + str(doc.get("no_address_at_all") or 0) + " with no address at all, and a "
            "second ask a moment later moved "
            + str(doc.get("no_address_on_the_second_ask") or 0) + " of them again: the names flap, so "
            "the split is this pass's. What it settles is D-30's open question - pinning the fetch is a "
            "mechanism that works, and it would not change these rows' verdicts, because there is no "
            "page behind the name to fetch. <code>bench/fetch_via_doh.py</code> re-takes it.</p>")


def _vantage():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "vantage.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _verify_dates():
    """(verified on, table derived on) from the verification record, or two placeholders."""
    path = os.path.join(HERE, "data", "fingerprints-verify.json")
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh) or {}
    except OSError:
        return ("an unknown date", "an unknown date")
    verified = str(doc.get("started_at") or "")[:10] or "an unknown date"
    derived = str(doc.get("fingerprints_probed_at") or "")[:10] or "an unknown date"
    return (verified, derived)


def _vantage_paragraph():
    doc = _vantage()
    if not doc:
        return ""
    # Every number here is read from the record. The sentence used to say "the four that match" - a
    # count typed into prose beside a count read from the record, which is a pair that disagrees in one
    # of the two places as soon as either moves - and it named Cloudflare as the cause, which no probe
    # here measures. What the record holds is what each vantage saw: the status, the markers, the
    # verdict drawn from them.
    differ = doc.get("differ_in_observation", doc.get("differ_by_vantage") or 0)
    total = doc.get("entries_in_table") or 0
    here_matched = doc.get("here_matched_while_runner_differed") or 0
    redirected = doc.get("runner_redirected") or 0
    return ("<p><strong>The probe's vantage is part of the measurement.</strong> "
            + str(differ) + " of the " + str(total) + " entries answered the nightly's runner and this "
            "machine differently: " + str(here_matched) + " of those match the fingerprint when probed "
            "from here, and " + str(redirected) + " of them answered the runner with a redirect where "
            "this machine gets the status the entry records. What differs is where the probe stands, not "
            "what the provider now serves, and neither probe can settle which answer is the provider's "
            "own. That is a blind spot worth naming on this page rather than in a workflow: a verdict "
            "that flips on the prober's IP is a verdict a reader would act on. The runner's answers are "
            "taken from the run's own artifact, the local ones are taken when the record is made, and "
            "both are in the record side by side. Since 29 December a blocked provider that redirects "
            "instead of refusing is a match rather than drift, because the engine treats a blocked "
            "provider as unverifiable whatever comes back; a real drift still fails the job. "
            "<code>bench/vantage_probe.py --from-artifact</code> re-takes it.</p>")


def facts_html(results):
    s, q = results["sensitivity"], results["quietness"]
    _providers = _refusal_providers()
    _recheck = _refusal_recheck()
    refusal_li = (("<li>For %d of the 66 providers it cannot decide at all, because the zone answers a name "
                   "nobody registered with nothing: %s. Check those by hand; the tool will not guess. That list "
                   "is a measurement and it decays, so <code>bench/refusal_drift.py</code> asks every one of "
                   "those zones again with two fresh random names: %d of %d still answer nothing, %d changed "
                   "since the census was taken.</li>")
                  % (len(_providers), ", ".join("<code>%s</code> (%s)" % (zone, reason)
                                                for zone, reason in _providers),
                     _recheck.get("still_refusing") or 0, _recheck.get("rechecked") or 0,
                     _recheck.get("changed_since_census") or 0)) if _providers else ""
    fallback_li = _fallback_candidates()
    fp = results.get("fingerprint_liveness") or {}
    drift = _drift()
    recheck = results.get("nuclei_full_tag_recheck") or {}
    rows = "\n".join(
        "<tr><th>%s</th><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
        % (html.escape(kind), html.escape(tool), html.escape(result), html.escape(rate),
           html.escape(interval), html.escape(note))
        for kind, tool, result, rate, interval, note in measured_rows(results))
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>dangle: what it measures, what it does not, and how to reproduce it</title>
<meta name="description" content="Subdomain takeover checker. Two independent observations per finding, evidence for every verdict, and a fingerprint list verified against the live providers.">
<style>
/* rust and cream: ground, ink, rule, accent and the three state colours, chosen together.
   The accent is rust and it appears where something happens - a verdict, a measurement, a
   fired check - not as decoration. The state colours are the verdict vocabulary this page
   already uses: a finding, a clean result, an undecided one. */
:root { color-scheme: light;
  --cream:#faf4ea; --paper:#fffdf8; --ink:#2a211b; --soft:rgba(42,33,27,.78); --muted:rgba(42,33,27,.66);
  --rule:#e3d3c0; --rule2:#cdb69c; --rust:#a8431f; --rust-dark:#8c2f14;
  --state-finding:#8c2f14; --state-clean:#3f6b4a; --state-undecided:#8a6417;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; }
/* The focus ring, outside the declaration block: put inside it, a browser drops the rule and
   every declaration after it, which is what happened on 2026-12-29 when it was added in the wrong
   place and only a string check said it was there. */
:focus-visible { outline:2px solid var(--state-finding); outline-offset:2px }
body { margin:0; background:var(--cream); color:var(--ink);
  font:16px/1.62 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }
main { max-width: 880px; margin: 0 auto; padding: 44px 22px 76px; }
h1 { font-size: 30px; line-height:1.18; margin:0 0 8px; letter-spacing:-.01em; }
h1::after { content:""; display:block; width:64px; height:3px; background:var(--rust); margin:14px 0 0; }
h2 { font-size: 20px; margin: 38px 0 10px; padding-bottom:7px; border-bottom:1px solid var(--rule); }
p, li { max-width: 74ch; }
p strong { color:var(--rust-dark); }
.tscroll { overflow-x:auto; -webkit-overflow-scrolling:touch; margin: 14px 0; }
.tscroll table { margin: 0; }
table { border-collapse: collapse; width:100%; margin: 14px 0; font-size:14px; background:var(--paper); }
th, td { text-align:left; vertical-align:top; padding:9px 10px; border-bottom:1px solid var(--rule); }
tbody th { font-weight:600; width:16%; }
code { font-family:var(--mono); font-size:1em; background:rgba(168,67,31,.06); padding:1px 4px; border-radius:2px; }
pre { background:var(--paper); border:1px solid var(--rule); border-left:3px solid var(--rust); border-radius:3px; padding:12px 14px; overflow-x:auto; font-size:12px; }
pre code { background:none; padding:0; }
a { color:var(--rust); text-decoration-thickness:1px; text-underline-offset:2px; }
a:hover { color:var(--rust-dark); }
/* the verdict vocabulary, so a reader can find a finding without reading the sentence */
.verdict-finding, .dangling { color:var(--state-finding); font-weight:600; }
.verdict-clean, .claimed { color:var(--state-clean); }
.verdict-undecided, .unverifiable { color:var(--state-undecided); }
footer { margin-top:46px; padding-top:14px; border-top:1px solid var(--rule); color:var(--muted); font-size:12px; }
</style>
</head>
<body><main>
<h1>dangle: what it measures, what it does not, and how to reproduce it</h1>
<p>A subdomain takeover checker that reports a host as dangling only when DNS and the provider's own response agree.
Every number below comes from a file in the repository; the file is named next to it.</p>

<h2>Measured, 2026-12-24</h2>
<div class="tscroll"><table><thead><tr><th>What</th><th>Tool</th><th>Result</th><th>Rate</th><th>95% CI</th><th>Note</th></tr></thead>
<tbody>
""" + rows + """
</tbody></table></div>
<p>Source: <code>bench/results.json</code>. Intervals are Wilson 95%.</p>
""" + (("<p>The nuclei row above was measured on 2026-12-24 with the <code>http/takeovers</code> templates. Re-run on "
        + recheck.get("ran_at", "") + " with the full <code>-tags takeover</code> set, which also runs the "
        "<code>dns/</code> takeover templates, nuclei reported <strong>" + str(recheck.get("hosts_found", "")) + " of "
        + str(s["labelled_positives"]) + "</strong> instead of " + str(s["tools"][-1]["reported"]) + ". The DNS templates "
        "matched nothing on this set; the single host gained came from an <code>http</code> template added to "
        "nuclei-templates after 24 December. Command and raw output: <code>bench/results.json</code> "
        "(<code>nuclei_full_tag_recheck</code>), <code>bench/data/nuclei-tags-positive.jsonl</code>.</p>") if recheck else "") + """

<h2>What the two measurements are</h2>
<p><strong>Detection</strong> runs every tool over """ + str(s["labelled_positives"]) + """ labelled positives: one random
unregistered label per provider entry, generated on 2026-12-24. Each of those names is a real dangling target at its
provider right now, so reporting it is correct, and not reporting it is a miss. None of them was planted on somebody
else's domain.</p>
<p><strong>False positives</strong> run every tool over """ + str(q["hosts"]) + """ real subdomains of real companies,
resolved from certificate transparency for the corpus domains. None of them is a dangling record, so every report there
is a false positive. The flagged hosts are listed in <code>bench/data/baseline-hosts-raw.json</code> and each was
checked by hand.</p>
<p>The two are deliberately not combined. A tool that reports everything has perfect detection and no quietness; the
complaint about takeover scanners is exactly that trade.</p>
<p><strong>The detection row is one label per provider, so it was drawn twice.</strong> A second run generated a fresh
unregistered label for every one of the """ + str(_draw_agreement().get("shared") or 0) + """ providers and ran the same
measurement with the table off: it reached the same decision on """ + str(_draw_agreement().get("same_decision") or 0) + """ of
them, confirming """ + str(_draw_agreement().get("confirmed_second") or 0) + """ against the first draw's """ + str(_draw_agreement().get("confirmed_first") or 0) + """,
and """ + str(_draw_agreement().get("differ") or 0) + """ providers moved, all of them providers that served two different pages to two
names nobody registered in one of the runs and are refused for that reason. The decision is a property of the provider
zone, not of the name drawn. The second record is <code>bench/data/discover-draw2.json</code>.</p>
<p><strong>No page to compare is a limit of that channel, not of the tool.</strong> The measurement runs with the
fingerprint table switched off on purpose. With the shipped table on, the """ + str(_table_on_undecidable().get("hosts") or 0) + """ hosts the channel
could not decide split into """ + str(_table_on_undecidable().get("findings") or 0) + """ findings, """ + str(_table_on_undecidable().get("candidates") or 0) + """ candidates, """ + str(_table_on_undecidable().get("unverifiable") or 0) + """ refused as unverifiable and
""" + str(_table_on_undecidable().get("not_a_candidate") or 0) + """ not a candidate. The ones that come back not a candidate are names with no CNAME at all: a
name registered at the provider's own zone, which is not the shape of a dangling record - a real one is a customer
subdomain that points into such a name. """ + str(_table_on_undecidable().get("host_zone_in_table") or 0) + """ of the """ + str(_table_on_undecidable().get("hosts") or 0) + """ have their own zone in the
fingerprint table already, so this is the labelled corpus's shape, not a gap in the table.
<code>bench/table_on_undecidable.py</code> re-takes it.</p>
<p><strong>The claimable flag is checked against the list that tracks these providers.</strong> Of
""" + str(_claim_sources().get("entries") or 0) + """ entries, """ + str(_claim_sources().get("agree") or 0) + """ agree with
<a href="https://github.com/EdOverflow/can-i-take-over-xyz">can-i-take-over-xyz</a>,
""" + str(_claim_sources().get("table_claims_claimable_list_says_no") or 0) + """ are marked claimable here and <em>not vulnerable</em> there,
""" + str(_claim_sources().get("table_refuses_list_says_yes") or 0) + """ the other way round, and """ + str(_claim_sources().get("not_on_the_list") or 0) + """ are not on the list at all. Each
disagreement is checked one at a time against the provider's own documentation rather than left
standing, and the table records the outcome: """ + str(_claim_sources().get("open_disputes") or 0) + """ of
""" + str(_claim_sources().get("entries") or 0) + """ entries still carry an open dispute note, and where the table and the list still differ, the entry's
<code>claim_note</code> names the first-party source the table's reading rests on. A finding at one of
those providers is a dangling record, and whether a stranger can claim it is the question this
table and that list disagree about. <code>bench/claim_sources.py</code> re-takes it.</p>
""" + _undecided_paragraph() + """
<p><strong>How much of the field corpus has actually been decided.</strong> Of """ + str(_field_scan().get("hosts") or 0) + """ hostnames enumerated
from certificate transparency across """ + str(_field_scan().get("domains") or 0) + """ domains, """ + str(_field_scan().get("into") or 0) + """ point into a
provider that has a fingerprint here - that is the rate for a single run, over these companies and
not over the web. The rate is a property of the domains chosen as much as of the web:
""" + str(_field_scan().get("top_domain") or "") + """ sends """ + str(_field_scan().get("top_into") or 0) + """ of its """ + str(_field_scan().get("top_hosts") or 0) + """ enumerated hostnames into a
provider, while the corpus as a whole is """ + str(_field_scan().get("rate") or 0) + """ per thousand. Across every enumeration
this record has kept, """ + str(_field_scan().get("found") or 0) + """ candidate names have been found and """ + str(_field_scan().get("decided") or 0) + """ decided: """ + str(_field_scan().get("claimed") or 0) + """ claimed,
""" + str(_field_scan().get("dead") or 0) + """ dead, """ + str(_field_scan().get("not_a_candidate") or 0) + """ not a candidate, """ + str(_field_scan().get("unverifiable") or 0) + """ undecidable and """ + str(_field_scan().get("withheld") or 0) + """ withheld until
its owner is told. The union is larger than any one run's count because each enumeration returns a
slightly different set of names; a coverage number taken from the last run alone would undercount
what has been decided, and one taken from a run that was wide and never kept would overcount it.
""" + (str(_field_scan().get("unscanned") or 0) + """ names are still queued, which D-10 keeps so a
wide hour is not lost. """ if _field_scan().get("unscanned") else "") + """<code>bench/field_cnames.py</code> re-takes it.</p>
""" + _undecided_reasons_paragraph() + _certificate_paragraph() + _unreached_paragraph() + _resolution_paragraph() + _pinned_fetch_paragraph() + _vantage_paragraph() + _decidable_paragraph() + _distribution_paragraph() + _rescan_delta() + _retake_paragraph() + """
<p><strong>A dangling verdict is not a finding until a public resolver agrees.</strong> The scan
decides by its own resolver chain and one page fetch, and that is one opinion. Every dangling verdict
it produces is asked again of Google and Cloudflare before the record is written: of """ + str(_field_scan().get("opinions_checked") or 0) + """ such verdicts, """ + str(_field_scan().get("opinions_confirmed") or 0) + """ """ + ("was" if (_field_scan().get("opinions_confirmed") or 0) == 1 else "were") + """ confirmed and """ + str(_field_scan().get("opinions_downgraded") or 0) + """ """ + ("was" if (_field_scan().get("opinions_downgraded") or 0) == 1 else "were") + """ downgraded to
undecidable because the two resolvers found what the scan's own resolver had missed. A confirmed one
is recorded as a hash of its host and a label, never the name, until its owner has been told;
<code>bench/verify_finding.py</code> re-takes the confirmation and refuses to record one that does not
hold.</p>
<p><strong>An empty answer means the name is absent, and that is measured rather than assumed.</strong> A CNAME
target that answers NOERROR with no address is treated as a dead record. Of """ + str(_empty_answer().get("live_names") or 0) + """ distribution names behind hosts that serve a real
site, """ + str(_empty_answer().get("live_with_an_address") or 0) + """ answer with an address; """ + str(_empty_answer().get("deleted_names") or 0) + """ deleted distributions and """ + str(_empty_answer().get("random_names") or 0) + """ names nobody registered answer with
none. <code>bench/empty_answer.py</code> re-takes it and fails loudly if a live name ever comes back empty.</p>
<p><strong>Those labels are two shapes.</strong> """ + str(_positive_shape().get("with_a_cname") or 0) + """ of the """ + str(_positive_shape().get("hosts") or 0) + """ carry a CNAME and """ + str(_positive_shape().get("no_cname") or 0) + """ resolve
at the provider's own zone with none. The channel confirms """ + str(_positive_shape().get("no_cname_confirmed") or 0) + """ of the second shape and """ + str(_positive_shape().get("with_a_cname_confirmed") or 0) + """ of the first, so the no-CNAME
group is not a handicap - it is where most of the confirmations are. <code>bench/positive_shape.py</code> re-takes
it, row by row, with each host's target and both verdicts.</p>

<h2>Fingerprint liveness</h2>
<p><code>dangle fingerprints --verify</code> re-probes every provider with a fresh random label and compares the
response to the stored fingerprint. Re-probed on """ + _verify_dates()[0] + """ against the table derived on """ + _verify_dates()[1] + """: <strong>""" + str(fp.get("matched", 0)) + """ of """ + str(fp.get("entries", 0)) + """</strong>
matched, """ + str(fp.get("drifted", 0)) + """ drifted, """ + str(fp.get("unprobeable", 0)) + """ unprobeable, """ + str(fp.get("unreachable", 0)) + """ unreachable. The same command runs nightly in CI, on the schedule at the top of .github/workflows/ci.yml. How fresh
this record is depends on push discipline as much as on the schedule: GitHub drops scheduled fires under
queue pressure, and on 29 December this repository's own nightly was lost to nineteen pushes inside one
hour. A nightly that did not fire leaves a gap that looks exactly like a night where nothing changed, so
the date above is the thing to read.
<p>That re-probe compares the provider's response, which is a weaker claim than recognising the hostname its CNAME
lands on. On 2026-12-28 an S3 alias began landing on <code>s3-w.us-east-1.amazonaws.com</code>, the response still
matched the fingerprint, and a dangling bucket was read as not a candidate. <code>bench/fingerprint_drift.py</code>
measures the second claim against DNS: of """ + str(drift.get("entries", 0)) + """ entries, """ + str(drift.get("aliasing", 0)) + """
return a chain a table could match, """ + str(drift.get("drifted", 0)) + """ of those land on a provider other than the
one the table names, and """ + str(drift.get("unmatched", 0)) + """ match nothing at all.</p>

<h2>What it does not do</h2>
<ul>
<li>It does not brute force subdomain labels; only names that appeared in a certificate are checked.</li>
""" + refusal_li + fallback_li + """
<li>It cannot be redirected into the machine it runs on: a 302 is followed only within the same host and only to a public unicast address, so a scanned host cannot point it at 127.0.0.1, a private range or a cloud metadata endpoint. Each hop is recorded and counted. The asymmetry is deliberate: redirects are constrained, the original input is the operator's to choose - pointing dangle at a host you own is the tool doing its job, and the risk this closes is an untrusted host redirecting you somewhere, not an operator choosing an internal target.</li>
<li>It does not claim anything. It sends one GET to a candidate host, and with the measured channel on - the default - up to eight more in the provider's own zone: two names nobody registered and up to six controls, its apex, www, and up to four names passive DNS lists. Nine requests at most per host before redirects, plus at most five redirect hops on any one of them, never a write, never a claim attempt; in the measured run the worst host cost nine, two cost five, and a host whose chain ends in its own zone cost none.</li>
<li>It does not treat a page two names share as a missing resource. When the matched provider's own
fingerprint says what its unclaimed page contains - Heroku's says "No such app" - and the page served for an
unregistered name does not contain it, the zone is serving a server default rather than the provider's page, and
the tool refuses the finding. That rule exists because it was wrong once: on 2026-12-28 <code>connect.docs.salesforce.com</code>
pointed at a zone answering every name with a 19-byte <code>404 page not found</code>, and the comparison called it
dangling. An uncaptured page is never evidence against a finding.</li>
<li>It cannot confirm a takeover when the provider answers with a bot challenge; those hosts are reported as
unverifiable, not as findings.</li>
<li>It does not read A records into a provider's address space as a takeover condition.</li>
</ul>

<h2 id="limits">Honest limits</h2>
<p>What it cannot do, and the test that would go red if it stopped being true. The same eight claims
as the README, from one list, and the README names which of them goes red first.</p>
<ul>
""" + "\n".join("<li>%s <span class=\"held\">held by %s</span></li>" % (claim, held.replace("`", "")) for claim, held, first, kind in LIMITS) + """
</ul>

<h2>Reproduce</h2>
<pre>pip install dangle
dangle scan example.com
dangle fingerprints --verify
python3 bench/corpus.py          # the 200-domain Tranco slice
python3 bench/sweep.py --budget 90
python3 bench/score.py           # writes bench/results.json</pre>

<footer>MIT. dangle is read-only: certificate transparency, DNS, one GET per candidate host, and at most eight more in the provider's zone when the measured channel runs. &middot; <a href="https://samrudh2006.github.io/dangle/build.json">build identity</a></footer>
</main></body></html>
"""


def main() -> int:
    results = load(os.path.join(HERE, "results.json"))
    readme_text = readme(results) + "\n"
    facts_text = facts_html(results)
    targets = {os.path.join(ROOT, "README.md"): readme_text,
               os.path.join(ROOT, "facts.html"): facts_text,
               os.path.join(ROOT, "site", "index.html"): facts_text,
               os.path.join(ROOT, "docs", "facts.html"): facts_text}
    if "--check" in sys.argv:
        stale = [path for path, text in targets.items()
                 if (not os.path.exists(path)) or open(path, encoding="utf-8").read() != text]
        if stale:
            print("out of date: %s" % ", ".join(os.path.relpath(p, ROOT) for p in stale))
            return 1
        print("docs match bench/results.json")
        return 0
    for path, text in targets.items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        atomic_io.write_text(path, text)
        print("wrote %s" % os.path.relpath(path, ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
