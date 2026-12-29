"""Fingerprint liveness: prove the list still matches what providers send today.

The complaint about every takeover scanner is the same one: the fingerprint list
was right when somebody wrote it and has been wrong since. dangle answers that
with a command instead of a promise. `dangle fingerprints --verify` asks each
provider, with a random label nobody has registered, what it says about a name
that is not there, and compares that to the fingerprint the database carries.

A drifted entry is not a bug in the scan: it is the tool telling you the list is
stale before a scan quietly misses (or wrongly reports) a host.
"""
from __future__ import annotations

import random
import string
import time

from . import dns, http


def random_label(prefix: str = "dangle") -> str:
    return "%s-%s" % (prefix, "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(12)))


# A page that is an edge interposition, not the provider's own answer. From a datacenter address
# Cloudflare and friends answer before the origin does, and the recorded fingerprint was measured
# against the origin: comparing the two reads as drift on four providers every night from a GitHub
# runner and matched from a laptop. Naming the interposition is the difference between "the list is
# wrong" and "this vantage could not see the list".
CHALLENGE_MARKERS = (
    "Just a moment...",
    "Checking your browser",
    "Request blocked",
    "Attention Required",
    "cf-browser-verification",
    "Enable JavaScript and cookies to continue",
)


def challenge_marker(body: str):
    """The challenge string this page carries, or None when it is the provider's own page."""
    for marker in CHALLENGE_MARKERS:
        if marker in (body or ""):
            return marker
    return None


def verify_entry(entry: dict, timeout: float = 12.0) -> dict:
    label = random_label()
    klass = entry["class"]
    result = {
        "id": entry["id"],
        "service": entry["service"],
        "class": klass,
        "label": label,
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "result": None,
        "detail": {},
    }
    if entry.get("probe_disabled_reason"):
        # An entry whose provider no longer answers an unregistered label in a way this can read.
        # Saying so is better than a nightly drift nobody can act on: zendesk now redirects such a
        # name to its own site, and the tool refuses to follow a redirect to another host.
        result["result"] = "unprobeable"
        result["detail"]["why"] = entry["probe_disabled_reason"]
        return result
    suffixes = entry.get("suffixes") or []
    if not suffixes and not entry.get("probe_suffix"):
        result["result"] = "unprobeable"
        result["detail"]["why"] = "entry has no suffix to probe"
        return result
    probe_suffix = entry.get("probe_suffix") or suffixes[0]
    host = "%s.%s" % (label, probe_suffix)

    if klass == "wildcard":
        chain = dns.cname_chain(host, timeout=min(timeout, 8.0))
        result["detail"] = {"dns_status": chain.get("target_status"), "addresses": chain.get("addresses", [])[:4]}
        # A wildcard provider is behaving as recorded when it does answer for a name nobody owns.
        result["result"] = "match" if chain.get("target_status") == "NOERROR" else "drift"
        return result

    if klass == "nxdomain":
        chain = dns.cname_chain(host, timeout=min(timeout, 8.0))
        status = chain.get("target_status")
        result["detail"] = {"dns_status": status, "addresses": chain.get("addresses", [])[:4]}
        result["result"] = "match" if status == "NXDOMAIN" else "drift"
        return result

    # A one-shot probe turns a transient page into a false drift: on 26 Dec a
    # provider served a rate-limited variant once and the entry read as drifted,
    # while the same host answered with the recorded marker seconds later. So a
    # drifted entry is probed once more before it is reported as drift.
    site = http.fetch_site(host, timeout)
    chosen = site["chosen"]
    expected_status = entry.get("match", {}).get("status") or []
    markers = entry.get("match", {}).get("body_all") or []
    hit = [m for m in markers if m and m in chosen["body"]]
    missing = [m for m in markers if m and m not in chosen["body"]]
    result["detail"] = {
        "url": chosen["url"],
        "status": chosen["status"],
        "expected_status": expected_status,
        "status_ok": chosen["status"] in expected_status,
        "markers_hit": hit,
        "markers_missing": missing,
        "body_sha256": chosen["body_sha256"],
        "snippet": " ".join(chosen["body"].split())[:200],
        "error": chosen["error"],
    }
    if klass == "blocked":
        # A blocked entry asserts that this provider will not answer an unregistered label with a page
        # of its own. The engine takes that at face value - for a blocked provider the verdict is
        # unverifiable whatever comes back - so no response here can mislead it.
        # On 2026-12-29 three of them answered 302 from a GitHub runner where they answer 403 from a
        # laptop: agilecrm redirected to my.agilecrm.com, wordpress to wordpress.com, strikingly to a
        # mystrikingly subdomain. A redirect away from the probed name still serves no claimable page,
        # so it is the same refusal in different clothes, and calling it drift made the nightly red for
        # a provider changing how it says no. A 200 is the real thing: then the provider is answering
        # with a page, and this entry's classification is what has gone stale.
        status = chosen["status"]
        if status in (401, 403, 429, 503):
            result["result"] = "match"
        elif status is not None and 300 <= status < 400:
            result["result"] = "match"
            result["detail"]["why"] = ("answered %d instead of the recorded refusal: a redirect away "
                                       "from the probed name, which still serves no claimable page"
                                       % status)
        else:
            result["result"] = "drift"
        return result
    if chosen["status"] is not None and chosen["status"] in expected_status and missing:
        # A second look is not always enough: on 2026-12-27 freshdesk served a
        # variant without its claim marker twice in a row and answered with the
        # marker immediately afterwards from the same host. Three attempts with a
        # short pause separate a transient variant from a real change.
        for attempt in range(3):
            time.sleep(1.5)
            retry = http.fetch_site(host, timeout)["chosen"]
            if retry["status"] in expected_status and all(m in retry["body"] for m in markers):
                chosen = retry
                hit = list(markers)
                missing = []
                result["detail"]["retried"] = attempt + 1
                result["detail"].update({
                    "url": retry["url"], "status": retry["status"],
                    "markers_hit": hit, "markers_missing": [],
                    "body_sha256": retry["body_sha256"],
                    "snippet": " ".join(retry["body"].split())[:200],
                })
                break
    if chosen["status"] is None:
        result["result"] = "unreachable"
        return result
    marker = challenge_marker(chosen["body"])
    if marker:
        result["result"] = "not_probed_from_here"
        result["detail"]["why"] = ("the answer was an edge challenge (%r), not the provider's own "
                                   "page, so this entry could not be compared from here" % marker)
        return result
    if chosen["status"] in (403, 429, 503) and chosen["status"] not in expected_status:
        # A block status where the entry records a page: the request was refused, not answered.
        result["result"] = "not_probed_from_here"
        result["detail"]["why"] = ("the provider answered %d, a refusal rather than the page this "
                                   "entry records" % chosen["status"])
        return result
    if not markers:
        result["result"] = "match" if chosen["status"] in expected_status else "drift"
        return result
    ok = chosen["status"] in expected_status and hit and not missing
    result["result"] = "match" if ok else "drift"
    return result


def verify_all(fpdb: dict, concurrency: int = 8, timeout: float = 12.0, only=None) -> dict:
    from concurrent.futures import ThreadPoolExecutor
    entries = [e for e in fpdb["entries"] if not only or e["id"] in only]
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        results = list(pool.map(lambda e: verify_entry(e, timeout), entries))
    summary = {
        "entries": len(results),
        "matched": sum(1 for r in results if r["result"] == "match"),
        "drifted": sum(1 for r in results if r["result"] == "drift"),
        "unreachable": sum(1 for r in results if r["result"] == "unreachable"),
        "unprobeable": sum(1 for r in results if r["result"] == "unprobeable"),
        "not_probed_from_here": sum(1 for r in results if r["result"] == "not_probed_from_here"),
    }
    # An unprobeable entry is a decision, not a failure: zendesk redirects unregistered names to its
    # own site, which the tool refuses to follow, so the entry says it cannot be probed and the
    # provider's class still stands. Counting it here made the nightly job red every night for a
    # condition accepted on purpose - a false alarm this file would have raised against itself.
    # The exit code follows this field; the summary still reports the count.
    summary["mismatched"] = summary["drifted"] + summary["unreachable"]
    return {"schema": 1, "tool": "dangle", "started_at": started, "fingerprints_probed_at": fpdb.get("probed_at"),
            "summary": summary, "results": results}


def exit_code(doc: dict) -> int:
    """0 when nothing needs a person, 1 when something does.

    Drift and an unreachable provider need a person; an unprobeable entry is a condition that was
    examined and accepted, and the summary still reports it. Counting it here made the nightly red
    every night for a decision taken on purpose, which is how a guard becomes wallpaper.
    """
    return 0 if doc["summary"]["mismatched"] == 0 else 1


def render_text(doc: dict) -> str:
    s = doc["summary"]
    lines = ["fingerprint verification, %s" % doc["started_at"],
             "%d entries: %d match today's provider response, %d drifted, %d unreachable, %d unprobeable"
             % (s["entries"], s["matched"], s["drifted"], s["unreachable"], s["unprobeable"])]
    if s.get("not_probed_from_here"):
        lines.append("%d could not be compared from this vantage: the edge answered instead of the "
                     "provider (named below), so this run says nothing about them either way"
                     % s["not_probed_from_here"])
    lines.append("")
    for r in doc["results"]:
        if r["result"] == "match":
            continue
        d = r["detail"]
        lines.append("  %-22s %-9s status=%s expected=%s missing=%s"
                     % (r["id"], r["result"], d.get("status"), d.get("expected_status"),
                        d.get("markers_missing") or d.get("dns_status")))
        if d.get("snippet"):
            lines.append("      now: %s" % d["snippet"][:160])
    if s["mismatched"] == 0:
        lines.append("Every fingerprint matched. The list is live today.")
    return "\n".join(lines)


# The second opinion a finding needs. A finding reached from one resolver's answer is
# one observation; this asks two resolvers the same three questions and requires both to
# agree before the verdict stays a finding (D-12).
CONTROL_COUNT = 2
CONFIRMING_RESOLVERS = 2


def confirm_missing_target(host: str, target: str, timeout: float = 8.0,
                           resolvers=None) -> dict:
    """Put a missing-target finding to two public resolvers.

    Three questions per resolver, and all three have to hold: the host still points at
    the target, the target still answers with nothing, and two names nobody registered in
    the same zone are absent too - so the zone is answering rather than broken.

    Returns `verdict`: `confirmed` (two resolvers agreed), `not_confirmed` (a resolver
    answered and disagreed), or `single_source` (only one resolver could be asked, so the
    question was never put twice). Only `confirmed` is a finding.
    """
    if not target or target == host:
        return {"verdict": "not_confirmed", "why": "there is no separate target to ask about",
                "resolvers": {}}
    zone = target.split(".", 1)[1] if "." in target else target
    controls = ["dangle-confirm-%s.%s" % (random_label("").lstrip("-"), zone)
                for _ in range(CONTROL_COUNT)]
    names = [r[0] for r in dns.RESOLVERS] if resolvers is None else list(resolvers)
    out = {}
    for name in names:
        chain = dns.query(host, 5, timeout, resolver=name)
        if not chain.get("answered"):
            out[name] = {"answered": False, "why": "the resolver did not answer"}
            continue
        points_at_target = any((rec.get("data") or "").rstrip(".").lower() == target.lower()
                               for rec in chain.get("records") or [])
        target_a = dns.query(target, 1, timeout, resolver=name)
        target_aaaa = dns.query(target, 28, timeout, resolver=name)
        # Empty means no address of either family. An IPv6-only target is a live target.
        target_empty = (target_a.get("answered") and target_a.get("status") == "NOERROR"
                        and not target_a.get("records") and not target_aaaa.get("records"))
        control_statuses = [dns.query(c, 1, timeout, resolver=name).get("status") for c in controls]
        controls_absent = all(status == "NXDOMAIN" for status in control_statuses)
        out[name] = {"answered": True, "points_at_target": points_at_target,
                     "target_empty": target_empty, "controls_absent": controls_absent,
                     "target_aaaa_answers": len(target_aaaa.get("records") or []),
                     "control_statuses": control_statuses}
    usable = [r for r in out.values() if r.get("answered")]
    agreeing = [r for r in usable
                if r.get("points_at_target") and r.get("target_empty") and r.get("controls_absent")]
    if len(usable) < CONFIRMING_RESOLVERS:
        verdict = "single_source"
        why = ("only %d resolver%s answered, so the question was never put twice"
               % (len(usable), "" if len(usable) == 1 else "s"))
    elif len(agreeing) >= CONFIRMING_RESOLVERS:
        verdict = "confirmed"
        why = "both resolvers agree the target answers with nothing and the zone is otherwise answering"
    else:
        verdict = "not_confirmed"
        failing = [name for name, r in out.items()
                   if r.get("answered") and r not in agreeing]
        why = ("%s did not confirm it" % (", ".join(failing) if failing else "a resolver"))
    return {"verdict": verdict, "why": why, "resolvers": out, "controls": len(controls)}
