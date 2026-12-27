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
        # A blocked entry is verified when the provider still refuses to answer.
        result["result"] = "match" if chosen["status"] in (401, 403, 429, 503) else "drift"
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
    }
    summary["mismatched"] = summary["drifted"] + summary["unreachable"] + summary["unprobeable"]
    return {"schema": 1, "tool": "dangle", "started_at": started, "fingerprints_probed_at": fpdb.get("probed_at"),
            "summary": summary, "results": results}


def render_text(doc: dict) -> str:
    s = doc["summary"]
    lines = ["fingerprint verification, %s" % doc["started_at"],
             "%d entries: %d match today's provider response, %d drifted, %d unreachable, %d unprobeable"
             % (s["entries"], s["matched"], s["drifted"], s["unreachable"], s["unprobeable"]), ""]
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
