#!/usr/bin/env python3
"""How many real company hosts actually point into a takeover-prone provider?

The field corpus cannot measure the differential channel's precision, because none of its
388 hosts carries a CNAME into a provider zone - measured, and stated on the page. That
raises the next question, which is a data question and not a code one: could a field corpus
with candidates in it be built at all, or are real companies' subdomains simply not pointing
at these providers?

This enumerates one company's names the way the tool does, then asks DNS for each one's
CNAME chain and matches it against the fingerprint table. The output is the number that
decides whether a candidate-bearing field corpus is worth building: how many real hosts per
thousand point at a takeover-prone provider.

    python3 bench/field_cnames.py --domain huntington.com
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import dns, engine, enumerate as enum_mod  # noqa: E402
import records  # noqa: E402  (bench/records.py, the merge rule)


def cname_of(host, fpdb, timeout):
    chain = dns.cname_chain(host, timeout=timeout)
    targets = [hop["target"] for hop in chain.get("hops", []) if hop.get("target")]
    provider = engine.match_provider(chain, fpdb) if targets else None
    return {"host": host, "targets": targets,
            "provider": provider["id"] if provider else None,
            "answered": bool(chain.get("answered"))}


def merge_scans(previous, fresh):
    """Every candidate ever scanned, this run's verdict winning for a host it re-checked."""
    previous = previous or {}
    if records.is_count_only(previous):
        # Counts without rows cannot be merged without inventing evidence; keep the fuller.
        return records.fuller_first(previous, fresh)
    rows = records.merge_by_key(previous.get("rows"), (fresh or {}).get("rows"), key="host")
    if not rows:
        return fresh or previous
    verdicts = {}
    for row in rows:
        verdicts[row.get("verdict")] = verdicts.get(row.get("verdict"), 0) + 1
    findings = [f for f in list(previous.get("findings") or []) + list((fresh or {}).get("findings") or [])
                if f.get("host") in {r["host"] for r in rows}
                and next(r for r in rows if r["host"] == f["host"]).get("verdict") == "dangling"]
    return {"hosts": len(rows), "verdicts": verdicts, "rows": rows, "findings": findings}


def classify_empty_enumeration(domain: str, sources, at: str):
    """A domain that produced no names: a measured zero, or nothing measured at all.

    A source that answered and returned nothing measured a domain with no certificates; a source
    that refused measured nothing. The first is a zero, the second is undecided, and writing one as
    the other is a claim about the domain that the run never made - measured 2026-12-28, when
    amzndns.com came back labelled "every certificate source refused:" with an empty list of
    refusals. Returns ("empty" | "attempted", entry).
    """
    answered = [r for r in sources if r.get("ok")]
    failed = [r for r in sources if not r.get("ok")]
    if answered and not failed:
        return "empty", {"domain": domain, "at": at, "sources": [r.get("source") for r in answered]}
    why = ", ".join("%s %s" % (r.get("source"), r.get("error") or r.get("status") or "no answer")
                    for r in failed)
    return "attempted", {"domain": domain, "at": at,
                         "why": ("every certificate source refused: " + why) if why
                                else "no source answered"}


def merge_attempts(previous, fresh):
    """One entry per domain the sources refused, the latest reason winning."""
    out = {a["domain"]: a for a in previous if isinstance(a, dict) and a.get("domain")}
    for a in fresh:
        old = out.get(a["domain"])
        if old and old.get("at"):
            a = dict(a)
            a.setdefault("first_at", old.get("first_at") or old.get("at"))
        out[a["domain"]] = a
    return [out[d] for d in sorted(out)]


def merge_blocks(previous, fresh):
    """Every domain ever measured, the fuller enumeration winning.

    A record that holds only the last run makes the rate follow whichever sources answered.
    """
    return records.merge_by_key(previous, fresh, key="domain",
                                better=lambda new, old: new.get("hosts", 0) > old.get("hosts", 0))


def _rescan(args):
    """Re-check the hosts the record already holds, without asking a certificate source.

    A rule change can alter how a host the record already measured is decided. Asking the
    certificate sources again to rediscover the same names costs a throttled request and
    changes nothing, so this re-asks the tool about the hosts already recorded and merges
    the new verdicts in, keeping every row.
    """
    with open(args.out, encoding="utf-8") as fh:
        doc = json.load(fh)
    scan = doc.get("scan") or {}
    hosts = [row["host"] for row in scan.get("rows") or []
             if row["host"] != "withheld-until-the-owner-is-told"]
    if args.rescan_provider:
        # A rule that applies to one provider re-decides that provider's hosts and no others: the
        # whole block takes longer than a command allows, and re-asking 600 hosts to settle 50 is
        # work nobody asked for. The provider of each undecided host is in the walk record.
        path = os.path.join(ROOT, "bench", "data", "unverifiable-hosts.json")
        with open(path, encoding="utf-8") as fh:
            rows = (json.load(fh) or {}).get("rows") or []
        wanted = {r["host"] for r in rows if r.get("provider") == args.rescan_provider}
        hosts = [h for h in hosts if h in wanted]
        print("re-deciding %d host(s) at %s" % (len(hosts), args.rescan_provider))
    if args.max_scan and len(hosts) > args.max_scan:
        # A rule change re-decides 852 hosts, which is longer than one command may run. The merge
        # keeps what earlier batches decided, so the block can be finished across runs instead of
        # being killed with nothing written.
        already = {row["host"] for row in scan.get("rows") or [] if row.get("rescanned_at_rule")}
        todo = [h for h in hosts if h not in already][:args.max_scan]
        print("rescanning %d of %d host(s); %d already re-decided"
              % (len(todo), len(hosts), len(already)), flush=True)
        hosts = todo
    fpdb = engine.load_fingerprints()
    fresh = engine.scan(hosts, fpdb, concurrency=args.workers, timeout=10.0, discover=True)
    block = {
        "hosts": len(fresh),
        "verdicts": {v: sum(1 for r in fresh if r["verdict"] == v)
                     for v in sorted({r["verdict"] for r in fresh})},
        "rows": [_scan_row(r, {"rescanned_at_rule": True}) for r in fresh],
        "findings": [{"host": r["host"], "reason": r.get("reason"), "decided_by": r.get("decided_by")}
                     for r in fresh if r["verdict"] == engine.FINDING],
    }
    merged = merge_scans(scan, block)
    # Which rule decided these rows, and when. A count whose rule is unstated cannot be compared
    # with the count it replaced, and the apex-target rule of 6be7206 changed 11 of them.
    merged["rule"] = ("re-decided %s under the apex-target rule (a CNAME target equal to a provider's "
                      "suffix is the provider's own zone root): %d of %d rows"
                      % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                         sum(1 for r in merged.get("rows") or [] if r.get("rescanned_at_rule")),
                         len(merged.get("rows") or [])))
    merged["candidates"] = scan.get("candidates")
    merged["unscanned"] = scan.get("unscanned")
    if scan.get("redacted"):
        merged["redacted"] = scan["redacted"]
    # A rescan writes the scan block just as a scan does, so it carries the same protocol: every
    # dangling verdict is asked of two public resolvers, a confirmed one is withheld by hash, and
    # the record is not written at all if a confirmed finding has no hash to hide behind.
    known = withheld_hashes()
    merged, opinion = second_opinion(merged, known)
    merged, _rewritten = redact_known_findings(merged, known)
    prev = (scan.get("second_opinion_totals") or {})
    merged["second_opinion_totals"] = {
        "checked": (prev.get("checked") or 0) + opinion["checked"],
        "confirmed": (prev.get("confirmed") or 0) + opinion["confirmed"],
        "downgraded": (prev.get("downgraded") or 0) + len(opinion["downgraded"]),
    }
    unheld = unheld_findings(merged.get("rows") or [], known)
    if unheld:
        print("refusing to write: %d confirmed finding(s) have no hash in "
              "bench/data/finding-verification.json" % len(unheld))
        return 1
    doc["scan"] = merged
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
        fh.write("\n")
    print(json.dumps({"rechecked": len(fresh), "verdicts": block["verdicts"],
                      "findings": len(block["findings"])}, indent=1))
    return 0


PLACEHOLDER = "withheld-until-the-owner-is-told"


def _host_hash(host):
    import hashlib
    return hashlib.sha256((host or "").strip().lower().rstrip(".").encode()).hexdigest()[:16]


def withheld_hashes(path=None):
    """Hashes of the hosts that must never appear in this record by name.

    bench/data/finding-verification.json keeps each verified finding as a hash and a label,
    which is what lets a later scan recognise a host it has already promised to withhold
    without the name being stored anywhere. Before this existed the redaction was done by
    hand after each scan, and on 2026-12-28 an adobe.com run re-discovered the withheld host
    and wrote its real name into scan.rows and scan.findings; the guard caught it, but only
    because someone remembered to look.
    """
    path = path or os.path.join(ROOT, "bench", "data", "finding-verification.json")
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh) or {}
    return {f["host_hash"] for f in doc.get("findings") or [] if f.get("host_hash")}


def _scan_row(result, extra=None):
    """One row of the scan block: what was decided, on what target, at which provider.

    The matched target is the thing a rule change turns on - the apex-target rule of 6be7206 was
    found by hand because no row carried it - so every row carries it now, whether or not the row
    was kept for another reason.
    """
    provider = result.get("provider")
    target = None
    if isinstance(provider, dict):
        target = provider.get("matched_target")
    if not target:
        target = (result.get("dns") or {}).get("target")
    row = {"host": result["host"], "verdict": result["verdict"], "target": target,
           "provider": provider.get("id") if isinstance(provider, dict) else None}
    if extra:
        row.update(extra)
    return row


def redact_known_findings(block, hashes):
    """Rewrite any withheld host the scan has just re-discovered, and drop duplicates.

    Returns (block, how many host names were rewritten). Rows, findings and the queue are all
    covered: a name left in findings after rows were redacted is the same disclosure.
    """
    if not hashes:
        return block, 0
    changed = 0

    def label(value):
        nonlocal changed
        if value and _host_hash(value) in hashes:
            changed += 1
            return PLACEHOLDER
        return value

    rows, seen = [], set()
    for row in block.get("rows") or []:
        row = dict(row)
        row["host"] = label(row.get("host"))
        # A row's target can be the withheld host itself when the record pointed at its own name.
        if "target" in row:
            row["target"] = label(row.get("target"))
        if row["host"] in seen:
            continue
        seen.add(row["host"])
        rows.append(row)
    block["rows"] = rows
    findings, seen_f = [], set()
    for finding in block.get("findings") or []:
        finding = dict(finding)
        finding["host"] = label(finding.get("host"))
        if finding["host"] in seen_f:
            continue
        seen_f.add(finding["host"])
        findings.append(finding)
    block["findings"] = findings
    kept = []
    for host in block.get("queue") or []:
        if host and _host_hash(host) in hashes:
            changed += 1
            continue
        kept.append(host)
    block["queue"] = kept
    block["hosts"] = len(rows)
    counts = {}
    for row in rows:
        counts[row.get("verdict")] = counts.get(row.get("verdict"), 0) + 1
    block["verdicts"] = counts
    return block, changed


def second_opinion(block, hashes, timeout=8.0, random_labels=("alpha", "beta")):
    """A dangling verdict is not a finding until a public resolver agrees with it.

    The scan decides by its own chain and one page fetch. On 2026-12-28 a booking.com host came
    back dangling from the scan while both public resolvers found an address for its target - the
    tool's own resolver had answered oddly, and the record was about to carry a stranger's host as
    a takeover finding. So every dangling verdict the scan produces is now asked again of Google
    and Cloudflare, and one that is not confirmed is downgraded to unverifiable and said to be.

    Returns (block, report). A row that survives keeps its verdict and must then be withheld: its
    hash has to be in bench/data/finding-verification.json before the record is written, and the
    caller refuses to write otherwise.
    """
    import verify_finding  # bench/verify_finding.py
    report = {"checked": 0, "confirmed": 0, "downgraded": []}
    for row in block.get("rows") or []:
        if row.get("verdict") != engine.FINDING:
            continue
        if row.get("host") == PLACEHOLDER:
            # A row that has already been withheld carries a label, not a hostname: asking a
            # resolver about the label gets "no such name" and would downgrade the one finding
            # this record is protecting. Its verification is the hash entry, not this pass.
            continue
        if _host_hash(row["host"]) in hashes:
            continue
        report["checked"] += 1
        try:
            out = verify_finding.verify(row["host"], PLACEHOLDER, timeout, list(random_labels))
        except Exception as exc:  # a resolver that cannot be asked is not an agreement
            out = {"verdict": "unavailable", "error": str(exc)}
        if out.get("verdict") == "dangling_confirmed":
            report["confirmed"] += 1
            continue
        row["verdict"] = engine.UNVERIFIABLE
        report["downgraded"].append({"host": row["host"],
                                     "why": "two public resolvers were asked and did not agree: %s"
                                            % out.get("verdict")})
    if report["downgraded"]:
        counts = {}
        for row in block.get("rows") or []:
            counts[row.get("verdict")] = counts.get(row.get("verdict"), 0) + 1
        block["verdicts"] = counts
        block["findings"] = [f for f in block.get("findings") or []
                             if f.get("host") not in {d["host"] for d in report["downgraded"]}]
    block["second_opinion"] = report
    return block, report


def unheld_findings(rows, hashes):
    """Confirmed findings whose name is not yet covered by the verification record.

    A row already carrying the withheld label is not one of them: its hash is in the record under
    the real name, and the label's own hash never will be. Flagging it stopped every scan dead on
    2026-12-28 with a message that named the finding it was protecting.
    """
    return [row["host"] for row in rows
            if row.get("verdict") == engine.FINDING
            and row.get("host") != PLACEHOLDER
            and _host_hash(row["host"]) not in hashes]


def scan_queue(previous_scan, candidates, rows):
    """The names an earlier run found and this one has not decided yet.

    Kept in the record so a run whose enumeration is thinner can still reach them. A host
    that already has a row is dropped; a redacted host is never in here, because redaction
    rewrites the row it is in, and the queue is built from rows that exist.
    """
    decided = {row.get("host") for row in (rows or [])}
    return sorted((set((previous_scan or {}).get("queue") or []) | set(candidates)) - decided)


def scan_has_work(previous_scan, candidates):
    """Whether there is anything to scan: new candidates, or queued names not yet decided."""
    return bool(scan_todo(previous_scan, candidates))


def scan_todo(previous_scan, candidates, max_scan=0):
    """Which candidates this run should scan: new ones first, then the carried queue."""
    already = {row.get("host") for row in ((previous_scan or {}).get("rows") or [])}
    fresh = [c for c in candidates if c not in already]
    if not fresh:
        fresh = [h for h in ((previous_scan or {}).get("queue") or []) if h not in already]
    return fresh[:max_scan] if max_scan else fresh


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", action="append", default=[],
                    help="repeatable; each domain is enumerated and measured, and the record "
                         "keeps every one plus the totals across them")
    ap.add_argument("--limit", type=int, default=0, help="0 means every enumerated name")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--timeout", type=float, default=6.0)
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "field-cnames.json"))
    ap.add_argument("--rescan-provider", default=None,
                    help="with --rescan, re-decide only the undecided hosts at this provider")
    ap.add_argument("--rescan", action="store_true",
                    help="re-check the hosts already in the scan block instead of enumerating; "
                         "used when a rule change alters how those hosts are decided")
    ap.add_argument("--max-scan", type=int, default=0,
                    help="scan at most this many candidates in one run; 0 scans them all. A "
                         "domain with a hundred candidates cannot be scanned inside one "
                         "command, and the merge keeps what earlier runs scanned")
    ap.add_argument("--unheld-out", default=None,
                    help="where a confirmed finding with no verification hash may be named, so it "
                         "can be verified and withheld; never inside the repository")
    ap.add_argument("--queue-only", action="store_true",
                    help="skip enumeration and scan the queue the record already carries; used "
                         "when one company finds more candidates than a command can scan")
    ap.add_argument("--scan", action="store_true",
                    help="run the whole tool over the hosts that point into a provider, which is "
                         "the precision measurement this file exists to make possible")
    args = ap.parse_args(argv)

    started = time.time()
    previous_doc = {}
    if args.rescan:
        return _rescan(args)
    if os.path.exists(args.out):
        try:
            with open(args.out, encoding="utf-8") as fh:
                previous_doc = json.load(fh) or {}
        except (OSError, ValueError):
            previous_doc = {}
    fpdb = engine.load_fingerprints()
    # A company can find more candidates than one command can scan - m-files.com brought 115 on
    # 2026-12-28 and the run scanned 15 of them. Working through that queue should not cost a
    # fresh enumeration of a domain nobody asked about.
    domains = [] if args.queue_only else (args.domain or ["huntington.com"])
    blocks, total_hosts, total_into, examples, candidates = [], 0, 0, [], []
    attempts, empty, measured_this_run = [], [], 0
    for domain in domains:
        found = enum_mod.enumerate_domain(domain, ("certspotter", "crt.sh"), timeout=45.0)
        # What the sources returned, before the cap. A capped run that records only the
        # names it kept reports its own slice as the domain's whole host count: on a
        # shared suffix that is the difference between five hundred and fifty thousand,
        # and the block would read as a measurement either way.
        enumerated = found["hosts"]
        hosts = enumerated[:args.limit] if args.limit else enumerated
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            rows = list(pool.map(lambda h: cname_of(h, fpdb, args.timeout), hosts))
        into_provider = [r for r in rows if r["provider"]]
        measured_this_run += len(rows)
        total_hosts += len(rows)
        total_into += len(into_provider)
        examples.extend(into_provider[:5])
        candidates.extend(r["host"] for r in into_provider)
        block = {
            "domain": domain,
            "hosts": len(rows),
            "hosts_with_a_cname": sum(1 for r in rows if r["targets"]),
            "hosts_into_a_provider": len(into_provider),
            "providers": sorted({r["provider"] for r in into_provider}),
            "sources": found["sources"],
            "enumerated": len(enumerated),
            # When this company was last measured. Without it the walk has no pace: 51 of 200
            # domains is a position, not a rate, and "how long until the corpus is walked"
            # cannot be answered from a position.
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        if len(enumerated) > len(hosts):
            # A floor, labelled as one. hosts is what was measured; enumerated is what the
            # sources offered. Neither is the other, and the record says which is which.
            block["truncated"] = True
            block["enumeration_limit"] = args.limit
        if enumerated:
            blocks.append(block)
        else:
            # Zero hostnames has two causes that must not be written as one. A source that
            # answered and returned nothing measured a domain with no certificates; a source
            # that refused measured nothing at all. The first is a zero, the second is
            # undecided - and a zero was being labelled a refusal until amzndns.com came back
            # with "every certificate source refused:" and an empty list of refusals.
            kind, entry = classify_empty_enumeration(domain, found["sources"],
                                                     time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            (empty if kind == "empty" else attempts).append(entry)
        print("  %-20s %5d hosts, %3d into a provider" % (domain, len(rows), len(into_provider)),
              flush=True)
    previous = previous_doc.get("domains") or []
    blocks = merge_blocks(previous, blocks)
    total_hosts = sum(b["hosts"] for b in blocks)
    total_into = sum(b["hosts_into_a_provider"] for b in blocks)
    # A run that enumerated nothing measured nothing, and the record must not move:
    # measured_at would claim a fresh measurement, and examples would be rebuilt from an
    # empty list. Measured 2026-12-28, when a second adobe run enumerated zero hosts and
    # rewrote both.
    fresh = measured_this_run > 0
    if not examples and previous_doc.get("examples"):
        examples = previous_doc["examples"]
    doc = {
        "measured_at": (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) if fresh
                        else previous_doc.get("measured_at")
                        or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())),
        "domains": blocks,
        "hosts": total_hosts,
        "hosts_with_a_cname": sum(b["hosts_with_a_cname"] for b in blocks),
        "hosts_into_a_provider": total_into,
        "per_thousand": round(1000.0 * total_into / max(1, total_hosts), 1),
        "providers": sorted({p for b in blocks for p in b["providers"]}),
        "examples": examples[:10],
        # Which domains the enumeration was capped on, so a total that is a floor says so
        # where the total is read rather than only inside the block it came from.
        "truncated_domains": sorted(b["domain"] for b in blocks if b.get("truncated")),
        # Domains the sources would not enumerate, with the reason each one gave. Kept out
        # of the company counts and in the record, so "undecided" is visible instead of
        # looking like a domain that has no hostnames.
        # A refusal on a later pass must not relabel a domain this record already measured:
        # verywellfamily.com was refused twice, enumerated on the third try, and then sat in
        # both lists. Measured domains win.
        "attempted": [a for a in merge_attempts(previous_doc.get("attempted") or [], attempts)
                      if a["domain"] not in {b["domain"] for b in blocks}],
        # Domains the sources answered cleanly and returned no hostnames for. A measured
        # zero, kept apart from the refusals above.
        "enumerated_empty": [a for a in merge_attempts(previous_doc.get("enumerated_empty") or [],
                                                       empty)
                             if a["domain"] not in {b["domain"] for b in blocks}],
        "seconds": round(time.time() - started, 1),
    }
    if total_hosts == 0:
        # A run where both certificate sources refused is not a measurement of how often
        # real hosts point at providers. Writing it would replace the last real record
        # with a zero and the page would then claim a rate of nothing. The refusal itself
        # is still a fact worth keeping, so it is written beside the untouched figures.
        if (doc["attempted"] != (previous_doc.get("attempted") or [])
                or doc["enumerated_empty"] != (previous_doc.get("enumerated_empty") or [])):
            kept = dict(previous_doc or {})
            kept["attempted"] = doc["attempted"]
            kept["enumerated_empty"] = doc["enumerated_empty"]
            with open(args.out, "w", encoding="utf-8") as fh:
                json.dump(kept, fh, indent=1)
                fh.write("\n")
            print("recorded %d refused enumeration(s) without moving the measurement"
                  % len(attempts))
        print("no hosts enumerated for any domain (%s); %s left unchanged"
              % (", ".join(attempts[0]["domain"] if attempts else "?"), os.path.basename(args.out)))
        return 1
    previous_scan = previous_doc.get("scan") or {}
    # A run without --scan still measures hostnames, and it used to rewrite the record with
    # no scan block at all: 654 scanned rows, their verdicts and the withheld finding went
    # with it. Measured 2026-12-28, on a two-domain run that only asked for enumeration.
    if not args.scan and previous_scan:
        doc["scan"] = previous_scan
    # A run whose enumeration came back empty can still have work: the queue holds names an
    # earlier run found and this one has not decided. Gating the scan on `candidates` alone
    # stranded 45 yelp.com names on 2026-12-28, minutes after the queue was added for exactly
    # that case - the source refused the domain and the queue could not be reached.
    if args.scan and scan_has_work(previous_scan, candidates):
        # A partial scan has to move forward. Taking the first N candidates every time
        # re-scanned the same N and never reached the rest: measured on 2026-12-28, two
        # runs with --max-scan 40 and 20 left the record at the same 40 of 73.
        # A thinner enumeration must not strand the names an earlier run found and did not
        # scan. Measured 2026-12-28: 94 of 182 candidates were unscanned, and the next run's
        # enumeration returned only hosts already scanned, so the scan block could never move
        # and the record sat at 88 of 182 with no way forward. scan_todo falls back to the
        # queue the record carries.
        todo = scan_todo(previous_scan, candidates, args.max_scan)
        scanned = engine.scan(todo, fpdb, concurrency=args.workers, timeout=10.0, discover=True)
        doc["scan"] = {
            "hosts": len(scanned),
            "verdicts": {v: sum(1 for r in scanned if r["verdict"] == v)
                         for v in sorted({r["verdict"] for r in scanned})},
            # Every row carries when its verdict was drawn. Without it a re-take can only be
            # compared against the record's enumeration time, which is a different event: the
            # page said "1 minute apart" about a verdict drawn hours earlier.
            "rows": [_scan_row(r, {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
                     for r in scanned],
            "findings": [{"host": r["host"], "reason": r.get("reason"),
                          "decided_by": r.get("decided_by")}
                         for r in scanned if r["verdict"] == engine.FINDING],
        }
        doc["scan"] = merge_scans(previous_scan, doc["scan"])
        # How much of the candidate set the record actually covers. A partial run that
        # reported only what it scanned would read as "this many candidates, these
        # verdicts" and hide the rest.
        # Coverage is a property of the whole record, not of the domain scanned last: the
        # scan block merges every domain's rows, so the denominator is the candidates every
        # domain found. Reporting the last run's count made 85 rows sit under a denominator
        # of 75, which reads as more scanned than exists.
        # The denominator is the union of candidate names this record has ever seen, not one
        # run's count. Each enumeration returns a slightly different set, so rows accumulate
        # across runs and a single run's count undercounts them: measured 2026-12-28, three
        # nytimes.com runs took the record to 203 decided while the block said 185 candidates,
        # which reads as more scanned than exists. Names still queued are the rest.
        # What has not been scanned yet, by name, so the next run can reach it even when its
        # enumeration is thinner than the one that found these.
        doc["scan"]["queue"] = scan_queue(previous_scan, candidates,
                                          doc["scan"].get("rows") or [])
        # A scan that re-discovers a withheld host writes its real name; redact it here, by
        # hash, so the record is never committed with it. Duplicates collapse too, because a
        # re-discovered host already has a row.
        known = withheld_hashes()
        doc["scan"], opinion = second_opinion(doc["scan"], known)
        if opinion["downgraded"]:
            print("downgraded %d dangling verdict(s) a public resolver did not confirm"
                  % len(opinion["downgraded"]))
        # A cumulative tally, because the last pass alone forgets: a downgraded row is no longer
        # dangling, so the next pass never sees it again and a reader would be told that nothing
        # was ever downgraded.
        prev = (previous_scan.get("second_opinion_totals") or {})
        doc["scan"]["second_opinion_totals"] = {
            "checked": (prev.get("checked") or 0) + opinion["checked"],
            "confirmed": (prev.get("confirmed") or 0) + opinion["confirmed"],
            "downgraded": (prev.get("downgraded") or 0) + len(opinion["downgraded"]),
        }
        doc["scan"], rewritten = redact_known_findings(doc["scan"], known)
        # A finding that survived the second opinion is somebody else's dangling record and its
        # name must not reach the repository until its hash is in the verification record. Refuse
        # to write the record rather than publish it.
        unheld = unheld_findings(doc["scan"]["rows"], known)
        if unheld:
            # The names go to a private file, never to the record: a confirmed finding is somebody
            # else's dangling record and the repository must not carry it before its owner is told.
            # Printing them would put them in a CI log, so they go to a path the caller chooses.
            if args.unheld_out:
                with open(args.unheld_out, "w", encoding="utf-8") as fh:
                    json.dump({"unheld": unheld}, fh, indent=1)
                    fh.write("\n")
            print("refusing to write: %d confirmed finding(s) have no hash in "
                  "bench/data/finding-verification.json - run bench/verify_finding.py --host <name> "
                  "for each, then re-run this scan%s"
                  % (len(unheld), (" (names written to %s)" % args.unheld_out) if args.unheld_out else ""))
            return 1
        if rewritten:
            print("redacted %d re-discovered withheld host name(s)" % rewritten)
        # The denominator is the union of candidate names this record has ever seen, not one
        # run's count: rows accumulate across runs and a single run's count undercounts them.
        # Measured 2026-12-28, when three nytimes.com runs took the record to 203 decided while
        # the block still said 185 candidates, which reads as more scanned than exists. What is
        # still queued is the rest, so the two always add up to the record.
        doc["scan"]["candidates"] = len(doc["scan"].get("rows") or []) + len(doc["scan"].get("queue") or [])
        doc["scan"]["unscanned"] = len(doc["scan"].get("queue") or [])
        if previous_scan.get("redacted"):
            # Why a host is missing from a record is part of the record. A scan rewrites the
            # block, and dropping the note would leave a withheld row with no explanation -
            # caught by the test that requires one, on 2026-12-28.
            doc["scan"]["redacted"] = previous_scan["redacted"]
    elif args.scan:
        # A scan with nothing to scan is not a result. Keeping the previous block is the
        # same rule the totals get above, one level down.
        doc["scan"] = previous_scan
        print("no candidates this run; the previous scan block is kept")
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
        fh.write("\n")
    print(json.dumps({k: v for k, v in doc.items() if k != "examples"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
