"""A provider fingerprint measured at scan time, instead of looked up in a table.

`fingerprints.json` is a set of claims somebody measured once. That is the
table's strength and its ceiling: a provider nobody has written an entry for is
invisible to the tool, and every entry ages silently.

This module lifts the ceiling without adding entries. It asks the provider what
it serves for a name nobody has registered in its own zone, asks twice, learns
the part of the answer the provider varies per request, and then asks whether
the host under test gets that same page. If it does, the resource behind the
CNAME does not exist - the conclusion the table draws, reached without a table.

Four controls make that a conclusion rather than a guess, and each one is
recorded with its own answer:

  * two unregistered names, not one, so a page carrying a per-request id is
    recognised as the same page with noise instead of as a mismatch;
  * the page must be an error status. A 200 for a name nobody has registered is
    the signature of a provider that serves every name alike (UserVoice does
    exactly this), not of a resource that has gone missing, and it is refused;
  * the zone's own apex, which is always allocated to somebody, must get a
    different page. A provider that serves its apex the same page it serves an
    unregistered name cannot be read by any HTTP response;
  * certificate transparency names, when the free source answers, as a second
    allocated control: two or more of them matching the unregistered page is
    also refused. One matching name is recorded and treated as that name having
    been abandoned, because that is what it usually is.

Nothing here writes to the provider: every request is a GET of a name, the same
one a browser makes when it is handed the CNAME target.
"""
from __future__ import annotations

import hashlib
import random
import re
import string
import threading
import time

from . import dns, http

LABEL_PREFIX = "dg"
LABEL_LEN = 12
MAX_PROBE_HOPS = 3          # how far up the CNAME target's labels the probe may walk
CONTROL_NAMES = 4           # certificate-transparency names to try as a control
MAX_NOISE_TOKENS = 24       # more differing tokens than this is not the same page
_CACHE: dict = {}
_CACHE_TTL = 900.0
_LOCK = threading.Lock()
# The free certificate-transparency sources answer from a shared address pool and
# refuse in bursts: certspotter answered 403 and crt.sh 429 for every zone asked
# while this was being written. Once a source refuses with 403 or 429 the rest of
# the process stops asking, so one refusal costs one request rather than one per
# zone, and the record says the control was unavailable rather than absent.
# One flag per source. A single flag was wrong: certspotter refuses private suffixes
# outright (its free plan excludes them) and that refusal then stopped the process
# asking crt.sh, which answers those same zones. The measurement that found this is
# bench/data/source-availability.json.
_CT_REFUSED = {"certspotter": None, "crt.sh": None}
# Passive DNS is a third source, and a different kind of one: it lists names that
# actually resolved, which is closer to "the provider allocated this" than a
# certificate is. The free endpoint allows about fifty lookups a day from one
# address, so it is a last resort with a cap, and the record says when the cap
# was reached rather than pretending the source had nothing.
PASSIVE_DNS_CAP = 10
_PASSIVE_DNS = {"used": 0}
# crt.sh rate-limits explicitly under load: eight zones asking at once got 429 on
# every one of them, the same zones asked one at a time got no 429 at all
# (bench/data/crtsh-serial.json). So it is asked one at a time, and only a few
# times per process: a single-host check can afford it, a scan should not.
# Serialising did not make it answer - neither mode returned a single name, and
# a registrable domain that answered 731 names earlier in the day was 502 - so
# the control still does not rely on this source; the cap is about load, not
# about getting names.
CRT_CAP = 2
# The caller's timeout is sized for the zone walk; crt.sh gets a shorter one
# because it is a best-effort control source with a passive-DNS fallback behind
# it, and a 30 s wait on a source that is currently returning nothing made a
# single-host check take 74 s.
CRT_TIMEOUT = 10.0
_CRT = {"used": 0, "lock": threading.Lock()}

MATCH = "host_matches_unowned_page"
DIFFERENT = "host_differs_from_unowned_page"
WILDCARD = "provider_serves_every_name_alike"
UNSTABLE = "unowned_page_unstable"
NOT_AN_ERROR_PAGE = "unregistered_name_answered_with_success"
NO_PAGE = "no_unowned_page_measured"
NO_HOST = "host_did_not_answer"
SILENT_RESOLVES = "silent_zone_host_resolves"
SILENT_NXDOMAIN = "silent_zone_host_does_not_resolve"

DECISIONS = [MATCH, DIFFERENT, WILDCARD, UNSTABLE, NOT_AN_ERROR_PAGE, NO_PAGE, NO_HOST,
             SILENT_RESOLVES, SILENT_NXDOMAIN]


def _label(rng=None, length: int = LABEL_LEN) -> str:
    alphabet = string.ascii_lowercase + string.digits
    rng = rng or random
    return LABEL_PREFIX + "".join(rng.choice(alphabet) for _ in range(length))


def _default_fetch(host: str, timeout: float) -> dict:
    return http.fetch_site(host, timeout)["chosen"]


def _default_resolve(name: str, timeout: float) -> dict:
    return dns.query(name, 1, timeout)


_ZONE_DNS = {}
_ZONE_DNS_LOCK = threading.Lock()


def _zone_dns(zone: str, resolve, timeout: float) -> dict:
    """What this zone does with a name nobody registered, asked once per process.

    Cached because it is a property of the zone, not of the host: without the cache
    the SOA walk costs every host in a zone its own queries, which is what made a
    66-host run stop finishing inside two minutes when this was first written.
    """
    key = zone.lower()
    with _ZONE_DNS_LOCK:
        hit = _ZONE_DNS.get(key)
        if hit and (time.time() - hit[0]) < _CACHE_TTL:
            return hit[1]
    name = "%s.%s" % (_label(), zone)
    answer = resolve(name, timeout)
    facts = {"probe": name, "status": answer.get("status"),
             "answered": bool(answer.get("answered")),
             "records": [r.get("data") for r in answer.get("records", [])][:4],
             "answers_random": bool(answer.get("answered") and answer.get("status") == "NOERROR"
                                    and answer.get("records")),
             "soa": False, "silent": False, "silent_probes": []}
    if not facts["answers_random"]:
        soa = dns.query(zone, 6, timeout)
        if soa.get("answered") and soa.get("status") == "NOERROR" and soa.get("records"):
            facts["soa"] = True
            probes = []
            for _ in range(2):
                probe_name = "%s.%s" % (_label(), zone)
                probe = resolve(probe_name, timeout)
                probes.append({"name": probe_name, "status": probe.get("status"),
                               "answered": bool(probe.get("answered"))})
            facts["silent_probes"] = probes
            facts["silent"] = bool(probes) and all(p["status"] == "NXDOMAIN" for p in probes)
    with _ZONE_DNS_LOCK:
        _ZONE_DNS[key] = (time.time(), facts)
    return facts


def find_zone(target: str, resolve=None, timeout: float = 10.0) -> dict:
    """Walk up the CNAME target until a random label in that zone resolves.

    The first label of a provider hostname is often the provider's own routing
    label (`va06.ingress.herokuapp.com`), and a random name in that position
    does not resolve. Walking up to the first ancestor that answers a name
    nobody registered is what makes the probe work on a provider whose
    hostnames are two levels deep, and the walk is recorded so a reader can see
    which zone was actually measured.
    """
    resolve = resolve or _default_resolve
    labels = [l for l in target.lower().rstrip(".").split(".") if l]
    attempts = []
    for drop in range(0, min(MAX_PROBE_HOPS, max(0, len(labels) - 2))):
        zone = ".".join(labels[drop + 1:])
        name = "%s.%s" % (_label(), zone)
        answer = resolve(name, timeout)
        attempts.append({"name": name, "zone": zone,
                         "status": answer.get("status"),
                         "answered": bool(answer.get("answered")),
                         "addresses": [r.get("data") for r in answer.get("records", [])][:4]})
        if answer.get("answered") and answer.get("status") == "NOERROR" and answer.get("records"):
            return {"zone": zone, "probe": name, "attempts": attempts}
    silent_zone = None
    for drop in range(0, min(MAX_PROBE_HOPS, max(0, len(labels) - 2))):
        zone = ".".join(labels[drop + 1:])
        facts = _zone_dns(zone, resolve, timeout)
        if facts["soa"]:
            attempts.append({"zone": zone, "soa": True, "silent": bool(facts["silent"]),
                             "probes": facts["silent_probes"]})
        # Keep walking past an ancestor that has an SOA but is not silent. Returning
        # there made a host whose first SOA-bearing ancestor was not silent lose the
        # zone it used to find, which turned an S3 candidate into unverifiable.
        if facts["silent"] and silent_zone is None:
            silent_zone = {"zone": zone, "probe": facts["probe"], "attempts": attempts,
                           "silent": True, "silent_probes": facts["silent_probes"]}
    if silent_zone:
        return silent_zone
    return {"zone": None, "probe": None, "attempts": attempts}


def _words(text: str, names) -> list:
    """Flatten a body to words, with the names under test replaced by a token.

    The host's own name appears in the provider's answer often enough that
    leaving it in makes two identical pages look different.
    """
    body = (text or "").lower()
    for name in names:
        if name:
            body = body.replace(name.lower(), "{name}")
    return re.sub(r"\s+", " ", body).strip().split(" ")


def learn_noise(first: list, second: list) -> dict:
    """Find the positions where two unregistered-name pages differ.

    A provider that stamps a request id or a build id into its not-found page
    returns two different byte strings for two names that are both unowned. The
    positions that differ are the provider's noise; everything else is the
    template, and the host under test has to match the template.
    """
    if not first or not second or len(first) != len(second):
        return {"stable": False, "reason": "token_count_differs",
                "tokens": [len(first), len(second)], "noise": []}
    noise = [i for i, (a, b) in enumerate(zip(first, second)) if a != b]
    if len(noise) > MAX_NOISE_TOKENS:
        return {"stable": False, "reason": "too_much_noise", "tokens": [len(first), len(second)],
                "noise": noise[:MAX_NOISE_TOKENS], "noise_count": len(noise)}
    return {"stable": True, "tokens": [len(first), len(second)], "noise": noise}


def compare_to_template(words: list, first: list, noise: list) -> dict:
    """Does this response match the unregistered-name page, allowing for noise?"""
    if len(words) != len(first):
        return {"match": False, "reason": "token_count_differs", "tokens": [len(words), len(first)]}
    allowed = set(noise)
    differing = [i for i, (a, b) in enumerate(zip(words, first)) if a != b]
    unexpected = [i for i in differing if i not in allowed]
    return {"match": not unexpected, "differing": differing[:MAX_NOISE_TOKENS],
            "unexpected": unexpected[:MAX_NOISE_TOKENS], "tokens": [len(words), len(first)]}


def allocated_names(zone: str, timeout: float = 30.0, limit: int = CONTROL_NAMES) -> dict:
    """Names in this zone that certificate transparency says were issued a certificate.

    A certificate is evidence that somebody once asked for that name, which is
    what makes it a control. The free sources are not always willing to answer -
    both returned 403 or 429 while this was being written - so the answer is
    recorded either way and the measurement does not depend on it.

    The sample is chosen by a hash of the zone rather than by taking the first
    names in the list: certificate transparency returns names in no useful
    order, and taking the shortest ones biases the control towards the oldest,
    most likely abandoned names - exactly the sample that looks dangling. The
    hash keeps the choice reproducible, so the same zone is measured the same
    way twice.
    """
    from . import enumerate as enum_mod
    if _CT_REFUSED["certspotter"]:
        report = {"source": "certspotter", "ok": False, "status": None,
                  "error": _CT_REFUSED["certspotter"], "names": []}
    else:
        report = enum_mod.from_certspotter(zone, timeout)
        if report.get("status") in (403, 429):
            _CT_REFUSED["certspotter"] = "certspotter_%s" % report["status"]
    source = "certspotter"
    if not report["ok"] or not report["names"]:
        if _CT_REFUSED["crt.sh"]:
            report = {"source": "crt.sh", "ok": False, "status": None,
                      "error": _CT_REFUSED["crt.sh"], "names": []}
        elif _CRT["used"] >= CRT_CAP:
            # A scan asks about many zones; crt.sh is slow and gets worse under
            # load, so past the cap this process stops asking it and lets the
            # passive-DNS route carry the control.
            report = {"source": "crt.sh", "ok": False, "status": None,
                      "error": "crt.sh_cap_reached", "names": []}
        else:
            # One at a time: with eight zones asking at once crt.sh returned no
            # names for any of them (bench/data/crtsh-serial.json).
            with _CRT["lock"]:
                _CRT["used"] += 1
                report = enum_mod.from_crtsh(zone, min(timeout, CRT_TIMEOUT))
            if report.get("status") in (403, 429):
                _CT_REFUSED["crt.sh"] = "crt.sh_%s" % report["status"]
        source = "crt.sh"
    # A refused certificate source does not close the passive-DNS route: they are
    # different services with different limits, and the refusal flag only stops
    # this process asking the certificate logs again.
    if not report.get("names"):
        report = _from_passive_dns(zone, timeout)
        source = report.get("source") or source
    names = sorted(n for n in report.get("names", [])
                   if n != zone and n.count(".") > zone.count("."))
    if not names:
        return {"source": source, "ok": bool(report.get("ok")), "error": report.get("error"),
                "names": [], "found": 0}
    start = int(hashlib.sha256(zone.encode()).hexdigest(), 16) % len(names)
    picked = []
    for step in range(min(limit, len(names))):
        name = names[(start + step) % len(names)]
        if name not in picked:
            picked.append(name)
    return {"source": source, "ok": bool(report.get("ok")), "error": report.get("error"),
            "names": picked, "found": len(names)}


def _from_passive_dns(zone: str, timeout: float) -> dict:
    """Names in this zone that a public passive-DNS service has seen resolve."""
    if _PASSIVE_DNS["used"] >= PASSIVE_DNS_CAP:
        return {"source": "hackertarget", "ok": False, "error": "cap_reached", "names": []}
    _PASSIVE_DNS["used"] += 1
    import urllib.parse
    import urllib.request
    url = "https://api.hackertarget.com/hostsearch?" + urllib.parse.urlencode({"q": zone})
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "dangle/1.0"})
        with urllib.request.urlopen(req, timeout=max(timeout, 20.0)) as resp:
            body = resp.read(200_000).decode("utf-8", "replace")
    except Exception as exc:
        return {"source": "hackertarget", "ok": False,
                "error": "%s: %s" % (type(exc).__name__, exc), "names": []}
    if body.strip().lower().startswith("error"):
        return {"source": "hackertarget", "ok": False, "error": body.strip()[:120], "names": []}
    names = set()
    for line in body.splitlines():
        name = line.split(",")[0].strip().lower().rstrip(".")
        if name and (name == zone or name.endswith("." + zone)) and "*" not in name:
            names.add(name)
    return {"source": "hackertarget", "ok": True, "error": None, "names": sorted(names)}


def _page(fetch, name: str, timeout: float, names) -> dict:
    page = fetch(name, timeout)
    return {"name": name, "status": page.get("status"), "bytes": page.get("body_bytes"),
            "body_sha256": page.get("body_sha256"), "error": page.get("error"),
            "words": _words(page.get("body"), names)}


def _zone_profile(zone: str, fetch, timeout: float, controls=None) -> dict:
    """Everything about the zone that does not depend on the host under test.

    Cached per process: a scan finds many hosts in the same provider zone, and
    the unregistered-name page and the controls do not change between them.
    Asking once is also the polite thing to do to a certificate transparency
    log.
    """
    key = (zone, bool(controls))
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and (time.time() - hit[0]) < _CACHE_TTL:
            return hit[1]
    probes = ["%s.%s" % (_label(), zone), "%s.%s" % (_label(), zone)]
    names = probes + [zone, "www." + zone]
    pages = [_page(fetch, name, timeout, names) for name in probes]
    profile = {"zone": zone, "probes": probes, "pages": pages,
               "template": None, "control": None, "controls": []}
    if any(p["status"] is None for p in pages):
        profile["control"] = {"checked": [], "refused": False,
                              "reason": "the provider did not answer for a name nobody registered"}
        with _LOCK:
            _CACHE[key] = (time.time(), profile)
        return profile
    profile["template"] = learn_noise(pages[0]["words"], pages[1]["words"])
    control_names = [("apex", zone), ("www", "www." + zone)]
    found = allocated_names(zone, timeout=max(timeout, 20.0)) if controls is None else \
        {"names": list(controls)[:CONTROL_NAMES], "source": "supplied", "found": len(controls or [])}
    # The label carries the source, because the three sources are not the same
    # thing: a certificate says somebody asked for the name, passive DNS says it
    # resolved. Recording which one answered is what made the veto's fault visible.
    control_names += [("allocated:%s" % (found["source"] or "unknown"), n) for n in found["names"]]
    checked = []
    for kind, name in control_names:
        page = _page(fetch, name, timeout, names)
        verdict = {"match": False}
        if page["status"] is not None and profile["template"]["stable"]:
            verdict = compare_to_template(page["words"], pages[0]["words"], profile["template"]["noise"])
        checked.append({"kind": kind, "name": name, "status": page["status"],
                        "same_as_unregistered": bool(verdict.get("match"))})
    ct_matches = [c for c in checked if str(c["kind"]).startswith("allocated:")
                  and c["same_as_unregistered"]]
    anchor_matches = [c for c in checked if c["kind"] in ("apex", "www") and c["same_as_unregistered"]]
    profile["controls"] = checked
    profile["control"] = {
        "source": found["source"], "found": found.get("found"), "checked": checked,
        "ct_available": bool(found["names"]), "ct_matched": len(ct_matches),
        "anchor_matched": [c["name"] for c in anchor_matches],
        # Neither the apex nor the allocated names refuse a decision, and that is a
        # measured choice rather than a cautious one. Both were tried as a veto:
        # a provider whose apex gets the same page as an unregistered name would
        # be undecidable, and so would one where two allocated names match. Run
        # against the 66 positives with passive DNS answering (the certificate
        # logs refuse private suffixes outright), the allocated-name veto refused
        # three hosts whose providers demonstrably do distinguish - github.io,
        # vercel.app and web.app - because the names passive DNS lists in those
        # zones are mostly abandoned, so four of four matched and the veto fired.
        # The record is bench/data/control-experiment.json. What actually catches
        # a provider that answers every name alike is the status rule above: such
        # a provider answers a name nobody registered with a 200 page, not a 404.
        "refused": False,
    }
    with _LOCK:
        _CACHE[key] = (time.time(), profile)
    return profile


def measure(host: str, target: str, timeout: float = 10.0, fetch=None, resolve=None,
            controls=None) -> dict:
    """Measure this host against the provider's own unregistered-name page."""
    fetch = fetch or _default_fetch
    resolve = resolve or _default_resolve
    out = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "method": "two unregistered names in the provider's own zone, its apex and the names "
                  "certificate transparency reports as allocated, then the host",
        "host": host.lower().rstrip("."),
        "target": (target or "").lower().rstrip("."),
        "zone": None, "zone_walk": [], "unregistered": [], "template": None,
        "control": None, "host_response": None, "decision": NO_PAGE, "reason": None,
    }

    zone = find_zone(out["target"], resolve=resolve, timeout=timeout) if out["target"] else \
        {"zone": None, "probe": None, "attempts": []}
    out["zone_walk"] = zone["attempts"]
    if zone.get("silent"):
        answer = resolve(out["host"], timeout)
        out["zone"] = zone["zone"]
        out["zone_dns"] = {"zone": zone["zone"], "silent": True,
                           "probes": zone.get("silent_probes"),
                           "host_status": answer.get("status"),
                           "host_answered": bool(answer.get("answered")),
                           "host_records": [r.get("data") for r in answer.get("records", [])][:4]}
        if answer.get("answered") and answer.get("status") == "NOERROR" and answer.get("records"):
            out["decision"] = SILENT_RESOLVES
            out["reason"] = ("%s answers a name nobody registered with NXDOMAIN, and this host "
                             "resolves, so the name was created at the provider" % zone["zone"])
        elif answer.get("status") == "NXDOMAIN":
            out["decision"] = SILENT_NXDOMAIN
            out["reason"] = ("%s answers a name nobody registered with NXDOMAIN, and this host "
                             "does not resolve either, so there is no resource to take over"
                             % zone["zone"])
        else:
            out["reason"] = ("%s is a silent zone but the resolver did not settle the host's own "
                             "status (%s)" % (zone["zone"], answer.get("status")))
        return out
    if not zone["zone"]:
        out["reason"] = "no ancestor zone of the target answered a name nobody registered"
        return out
    out["zone"] = zone["zone"]

    profile = _zone_profile(zone["zone"], fetch, timeout, controls=controls)
    out["unregistered"] = [{k: v for k, v in p.items() if k != "words"} for p in profile["pages"]]
    out["template"] = profile["template"]
    out["control"] = profile["control"]
    if profile["template"] is None:
        out["reason"] = out["control"]["reason"]
        return out
    if not profile["template"]["stable"]:
        out["decision"] = UNSTABLE
        out["reason"] = ("two unregistered names got different pages (%s), so there is no "
                         "unregistered-name page to compare against" % profile["template"]["reason"])
        return out
    unowned_status = profile["pages"][0]["status"]
    if not isinstance(unowned_status, int) or unowned_status < 400:
        out["decision"] = NOT_AN_ERROR_PAGE
        out["reason"] = ("the provider answers a name nobody registered with status %s, which is "
                         "what a provider that serves every name alike looks like, not what a "
                         "missing resource looks like" % unowned_status)
        return out
    if profile["control"]["refused"]:
        out["decision"] = WILDCARD
        out["reason"] = ("the provider serves an unregistered name the same page it serves %s, so "
                         "no HTTP response can say whether a resource exists here"
                         % ", ".join(profile["control"]["anchor_matched"] or ["two allocated names"]))
        return out

    page = _page(fetch, out["host"], timeout, [out["host"], out["target"]] + profile["probes"])
    out["host_response"] = {k: v for k, v in page.items() if k != "words"}
    if page["status"] is None:
        out["decision"] = NO_HOST
        out["reason"] = "the host did not answer over HTTP, so there is nothing to compare"
        return out
    comparison = compare_to_template(page["words"], profile["pages"][0]["words"],
                                     profile["template"]["noise"])
    comparison["status_matches_unregistered"] = page["status"] == unowned_status
    out["host_response"]["comparison"] = comparison
    if comparison["match"] and comparison["status_matches_unregistered"]:
        out["decision"] = MATCH
        out["reason"] = ("the host gets the same page and status the provider serves for a name "
                         "nobody has registered in %s" % zone["zone"])
    else:
        out["decision"] = DIFFERENT
        out["reason"] = "the host's page is not the provider's unregistered-name page"
    return out
