"""Output. Every verdict carries the evidence that produced it."""
from __future__ import annotations

import csv
import io
import json

from . import __version__, engine


def to_document(results: list, meta: dict) -> dict:
    summary = engine.summarise(results)
    return {
        "schema": 1,
        "tool": "dangle",
        "version": __version__,
        "started_at": meta.get("started_at"),
        "finished_at": meta.get("finished_at"),
        "duration_ms": meta.get("duration_ms"),
        "inputs": meta.get("inputs", []),
        "sources": meta.get("sources", []),
        "skipped_inputs": meta.get("skipped_inputs", []),
        "truncated": meta.get("truncated"),
        "summary": summary,
        "results": sorted(results, key=lambda r: (engine.VERDICT_ORDER.index(r["verdict"])
                                                  if r["verdict"] in engine.VERDICT_ORDER else 99,
                                                  r["host"])),
    }


def _dns_line(record: dict) -> str:
    chain = record.get("dns") or {}
    hops = chain.get("hops") or []
    if not hops:
        return "no dns answer"
    parts = []
    for hop in hops:
        if hop.get("status") == "CNAME":
            parts.append("%s -CNAME-> %s" % (hop["name"], hop.get("target")))
        elif hop.get("status") in ("NXDOMAIN", "UNANSWERED"):
            parts.append("%s %s" % (hop["name"], hop["status"]))
        else:
            parts.append("%s %s" % (hop["name"], hop.get("status")))
    return " | ".join(parts)


def _http_line(record: dict) -> str:
    h = record.get("http") or {}
    if not h:
        return ""
    bits = ["status %s" % h.get("status")]
    if h.get("tls_error"):
        bits.append("tls: %s" % h["tls_error"][:80])
    if h.get("body_sha256"):
        bits.append("body sha256 %s" % h["body_sha256"][:16])
    return ", ".join(bits)


def _discovery_lines(record: dict) -> list:
    """The measured channel's evidence, in the same shape as the table's.

    A finding decided by measurement has to show its working in the terminal the
    same way a fingerprint finding does: which zone was probed, what the provider
    served for two names nobody registered, and what it served a name it has
    allocated. Otherwise the reader has to open the JSON to see why.
    """
    measured = (record.get("evidence") or {}).get("discovery")
    if not measured:
        return []
    out = ["    measured   zone %s, %s" % (measured.get("zone"), measured.get("decision"))]
    for page in measured.get("unregistered") or []:
        out.append("               unregistered %s -> status %s, %s bytes"
                   % (page.get("name"), page.get("status"), page.get("bytes")))
    template = measured.get("template") or {}
    if template:
        out.append("               template     %s, %d differing token(s) between the two"
                   % ("stable" if template.get("stable") else "unstable", len(template.get("noise") or [])))
    control = measured.get("control") or {}
    for entry in (control.get("checked") or [])[:4]:
        out.append("               control      %s (%s) status %s, same page as unregistered: %s"
                   % (entry.get("name"), entry.get("kind"), entry.get("status"),
                      "yes" if entry.get("same_as_unregistered") else "no"))
    disputed = (record.get("provider") or {}).get("claim_disputed")
    if disputed:
        out.append("    disputed   the community list marks this provider %s, so whether a stranger "
                   "can claim the name is open: %s" % (disputed.get("list_status"), disputed.get("list")))
    if measured.get("zone_answer") and not measured.get("zone"):
        # Why there is no page to compare, in words a reader can act on: a zone that
        # answers NXDOMAIN is refusing, a zone that answers with no address is saying
        # the name is absent. Same verdict, different next step.
        out.append("               zone       %s" % measured["zone_answer"])
    if measured.get("reason"):
        out.append("               because      %s" % measured["reason"])
    return out


def render_text(doc: dict, show_candidates: bool = False, show_clean: bool = False) -> str:
    out = []
    results = doc["results"]
    findings = [r for r in results if r["verdict"] == engine.FINDING]
    candidates = [r for r in results if r["verdict"] == engine.CANDIDATE]
    others = [r for r in results if r["verdict"] not in (engine.FINDING, engine.CANDIDATE)]

    out.append("dangle %s  %s" % (doc["version"], doc.get("finished_at") or ""))
    out.append("")
    if findings:
        out.append("FINDINGS (%d)" % len(findings))
        for r in findings:
            p = r.get("provider") or {}
            out.append("  %s" % r["host"])
            out.append("    provider   %s (%s) [%s]" % (p.get("service"), p.get("matched_target"), p.get("class")))
            out.append("    why        %s" % r.get("reason"))
            out.append("    dns        %s" % _dns_line(r))
            http_line = _http_line(r)
            if http_line:
                out.append("    http       %s" % http_line)
            out.extend(_discovery_lines(r))
            markers = (r.get("evidence") or {}).get("markers_matched") or []
            if markers:
                out.append("    matched    %s" % " ; ".join(markers))
            if p.get("claimable"):
                out.append("    claimable  %s" % p.get("claim_note"))
            out.append("    fix        remove the dangling record, or claim the name at the provider")
            out.append("")
    if candidates:
        label = "CANDIDATES (%d)" % len(candidates)
        if not show_candidates:
            label += "  - not findings; rerun with --show-candidates for the evidence"
        out.append(label)
        if show_candidates:
            for r in candidates:
                p = r.get("provider") or {}
                out.append("  %s  [%s]  %s" % (r["host"], p.get("service"), r.get("reason")))
                out.append("    dns        %s" % _dns_line(r))
                http_line = _http_line(r)
                if http_line:
                    out.append("    http       %s" % http_line)
                out.extend(_discovery_lines(r))
        out.append("")

    if show_clean and others:
        # A decided host that is not a finding still has a reason, and for `dangle probe` that reason
        # is the whole answer: "1 clean" to the question "would a record pointing here be claimable?"
        # tells a reader nothing about why. Measured 2026-12-29 on `dangle probe herokuapp.com`,
        # which printed the summary and not one word about the zone root it had just recognised.
        out.append("DECIDED (%d)  - checked, and not a finding" % len(others))
        for r in others:
            out.append("  %-44s %-16s %s" % (r["host"], r["verdict"], r.get("reason")))
        out.append("")

    s = doc["summary"]
    out.append("SUMMARY  %d hosts checked: %d dangling, %d candidate, %d unverifiable, %d dead, %d clean, %d unresolved"
               % (s["hosts_checked"], s["findings"], s["candidates"], s["unverifiable"],
                  s["dead_cnames"], s["claimed"] + s["not_a_candidate"], s["unresolved"]))
    if not findings and not s["findings"]:
        # "A clean run" is only true if every host was decided. A run whose hosts
        # went unresolved says nothing about them, and saying otherwise is the
        # sentence a reader would quote back as a pass.
        if s["unresolved"]:
            out.append("No dangling records found, but %d of %d host%s could not be resolved, so this run "
                       "says nothing about %s."
                       % (s["unresolved"], s["hosts_checked"],
                          "" if s["hosts_checked"] == 1 else "s",
                          "it" if s["unresolved"] == 1 else "them"))
        elif s["unverifiable"]:
            out.append("No dangling records found, and %d host%s could not be decided either way; the rest "
                       "of the run is clean, which is the normal result."
                       % (s["unverifiable"], "" if s["unverifiable"] == 1 else "s"))
        else:
            out.append("No dangling records found. A clean run is the normal result.")
    truncated = doc.get("truncated") or None
    if truncated:
        out.append("NOTE  --limit stopped this run at %d of %d hosts; nothing here is a statement "
                   "about the other %d"
                   % (truncated["checked"], truncated["given"], truncated["given"] - truncated["checked"]))
    skipped = doc.get("skipped_inputs") or []
    if skipped:
        shown = ", ".join("%r (%s)" % (s.get("value"), s.get("problem")) for s in skipped[:3])
        more = "" if len(skipped) <= 3 else " and %d more" % (len(skipped) - 3)
        out.append("NOTE  %d input%s %s not checked: %s%s"
                   % (len(skipped), "" if len(skipped) == 1 else "s",
                      "was" if len(skipped) == 1 else "were", shown, more))
    if doc.get("sources"):
        for src in doc["sources"]:
            if src.get("ok") is False:
                out.append("NOTE  source %s failed (%s); the host list is incomplete"
                           % (src.get("source"), src.get("error") or src.get("status")))
    return "\n".join(out)


def render_csv(doc: dict) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    # cname_target is the target of the last CNAME hop, and it is empty when there is no CNAME.
    # It used to hold the end of the chain, which for a name with no CNAME is the name itself:
    # every clean host came out of the CSV looking like a CNAME pointing at itself, which is a
    # defect the engine reports separately. The end of the chain keeps its own column.
    writer.writerow(["host", "verdict", "provider", "service", "reason", "cname_target",
                     "chain_target", "http_status", "body_sha256", "checked_at"])
    for r in doc["results"]:
        p = r.get("provider") or {}
        chain = r.get("dns") or {}
        h = r.get("http") or {}
        last_cname = ""
        for hop in (chain.get("hops") or []):
            if hop.get("status") == "CNAME" and hop.get("target"):
                last_cname = hop["target"]
        writer.writerow([r["host"], r["verdict"], p.get("id", ""), p.get("service", ""), r.get("reason", ""),
                         last_cname, chain.get("target", ""), h.get("status", ""),
                         h.get("body_sha256", ""), r.get("checked_at", "")])
    return buf.getvalue()


def render_json(doc: dict, pretty: bool = True) -> str:
    return json.dumps(doc, indent=1 if pretty else None, sort_keys=False)
