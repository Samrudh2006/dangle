"""DNS over HTTPS, standard library only.

Every verdict in dangle rests on the DNS answer, so the resolver here is
deliberately boring and explicit: it asks two independent DoH resolvers, keeps
which one answered, and never turns "the resolver did not answer" into
"the name does not exist".

No third-party resolver library is used. That is a decision, not an accident:
the tool has to install and run on Windows, on Kali and in Termux with nothing
but a Python interpreter, and a C-extension resolver is the usual reason a
security tool fails to install on one of the three.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# (name, url, works_in_a_browser). Cloudflare's DoH endpoint answers a command-line
# client and sends no Access-Control-Allow-Origin header, so from a page it can only
# produce a CORS failure and a wasted round trip before the next resolver answers.
# The console in docs/ skips it for that reason; the CLI keeps it, because there it
# works. A resolver that cannot answer where it is listed is a claim the page cannot
# keep.
RESOLVERS = [
    ("cloudflare", "https://cloudflare-dns.com/dns-query", True),
    ("google", "https://dns.google/resolve", True),
]

TYPE_NAMES = {1: "A", 2: "NS", 5: "CNAME", 6: "SOA", 15: "MX", 16: "TXT", 28: "AAAA", 257: "CAA"}
STATUS = {0: "NOERROR", 1: "FORMERR", 2: "SERVFAIL", 3: "NXDOMAIN", 4: "NOTIMP", 5: "REFUSED"}

UA = "dangle/1.0 (+https://github.com/Samrudh2006/dangle)"

# Answers are cached for the life of the process. A scan asks about the same
# provider hostnames and resolvers thousands of times; asking the resolver once
# keeps the scan polite and cuts the wall clock by more than half.
_CACHE: dict = {}
_CACHE_TTL = 600.0
_LOCK = threading.Lock()


def _query(name: str, rrtype: int, resolver: str, timeout: float) -> dict:
    url = "%s?%s" % (resolver, urllib.parse.urlencode({"name": name, "type": TYPE_NAMES.get(rrtype, str(rrtype))}))
    req = urllib.request.Request(url, headers={"accept": "application/dns-json", "user-agent": UA})
    started = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8", "replace"))
    payload["_elapsed_ms"] = int((time.time() - started) * 1000)
    return payload


def query(name: str, rrtype: int = 1, timeout: float = 8.0, resolver: str | None = None,
          fresh: bool = False) -> dict:
    """Ask each resolver in turn, or exactly one when `resolver` names it.

    The one-resolver form exists for the second opinion: a finding that rests on a
    resolver's answer has to be put to a second resolver, and asking "whichever
    answers first" twice can be the same resolver twice.

    A transport failure is recorded, not converted into an answer. If every
    resolver fails, the result says `answered=False` and the caller must treat
    the name as unknown rather than as missing.

    An answer with records stands on its own and is returned at once, so a normal
    lookup still costs one request. What does not stand on its own is an answer
    that the name is not there: measured 2026-12-29, one undecidable row answered
    with an address 2 times in 20 and with nothing the other 18, and the run that
    called it undecidable had asked once. So a negative answer is put to the next
    resolver before it is returned, and resolvers that disagree about whether the
    name exists produce no answer at all rather than one of the two.
    """
    key = (name.lower().rstrip("."), rrtype, resolver)
    if not fresh:
        with _LOCK:
            hit = _CACHE.get(key)
        if hit and (time.time() - hit[0]) < _CACHE_TTL:
            return dict(hit[1], cached=True)

    attempts = []
    with_records = None
    negatives = []
    for resolver_name, resolver_url, _browser_ok in RESOLVERS:
        if resolver is not None and resolver_name != resolver:
            continue
        try:
            payload = _query(name, rrtype, resolver_url, timeout)
        except Exception as exc:  # transport, TLS, JSON
            attempts.append({"resolver": resolver_name, "error": "%s: %s" % (type(exc).__name__, exc)})
            continue
        status = payload.get("Status", 0)
        attempts.append({
            "resolver": resolver_name,
            "status": STATUS.get(status, str(status)),
            "elapsed_ms": payload.get("_elapsed_ms"),
        })
        result = {
            "name": name,
            "type": TYPE_NAMES.get(rrtype, str(rrtype)),
            "answered": True,
            "status": STATUS.get(status, str(status)),
            "records": _records(payload, rrtype),
            "resolver": resolver_name,
            "attempts": attempts,
            "raw_answer_count": len(payload.get("Answer", []) or []),
        }
        if result["records"]:
            with_records = result
            break
        negatives.append(result)
        if resolver is not None:
            break

    if with_records is not None:
        if negatives:
            with_records["disagreement"] = [n["status"] for n in negatives]
        answer = with_records
    elif negatives:
        statuses = {n["status"] for n in negatives}
        if len(statuses) > 1:
            # One resolver says the name does not exist and another says it does, with no
            # records either way. That is not an answer, and picking one of the two would be
            # a verdict made by whichever resolver happened to be asked first.
            answer = {"name": name, "type": TYPE_NAMES.get(rrtype, str(rrtype)), "answered": False,
                      "status": "DISAGREEMENT", "records": [], "resolver": None,
                      "attempts": attempts,
                      "reason": "the resolvers disagree (%s), so the name is unknown"
                                % ", ".join(sorted(statuses))}
        else:
            answer = negatives[0]
            answer["resolvers_asked"] = len(negatives)
            if len(negatives) > 1:
                # Only a negative that was actually put to more than one resolver has agreement.
                answer["agreeing_resolvers"] = len(negatives)
    else:
        answer = {"name": name, "type": TYPE_NAMES.get(rrtype, str(rrtype)), "answered": False,
                  "status": "UNANSWERED", "records": [], "resolver": None, "attempts": attempts}

    if not fresh:
        with _LOCK:
            _CACHE[key] = (time.time(), answer)
    return dict(answer)


def _records(payload: dict, rrtype: int) -> list:
    out = []
    for answer in payload.get("Answer", []) or []:
        if answer.get("type") != rrtype:
            continue
        data = answer.get("data", "")
        if rrtype == 16 and data.startswith('"'):
            data = data.strip('"')
        out.append({"name": answer.get("name", "").rstrip(".").lower(), "data": data.rstrip(".").lower()
                    if rrtype != 16 else data, "ttl": answer.get("TTL")})
    return out


def cname_chain(name: str, timeout: float = 8.0, max_hops: int = 10) -> dict:
    """Follow the CNAME chain and record every hop with its own evidence.

    The chain is the first half of a takeover verdict, so each hop keeps the
    resolver that answered and whether it was NOERROR or NXDOMAIN. The final
    target's own existence is recorded separately (`target_status`): a CNAME
    whose target does not exist is a different finding from a CNAME whose target
    exists but points at an unclaimed resource.
    """
    hops = []
    seen = set()
    current = name.lower().rstrip(".")
    addresses = []
    target_status = None
    last = None
    for _ in range(max_hops):
        if current in seen:
            hops.append({"name": current, "note": "loop"})
            break
        seen.add(current)
        res = query(current, 5, timeout)
        last = res
        if not res["answered"]:
            hops.append({"name": current, "status": "UNANSWERED", "attempts": res["attempts"]})
            return {"name": name, "hops": hops, "target": current, "target_status": "UNANSWERED",
                    "addresses": addresses, "resolver": None, "answered": False}
        if res["status"] == "NXDOMAIN":
            hops.append({"name": current, "status": "NXDOMAIN", "resolver": res["resolver"]})
            target_status = "NXDOMAIN"
            break
        if res["records"]:
            nxt = res["records"][0]["data"]
            hops.append({"name": current, "status": "CNAME", "target": nxt, "ttl": res["records"][0].get("ttl"),
                         "resolver": res["resolver"]})
            current = nxt
            continue
        # No CNAME at this hop: it is the end of the chain, so resolve it to addresses.
        # A and AAAA both, because a target that answers only over IPv6 is a live target:
        # asking A alone made it look like a name that answers with nothing, which is the
        # state a finding is built on.
        a = query(current, 1, timeout)
        found = list(a.get("records", []))
        aaaa = query(current, 28, timeout)
        found.extend(aaaa.get("records", []))
        # A resolver may flatten a CNAME: it answers with the final name's addresses and never
        # serves the CNAME record. The addresses then carry an owner name that is not the name that
        # was asked for, and that owner is the target the chain would have shown. Read as
        # "no CNAME here", a flattened chain turns a real dangling record into
        # "no_cname_into_a_takeover_prone_provider" - a decided verdict about a host the run never
        # actually saw the chain for. The hop says so in its status instead.
        owners = sorted({(r.get("name") or "").lower().rstrip(".")
                         for r in found if r.get("name")})
        owners = [o for o in owners if o and o != current]
        if owners:
            observed = owners[0]
            hops.append({"name": current, "status": "CNAME_NOT_SERVED", "target": observed,
                         "addresses": [r["data"] for r in found], "resolver": a["resolver"],
                         "note": "the resolver answered with %s's addresses and served no CNAME record"
                                 % observed})
            current = observed
            target_status = None
            continue
        for rec in found:
            addresses.append(rec["data"])
        target_status = a["status"] if a["answered"] else "UNANSWERED"
        hops.append({"name": current, "status": target_status, "addresses": [r["data"] for r in found],
                     "resolver": a["resolver"], "aaaa_answers": len(aaaa.get("records") or [])})
        break
    else:
        target_status = "TOO_MANY_HOPS"
    return {
        "name": name,
        "hops": hops,
        "target": current,
        "target_status": target_status or "UNKNOWN",
        "addresses": addresses,
        "resolver": last["resolver"] if last else None,
        "answered": True,
    }
