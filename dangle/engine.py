"""The verdict engine.

A takeover claim is a claim about the world, so dangle will only make one when
two independent observations agree:

  1. DNS says the host is a CNAME into a provider that hands out names
     (the record exists and points somewhere it should not).
  2. The provider itself says the resource is not there (its own "no such app"
     page, or the name does not resolve at all).

Everything short of that is reported as what it is: a candidate that needs a
human, an unverifiable host behind a WAF, or a dead record that nobody can
claim. That is the whole design: the tool is quiet on purpose, and the evidence
for every verdict is in the report so a reviewer can disagree with it.
"""
from __future__ import annotations

import json
import os
import random
import string
import time
from importlib import resources

from . import dns, http

FINDING = "dangling"
CANDIDATE = "candidate"
CLAIMED = "claimed"
UNVERIFIABLE = "unverifiable"
DEAD = "dead_cname"
NOT_A_CANDIDATE = "not_a_candidate"
UNRESOLVED = "unresolved"

VERDICT_ORDER = [FINDING, CANDIDATE, UNVERIFIABLE, DEAD, CLAIMED, NOT_A_CANDIDATE, UNRESOLVED]

# A negative answer is the one answer that decides a verdict, so it is the one that gets a second
# attempt. Measured 2026-12-29 (D-28): one row answered NXDOMAIN and then NOERROR four times in five
# DoH attempts, and two passes of the same script over the same 84 rows disagreed about how many rows
# would have changed. A verdict built on the first attempt is the attempt's luck.
SECOND_ATTEMPT_DELAY = 1.0


def _absent_name_control(host: str, zone: str, timeout: float = 8.0) -> dict:
    """Ask the same zone about a label nobody would have registered, and say what came back.

    The signal this supports is "the name is absent in a live provider zone". Without the control a
    wildcarded zone produces that signal for every name inside it, which would turn a provider that
    answers everything into a list of findings. Three outcomes, and the third is not a no:
    the control is absent too (the zone answers absent names normally), the control resolves (the
    zone is wildcarded, so this name's absence says something specific), or the control did not get
    an answer (cannot decide, and the caller must not read it as "not a candidate").
    """
    label = "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(12))
    name = "%s.%s" % (label, zone)
    asked = dns.query(name, 1, timeout=min(timeout, 8.0), fresh=True)
    answered = bool(asked.get("answered"))
    records = asked.get("records") or []
    return {
        "queried": name,
        "answered": answered,
        "status": asked.get("status"),
        "addresses": [r.get("data") for r in records][:4],
        "resolvers_asked": asked.get("resolvers_asked"),
        "agreeing_resolvers": asked.get("agreeing_resolvers"),
        "absent_too": bool(answered and not records and asked.get("status") == "NXDOMAIN"),
        "wildcarded": bool(answered and records),
    }

def _second_attempt(name: str, expected: str, timeout: float = 8.0) -> dict:
    """Ask the same question again, past the cache, and say whether the negative still stands.

    Only an answered, empty answer with the same status agrees with the first attempt. Records on
    the second attempt contradict it. An attempt that did not answer, or whose resolvers disagreed,
    says nothing either way - and "says nothing" is not "agrees".
    """
    time.sleep(SECOND_ATTEMPT_DELAY)
    second = dns.query(name, 1, timeout=min(timeout, 8.0), fresh=True)
    stands = (bool(second.get("answered")) and not second.get("records")
              and second.get("status") == expected)
    return {"stands": stands, "status": second.get("status"),
            "addresses": [r.get("data") for r in (second.get("records") or [])][:4],
            "resolvers_asked": second.get("resolvers_asked"),
            "agreeing_resolvers": second.get("agreeing_resolvers")}


def _checked(doc, where: str) -> dict:
    """A fingerprint file with no entries decides nothing, and a run that decides
    nothing still prints "no dangling records found" - which is the one output
    this tool must never produce by accident. So the shape is checked, not
    assumed."""
    if not isinstance(doc, dict) or not isinstance(doc.get("entries"), list) or not doc["entries"]:
        raise ValueError("%s has no fingerprint entries: a database is {\"entries\": [...]}" % where)
    return doc


def load_fingerprints(path: str | None = None) -> dict:
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            return _checked(json.load(fh), path)
    with resources.files("dangle").joinpath("fingerprints.json").open("r", encoding="utf-8") as fh:
        return _checked(json.load(fh), "fingerprints.json")


def _norm_name(value) -> str:
    """A DNS name as the resolver may spell it: lower case, no trailing root dot.

    DNS names are case-insensitive and the canonical form ends in a root dot, so a
    resolver is free to answer `ACME.HerokuApp.COM.` for `acme.herokuapp.com`. Comparing
    those as strings made a provider match fail, and a failed match reads downstream as
    "not a candidate" - a real dangling host quietly filed as a working one. Measured
    2026-12-28 against the table: `X.GITHUB.IO` and `x.github.io.` both matched nothing
    while `x.github.io` matched github-pages.
    """
    return (value or "").strip().lower().rstrip(".")


def _first_match(value: str, fpdb: dict, skip_shared: bool = False) -> dict | None:
    """The first entry whose suffix or fragment this name belongs to."""
    value = _norm_name(value)
    if not value:
        return None
    for entry in fpdb["entries"]:
        if skip_shared and entry.get("shared_cdn"):
            continue
        for suffix in entry.get("suffixes", []):
            suffix = _norm_name(suffix)
            if suffix and (value == suffix or value.endswith("." + suffix)):
                return dict(entry, matched_target=value, matched_on="suffix:%s" % suffix)
        for frag in entry.get("suffix_contains", []):
            frag = _norm_name(frag)
            if frag and frag in value:
                return dict(entry, matched_target=value, matched_on="contains:%s" % frag)
    return None


def _entry_for(provider, fpdb):
    """The table entry a verdict names, or None.

    The provider dict carried on a record holds the fields a verdict needs, not the whole
    entry, and the fields that change how a refusal is read live in the table.
    """
    if not provider or not fpdb:
        return None
    for entry in fpdb.get("entries") or []:
        if entry.get("id") == provider.get("id"):
            return entry
    return None


def _marker_missing(provider, measured, fpdb=None):
    """The provider string its unclaimed page must contain, when the page did not contain it.

    None means "cannot tell": no provider entry, no marker, or the page was not captured -
    and an uncaptured page must never be treated as evidence against a finding.
    """
    if not provider:
        return None
    match = provider.get("match") or {}
    if not match and fpdb is not None:
        # The provider dict handed around carries the fields the verdict needs, not the
        # whole table entry - the markers live in the table, so ask it by id.
        for entry in fpdb.get("entries") or []:
            if entry.get("id") == provider.get("id"):
                match = entry.get("match") or {}
                break
    markers = list(match.get("body_all") or []) + list(match.get("body_any") or [])
    if not markers:
        return None
    pages = measured.get("unregistered") or []
    if not pages or pages[0].get("head") is None:
        return None
    head = pages[0]["head"].lower()
    for marker in markers:
        if marker.lower() in head:
            return None
    return markers[0]


def match_provider(chain: dict, fpdb: dict) -> dict | None:
    """Find the provider entry whose suffix a CNAME target belongs to.

    Only CNAME targets are considered. An A record into a provider's address
    space is not a takeover condition, and treating it as one is how a scanner
    ends up flagging a working site.
    """
    targets = [hop["target"] for hop in chain.get("hops", []) if hop.get("target")]
    best = None
    for target in targets:
        best = _first_match(target, fpdb)
        if best:
            # A target that IS the provider's zone root is not a name inside it: nobody can claim
            # unbouncepages.com at Unbounce, so a CNAME pointing there is not a dangling record.
            # Measured 2026-12-28 on find.uniplaces.com, which the tool reported as a finding.
            suffixes = best.get("suffixes") or []
            if target.lower().rstrip(".") in [x.lower().rstrip(".") for x in suffixes]:
                best = None
                continue
            break
    if best is None or not best.get("shared_cdn"):
        return best
    # The CNAME now names a shared CDN, so the target cannot say which provider the
    # chain runs through: five providers moved behind cloudfront, fastly or an ELB and
    # were being attributed to the CDN instead of to themselves (bench/fingerprint_drift.py
    # measured it). The provider's own zone still appears in the chain, either as the
    # host under their zone or as a hop on the way, so prefer that name over the CDN.
    for hop in chain.get("hops", []):
        name = hop.get("name")
        if not name:
            continue
        found = _first_match(name, fpdb, skip_shared=True)
        if found:
            found["matched_on"] = "source-zone:" + found["matched_on"].split(":", 1)[1]
            found["shared_cdn_target"] = best.get("matched_target")
            return found
    return best


def _match_host_as_target(host: str, fpdb: dict) -> dict | None:
    host = host.lower().rstrip(".")
    for entry in fpdb["entries"]:
        for suffix in entry.get("suffixes", []):
            if host == suffix:
                # The provider's own zone root, not a name inside it. Matching it as a target
                # made `dangle probe herokuapp.com` report Heroku's own apex as a finding, on the
                # strength of Heroku answering "No such app" for a name that is not an app -
                # measured 2026-12-28. The flag lets the caller say why instead of claiming it.
                return dict(entry, matched_target=host, matched_on="suffix:%s" % suffix,
                            matched_the_zone_itself=True)
            if host.endswith("." + suffix):
                return dict(entry, matched_target=host, matched_on="suffix:%s" % suffix)
        for frag in entry.get("suffix_contains", []):
            if frag in host:
                return dict(entry, matched_target=host, matched_on="contains:%s" % frag)
    return None


def _zone_root_of(name: str, fpdb: dict) -> str | None:
    """The provider whose zone root this name is, or None.

    A target equal to a provider's suffix is the provider's own name. A CNAME pointing there is
    not a dangling record, and the measured channel cannot say otherwise: the apex serves the
    provider's unregistered-name page because that is what it is, so the differential matches by
    construction. Measured 2026-12-28 on find.uniplaces.com, reported as a finding.
    """
    name = (name or "").lower().rstrip(".")
    if not name:
        return None
    for entry in fpdb["entries"]:
        for suffix in entry.get("suffixes", []):
            if name == suffix.lower().rstrip("."):
                return entry.get("id")
    return None


def _body_markers(entry: dict, body: str) -> tuple[list, list]:
    markers = entry.get("match", {}).get("body_all", []) or []
    hit = [m for m in markers if m and m in body]
    missing = [m for m in markers if m and m not in body]
    return hit, missing


def _fingerprint_check(host: str, fpdb: dict, do_http: bool = True, timeout: float = 10.0,
                       assume_target: bool = False, confirm=None) -> dict:
    """The table's answer for one hostname, with its evidence."""
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    chain = dns.cname_chain(host, timeout=min(timeout, 8.0))
    record = {
        "host": host.lower().rstrip("."),
        "checked_at": started,
        "dns": chain,
        "verdict": UNRESOLVED,
        "reason": None,
        "provider": None,
        "http": None,
        "evidence": {},
    }
    if not chain.get("answered"):
        record["reason"] = "resolver_unreachable"
        record["evidence"]["note"] = "no DoH resolver answered; the host is unknown, not missing"
        return record

    # A chain that never ends is not a chain with no provider in it. It used to fall
    # through to "no_cname_into_a_takeover_prone_provider" - a decided verdict, and a
    # false statement about a host that has two CNAMEs and a loop between them.
    hops = chain.get("hops") or []
    if any(h.get("note") == "loop" for h in hops):
        looped = [h.get("name") for h in hops]
        record["verdict"] = UNVERIFIABLE
        record["reason"] = ("the CNAME chain loops back on itself (%s), so there is no target to ask "
                            "about" % " -> ".join(n for n in looped if n))
        return record
    if any(h.get("status") == "CNAME" and _norm_name(h.get("target")) == _norm_name(record["host"])
           for h in hops):
        # A record that points at its own name is broken, and it is still a CNAME. Saying
        # "no CNAME into a takeover-prone provider" about it is a false statement about a
        # host that has one.
        record["verdict"] = UNVERIFIABLE
        record["reason"] = "the CNAME points at the name itself, so there is no target to ask about"
        return record
    if chain.get("target_status") == "TOO_MANY_HOPS":
        record["verdict"] = UNVERIFIABLE
        record["reason"] = ("the CNAME chain did not end within %d hops, so there is no target to ask "
                            "about" % len(hops))
        return record

    provider = match_provider(chain, fpdb)
    if provider is None and assume_target:
        # `dangle probe`: the host is the provider name itself, so there is no CNAME to
        # follow. This answers "if a record pointed here, would the name be claimable?"
        provider = _match_host_as_target(host, fpdb)
        if provider is not None and provider.get("matched_the_zone_itself"):
            # The provider's own zone root: Heroku answers "No such app" for it because it is not
            # an app, and reading that as a finding made `dangle probe herokuapp.com` report the
            # provider's own apex as claimable. Measured 2026-12-28.
            record["provider"] = {k: provider.get(k) for k in
                                  ("id", "service", "class", "claimable", "claim_note", "reference",
                                   "matched_target", "matched_on")}
            record["verdict"] = NOT_A_CANDIDATE
            record["reason"] = ("the name is the provider's own zone root, so a record pointing here "
                                "points at the provider itself and there is nothing at the apex to claim")
            # The measured channel cannot help here: the apex gets the provider's unregistered-name
            # page because that is what it is, so the differential matches by construction and
            # turned this answer back into a finding.
            record["evidence"]["zone_root"] = True
            return record
    if provider is None:
        root = _zone_root_of(chain.get("target"), fpdb)
        if root:
            record["verdict"] = NOT_A_CANDIDATE
            record["reason"] = ("the CNAME target is %s, the provider's own zone root, so there is no "
                                "name inside the zone to claim" % chain.get("target"))
            record["evidence"]["zone_root"] = True
            return record
        # A name that is not there has no CNAME, so the old sentence was true and useless: a
        # reader cannot tell "checked, and not a takeover risk" from "there is nothing here".
        # Measured 2026-12-29 with a stranger's console: not-a-real-host.invalid answered
        # NXDOMAIN at its own name and still read as a check that had been made.
        first = hops[0] if hops else {}
        if (first.get("status") == "NXDOMAIN"
                and _norm_name(first.get("name")) == _norm_name(record["host"])):
            second = _second_attempt(record["host"], "NXDOMAIN", timeout)
            record["evidence"]["second_attempt"] = second
            if not second["stands"]:
                record["verdict"] = UNVERIFIABLE
                record["reason"] = ("the resolver answered NXDOMAIN for the host and did not answer the "
                                    "same way on a second attempt (%s), so whether the name exists is "
                                    "unknown" % (second.get("status") or "no answer"))
                return record
            # A name that is itself inside a claimable provider zone has no CNAME to follow: the
            # host IS the provider's own name for a resource, so the CNAME path cannot see it at
            # all. Measured 2027-01-02: 19 of the 29 positives dangle missed were this shape, and
            # 16 of them are absent in a live zone whose random labels are absent too. The evidence
            # is DNS-level and the page has to say so - it is not the provider's own page telling
            # us the resource is unclaimed.
            in_zone = _match_host_as_target(record["host"], fpdb)
            if (in_zone is not None and in_zone.get("claimable")
                    and not in_zone.get("matched_the_zone_itself")):
                zone = (in_zone.get("matched_on") or "").split(":", 1)[-1]
                control = _absent_name_control(record["host"], zone, timeout)
                control["zone_apex"] = dns.query(zone, 1, timeout=min(timeout, 8.0), fresh=True).get(
                    "status")
                record["evidence"]["direct_name_control"] = control
                if not control["answered"]:
                    record["verdict"] = UNVERIFIABLE
                    record["reason"] = ("%s is absent in the %s zone, but the control label in that "
                                        "zone did not answer, so whether the zone answers absent "
                                        "names normally is unknown"
                                        % (record["host"], in_zone.get("id")))
                    return record
                if control["absent_too"] and control["zone_apex"] == "NOERROR":
                    record["provider"] = {k: in_zone.get(k) for k in
                                          ("id", "service", "class", "claimable", "claim_note",
                                           "reference", "matched_target", "matched_on")}
                    record["verdict"] = CANDIDATE
                    record["reason"] = ("the name is absent in a live provider zone, and a random "
                                        "label in the same zone is absent too, so the zone answers "
                                        "absent names normally")
                    record["evidence"]["dns_note"] = (
                        "DNS-level evidence only: the name does not resolve in %s's zone while the "
                        "zone itself answers and its absent names are absent. This is not the "
                        "provider's own page saying the resource is unclaimed."
                        % in_zone.get("id"))
                    return record
                record["evidence"]["dns_note"] = (
                    "the name is absent but the zone did not answer the way this rule needs: control "
                    "%r, apex %r" % (control.get("status"), control.get("zone_apex")))
            record["verdict"] = NOT_A_CANDIDATE
            record["reason"] = "host_does_not_exist"
            record["evidence"]["dns_note"] = ("the resolver answered NXDOMAIN for %s itself, so there "
                                              "is no record to follow" % record["host"])
            return record
        record["verdict"] = NOT_A_CANDIDATE
        record["reason"] = "no_cname_into_a_takeover_prone_provider"
        return record
    record["provider"] = {k: provider.get(k) for k in
                          ("id", "service", "class", "claimable", "claim_note", "reference",
                           "matched_target", "matched_on")}

    target_status = chain.get("target_status") if chain.get("hops") else None
    target_addresses = chain.get("addresses") or []
    # Case 1a: the target answers, and answers with no address. CloudFront does this for a
    # distribution that has been deleted - NOERROR, empty answer - and the old code fell
    # through to an HTTP fetch that failed with a DNS error, so five real company hosts read
    # "unverifiable, check by hand" when the useful answer is "the record points at nothing".
    # Treated exactly like NXDOMAIN, because that is what it is.
    # Two states that look alike and are not. An EMPTY ANSWER - NoError with no address
    # - is a state this project measured at the providers it probed: their zone answers a
    # name nobody registered with nothing at all. That measurement is what lets an empty
    # answer be a finding. A name that answers NXDOMAIN is a different claim: it says the
    # name does not exist, and nobody has measured that a resource which was deleted
    # returns its name to that state at that provider, which is the step a finding needs.
    # The two are separated here and the verdicts differ because of it (D-12). A future
    # reader who merges them turns one of them back into a false positive.
    empty_answer = target_status == "NOERROR" and not target_addresses
    if empty_answer:
        target_status = "NXDOMAIN"
    # Both shapes of "nothing there" decide a verdict, so both get a second attempt before they do.
    expected_negative = "NOERROR" if empty_answer else ("NXDOMAIN" if target_status == "NXDOMAIN" else None)
    if expected_negative:
        second = _second_attempt(chain.get("target") or "", expected_negative, timeout)
        record["evidence"]["second_attempt"] = second
        if not second["stands"]:
            record["verdict"] = UNVERIFIABLE
            record["reason"] = ("the CNAME target %s answered with nothing and did not answer the same "
                                "way on a second attempt (%s), so whether it exists is unknown"
                                % (chain.get("target"), second.get("status") or "no answer"))
            return record
    # Case 1: the CNAME target itself does not exist.
    if target_status == "NXDOMAIN":
        record["evidence"]["dns"] = ("CNAME target %s does not resolve (%s)"
                                     % (chain.get("target"),
                                        "no address" if not target_addresses else "NXDOMAIN"))
        if not provider.get("claimable"):
            record["verdict"] = DEAD
            record["reason"] = "cname_target_missing_but_a_stranger_cannot_claim_that_name"
        elif provider["class"] in ("nxdomain", "confirming") and empty_answer:
            # A finding is what the verification step would confirm (D-12). One
            # resolver's answer is one observation; the finding stands only when a
            # second resolver agrees the target answers with nothing and the zone is
            # otherwise answering. Where a second resolver cannot be asked - a browser
            # can reach one - the verdict is unconfirmed, not a finding.
            from . import verify as verify_mod
            second = (confirm or verify_mod.confirm_missing_target)(
                record["host"], chain.get("target"), timeout=timeout)
            record["evidence"]["second_opinion"] = second
            if second.get("verdict") == "confirmed":
                record["verdict"] = FINDING
                record["reason"] = "cname_target_missing_and_name_is_claimable"
            else:
                record["verdict"] = UNVERIFIABLE
                record["reason"] = ("the CNAME target answers with nothing, but %s, so this is one "
                                    "observation and not a finding" % second.get("why"))
        elif provider["class"] in ("nxdomain", "confirming"):
            # Not a finding. What is measured here is that this name does not exist and
            # that names nobody registered in the same zone do not exist either. What is
            # NOT measured is the step a finding needs: that a resource which was deleted
            # returns its name to that state, at this provider, so somebody else can take
            # it. Calling that a finding asserts an answer nobody took, on a live company
            # host - measured on 2026-12-28, when `dangle check` called a Booking.com
            # subdomain claimable while the project's own two-resolver verification
            # refused to confirm it. The honest sentence is the one below, and the
            # decision to keep the NXDOMAIN question open is D-12.
            record["verdict"] = UNVERIFIABLE
            record["reason"] = ("the CNAME target does not exist, but nobody has measured whether a deleted "
                                "resource's name goes back to that state at this provider, so this is one "
                                "observation and not a finding")
        else:
            record["verdict"] = CANDIDATE
            record["reason"] = "cname_target_missing_at_a_provider_whose_names_are_not_plainly_claimable"
        return record

    if not do_http:
        record["verdict"] = CANDIDATE
        record["reason"] = "dns_only_run"
        return record

    site = http.fetch_site(host, timeout)
    chosen = site["chosen"]
    record["http"] = {
        "attempts": [{k: v for k, v in a.items() if k != "body"} for a in site["attempts"]],
        "status": chosen["status"],
        "final_url": chosen["final_url"],
        "body_sha256": chosen["body_sha256"],
        "body_bytes": chosen["body_bytes"],
        "tls_error": site["tls_error"],
    }
    if chosen["status"] is None:
        record["verdict"] = UNVERIFIABLE
        error = chosen.get("error") or "unknown"
        # The HTTP layer resolves through the machine's own resolver, which is not the resolver the
        # verdicts rest on. Measured 2026-12-29 (D-30): 2 of the 84 undecidable rows have addresses
        # over DoH and none from the machine, so the page was never fetched and the row would have
        # been reported as a host that did not answer. Say which of the two failed.
        if "Name or service not known" in error or "No address associated" in error or "gaierror" in error:
            doh_addresses = chain.get("addresses") or []
            record["evidence"]["local_resolution_failed"] = error
            if doh_addresses:
                record["reason"] = ("the name resolves over DoH (%d address(es)) and the machine's own "
                                    "resolver could not answer for it, so the page was never fetched: %s"
                                    % (len(doh_addresses), error))
                return record
            record["reason"] = ("the machine's own resolver could not answer for the host, so the page "
                                "was never fetched: %s" % error)
            return record
        record["reason"] = "no_http_answer: %s" % error
        return record

    hit, missing = _body_markers(provider, chosen["body"])
    status_ok = chosen["status"] in (provider.get("match", {}).get("status") or [])
    record["evidence"]["markers_matched"] = hit
    record["evidence"]["markers_missing"] = missing
    record["evidence"]["status_expected"] = provider.get("match", {}).get("status")
    record["evidence"]["body_snippet"] = " ".join(chosen["body"].split())[:280]

    klass = provider["class"]
    if klass == "blocked":
        record["verdict"] = UNVERIFIABLE
        record["reason"] = "provider answered with a bot challenge; nothing can be concluded"
        return record
    if klass == "confirming":
        if status_ok and hit and not missing:
            record["verdict"] = FINDING
            record["reason"] = "provider says the resource does not exist: %s" % ", ".join(hit)
            record["evidence"]["matched_fingerprint"] = provider["id"]
            return record
        if status_ok and missing:
            record["verdict"] = CANDIDATE
            record["reason"] = ("status %s matched but the provider's body changed; "
                                "fingerprint may be stale" % chosen["status"])
            return record
        record["verdict"] = CLAIMED
        record["reason"] = "provider answered with something other than its unclaimed page"
        return record
    if klass == "ambiguous":
        if status_ok and not (provider.get("match", {}).get("body_all") or []):
            record["verdict"] = CANDIDATE
            record["reason"] = "generic not-found status; a live site with a missing page looks the same"
            return record
        if status_ok and hit and not missing:
            record["verdict"] = CANDIDATE
            record["reason"] = ("only a generic not-found page matched; a live site with a "
                                "missing page looks the same")
            return record
        record["verdict"] = CLAIMED
        record["reason"] = "no unclaimed marker on a generic provider page"
        return record
    if klass == "wildcard":
        record["verdict"] = UNVERIFIABLE
        record["reason"] = "provider answers every name with a wildcard; the resource state cannot be read"
        return record
    if klass == "nxdomain":
        record["verdict"] = CLAIMED
        record["reason"] = "the provider resolved the name, so the resource exists"
        return record
    record["verdict"] = CANDIDATE
    record["reason"] = "unclassified_provider"
    return record


def check_host(host: str, fpdb: dict, do_http: bool = True, timeout: float = 10.0,
               assume_target: bool = False, discover: bool = False, discover_fetch=None,
               confirm=None) -> dict:
    """The table's answer, then - when asked - the measured one.

    The table is a set of claims somebody measured once, so it is silent about a
    provider nobody has written an entry for. With `discover` on, a host the
    table did not confirm is measured against the provider's own
    unregistered-name page instead: two random names in the provider's zone, a
    certificate-transparency name as the allocated control, then the host. That
    is a second, independent channel to the same conclusion, and it needs no
    entry. The table's answer is kept in the evidence either way, so a reader can
    see when the two disagree.
    """
    record = _fingerprint_check(host, fpdb, do_http=do_http, timeout=timeout,
                                assume_target=assume_target, confirm=confirm)
    record.setdefault("decided_by", "fingerprint")
    if (record.get("evidence") or {}).get("zone_root"):
        return record
    if not discover or not do_http or record["verdict"] == FINDING:
        return record
    chain = record.get("dns") or {}
    target = chain.get("target")
    if not chain.get("answered") or not target:
        return record
    from . import discover as discover_mod
    measured = discover_mod.measure(record["host"], target, timeout=timeout, fetch=discover_fetch)
    record["evidence"]["discovery"] = measured
    record["evidence"]["table_answer"] = {"verdict": record["verdict"], "reason": record["reason"]}
    if (measured["decision"] == discover_mod.MATCH
            and (record.get("provider") or {}).get("class") == "ambiguous"):
        # The table itself says that at this provider a live site with a missing page looks the same
        # as an unclaimed one. A differential that cannot tell those two apart must not turn one of
        # them into a finding. Measured 2026-12-29 at unbounce: the host, its CNAME target and a
        # random unregistered label in the same zone all return the same 404, byte for byte, from
        # Cloudflare, so the match carries no information about this name.
        record["reason"] = ("the measured channel matched, but this provider's page is ambiguous - a "
                            "live site with a missing page looks the same - so the match cannot tell "
                            "an unclaimed page from a missing one")
        record["verdict"] = CANDIDATE
        return record
    if measured["decision"] == discover_mod.MATCH and _marker_missing(record.get("provider"), measured, fpdb):
        # The provider's own fingerprint says what its unclaimed page contains. If the
        # page this zone serves an unregistered name does not contain that string, the
        # zone is not serving the page the table describes, so a match here is a page
        # two names happen to share - a server default - and not a missing resource.
        # Measured on 2026-12-28: the case that prompted this is
        # connect.docs.salesforce.com, whose zone serves "404 page not found" while the
        # heroku entry requires "No such app".
        record["reason"] = ("the provider's unregistered-name page does not contain %r, the string "
                            "its fingerprint requires, so this is a shared default page rather "
                            "than a missing resource" % _marker_missing(record.get("provider"), measured, fpdb))
        record["verdict"] = NOT_A_CANDIDATE
        return record
    if (record["verdict"] == UNVERIFIABLE
            and measured["decision"] in (discover_mod.WILDCARD, discover_mod.NO_PAGE)):
        # The page cannot decide this provider, but for some providers DNS can. A provider
        # declares `address_decides` only after the property has been measured for it: a
        # distribution name resolves while the distribution exists and answers with no
        # address once it is deleted (bench/data/empty-answer-signal.json). Where that holds,
        # an address on the target is the resource existing, which is not a candidate. The
        # empty case is already a dead record, decided earlier in this function.
        entry = _entry_for(record.get("provider"), fpdb) or {}
        addresses = [a for a in (chain.get("addresses") or []) if a]
        if entry.get("address_decides") and addresses:
            record["verdict"] = NOT_A_CANDIDATE
            record["decided_by"] = "address_on_the_target"
            record["reason"] = ("the provider's name resolves with %d address(es), and this provider's "
                                "names resolve only while the resource exists, so the record points at "
                                "something that is there" % len(addresses))
            return record
    if measured["decision"] == discover_mod.MATCH:
        record["verdict"] = FINDING
        record["decided_by"] = "differential"
        record["reason"] = measured["reason"]
        if not record.get("provider"):
            record["provider"] = {
                "id": "not_in_the_table", "service": measured["zone"], "class": "measured",
                "claimable": True,
                "claim_note": "no fingerprint entry for this provider; the page it serves an "
                              "unregistered name was measured at scan time",
                "matched_target": measured["target"], "matched_on": "zone:%s" % measured["zone"],
            }
    return record


def scan(hosts: list, fpdb: dict, concurrency: int = 8, timeout: float = 10.0,
         do_http: bool = True, progress=None, discover: bool = False) -> list:
    """Check many hosts. Order of results follows the input order."""
    from concurrent.futures import ThreadPoolExecutor
    results = [None] * len(hosts)

    def work(index_host):
        index, host = index_host
        try:
            res = check_host(host, fpdb, do_http=do_http, timeout=timeout, discover=discover)
        except Exception as exc:  # a single host must never abort a scan
            res = {"host": host, "verdict": UNRESOLVED, "reason": "check_failed: %s: %s" % (type(exc).__name__, exc),
                   "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "dns": None,
                   "provider": None, "http": None, "evidence": {}}
        results[index] = res
        if progress:
            progress(res)
        return res

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        list(pool.map(work, list(enumerate(hosts))))
    return results


def summarise(results: list) -> dict:
    counts = {}
    for res in results:
        counts[res["verdict"]] = counts.get(res["verdict"], 0) + 1
    return {
        "hosts_checked": len(results),
        "findings": counts.get(FINDING, 0),
        "candidates": counts.get(CANDIDATE, 0),
        "unverifiable": counts.get(UNVERIFIABLE, 0),
        "dead_cnames": counts.get(DEAD, 0),
        "claimed": counts.get(CLAIMED, 0),
        "not_a_candidate": counts.get(NOT_A_CANDIDATE, 0),
        "unresolved": counts.get(UNRESOLVED, 0),
    }
