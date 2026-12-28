"""Command line entry point.

One command to run, on Windows cmd or PowerShell, on Kali or any Linux, and in
Termux:

    dangle scan example.com

Nothing here needs a config file, a key, or a service running anywhere.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

from . import __version__, engine, enumerate as enum_mod, report

PROGRESS_AFTER = 100     # a list shorter than this finishes before a line would help
PROGRESS_EVERY = 100


def _stdout_utf8() -> None:
    """Make output safe on a Windows console with a legacy code page."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _read_hosts(path: str) -> list:
    """Read a list of names, one per line. "-" reads standard input."""
    if path == "-":
        return _read_lines(sys.stdin)
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return _read_lines(fh)


def _read_lines(fh) -> list:
    hosts = []
    for line in fh:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        hosts.append(normalize_host(line)[0])
    return hosts


def normalize_host(text: str):
    """What to check, given what someone typed. Returns (host, notes).

    A stranger's first input is usually not a bare hostname: it is a URL copied
    out of a browser, or a host with a port on it. The honest reading of
    "https://blog.example.com:8443/post?id=2" is blog.example.com, and refusing
    it with "a hostname is letters, digits, dots and hyphens" blames the visitor
    for the tool's narrowness. Every change is returned as a note so the caller
    can say what it did rather than quietly checking something else.
    """
    raw = (text or "").strip()
    if not raw:
        return "", []
    s, notes = raw, []
    if "://" in s:
        s = s.split("://", 1)[1]
        notes.append("dropped the scheme")
    for sep, note in (("/", "dropped the path"), ("?", "dropped the query"),
                      ("#", "dropped the fragment")):
        if sep in s:
            s = s.split(sep, 1)[0]
            notes.append(note)
    if "@" in s:
        s = s.rsplit("@", 1)[1]
        notes.append("dropped the user part")
    if ":" in s:
        # Only a numeric tail is a port. Splitting on any colon turned "[::1]" into "[", and the
        # visitor was then told that "[" was skipped - a string they never typed. Measured
        # 2026-12-28 by running the CLI over a file of things a stranger pastes.
        head, _, tail = s.partition(":")
        if tail.isdigit():
            s = head
            notes.append("dropped the port")
    if s.endswith(".") and s.strip("."):
        s = s.rstrip(".")
        notes.append("dropped the trailing dot")
    if s != s.lower():
        notes.append("lowercased")
    s = s.lower()
    if any(ord(ch) > 127 for ch in s):
        # A name typed in its own script is a hostname, not a mistake: DNS wants
        # the A-label form of it. Handing the raw UTF-8 to the resolver produced
        # "unresolved", which reads as the name not existing when it does.
        try:
            ascii_form = s.encode("idna").decode("ascii")
        except UnicodeError:
            ascii_form = s
        if ascii_form != s:
            notes.append("converted to punycode")
            s = ascii_form
    if not s:
        # "http://" stripped to nothing and was then dropped without a word by the dedupe,
        # so an input the visitor typed was neither checked nor refused. Keeping the raw text
        # makes the skip message name it.
        notes.append("nothing left after that")
        return raw, notes
    return s, notes


def hostname_problem(host: str):
    """What is wrong with this string as a hostname, or None.

    The resolver answers "no such name" for anything, so an input that was never
    a hostname comes back as resolver_unreachable - which blames DNS for a typo.
    Saying what is wrong with the input is the honest answer, and it is the same
    check the browser console makes before it asks anything.
    """
    if not host:
        return "empty"
    if any(ch.isspace() for ch in host):
        return "a hostname cannot contain a space"
    if any(ord(ch) > 127 for ch in host):
        return "a hostname is ASCII on the wire; write it in punycode, like xn--mnchen-3ya.de"
    if "_" in host:
        # The underscore is the character people actually type: _dmarc, _acme-challenge,
        # _domainkey are DNS records, not hostnames. The generic alphabet message left the
        # visitor to work out which character it meant; measured 2026-12-28.
        return "a hostname cannot contain an underscore, like _dmarc.example.com"
    if not all(ch.isalnum() or ch in ".-" for ch in host):
        return "a hostname is letters, digits, dots and hyphens"
    if ".." in host:
        return "a hostname cannot have two dots in a row"
    if "." not in host.strip("."):
        return "a hostname needs a dot, like blog.example.com"
    labels = host.strip(".").split(".")
    if len(labels) == 4 and all(label.isdigit() for label in labels):
        # An address has no CNAME and no provider zone, so checking one answers a question
        # nobody asked: 192.0.2.1 came back not_a_candidate, which reads as a judgement about
        # a name. Measured 2026-12-28.
        return "an IP address is not a hostname; dangle checks names, not addresses"
    if len(host) > 253:
        return "a hostname cannot be longer than 253 characters"
    # One label is capped at 63 octets. Nothing checked it, so a 64-character label went to the
    # resolver, which answers "no such name" for a name that can never exist, and the visitor was
    # told the record was unresolved - a verdict about DNS for a string that was never a hostname.
    # Measured 2026-12-28 with a 64-character label.
    for label in host.strip(".").split("."):
        if len(label) > 63:
            return "a hostname label cannot be longer than 63 characters"
    # A label may not begin or end with a hyphen. "-dash.com" passed every check above and
    # went to the resolver, which answers "no such name" for it - the same blame-DNS-for-a-typo
    # problem this function exists to prevent. Measured 2026-12-28, feeding the CLI a file of
    # junk inputs.
    for label in host.strip(".").split("."):
        if label.startswith("-") or label.endswith("-"):
            return "a hostname label cannot begin or end with a hyphen"
    return None


def _valid_hosts_split(hosts):
    """(checked, skipped) for a list of inputs, each skip with its reason."""
    good, bad = [], []
    for host in hosts:
        problem = hostname_problem(host)
        if problem:
            bad.append((host, problem))
        else:
            good.append(host)
    return good, bad


def _say_skipped(skipped, quiet: bool, have_hosts: bool) -> None:
    """Say what was dropped from an input, and why.

    Normally --quiet silences this, because the report carries the same facts. When nothing
    survived there is no report, and a script got exit 2 and "no valid hostnames given" with no
    explanation - measured 2026-12-29 with `dangle check --quiet nonsense`. The tool promises that
    what was dropped is said rather than assumed, so in that one case it is said anyway.
    """
    if not skipped:
        return
    if quiet and have_hosts:
        return
    for host, problem in skipped:
        print("skipping %r: %s" % (host, problem), file=sys.stderr)


def _valid_hosts(hosts, quiet=False) -> list:
    good, bad = _valid_hosts_split(hosts)
    if bad and not quiet:
        for host, problem in bad:
            print("skipping %r: %s" % (host, problem), file=sys.stderr)
    return good


def _progress_printer(args, total: int):
    """A run long enough to look hung says how far it has got.

    A thousand-host file printed nothing at all until it finished, which reads as a
    hang. The line goes to stderr, only when the list is long enough to matter, and
    never under --quiet, so a script's stdout is untouched.
    """
    if args.quiet or total <= PROGRESS_AFTER:
        if not args.verbose:
            return None
    seen = {"n": 0}

    def progress(record):
        seen["n"] += 1
        if args.verbose:
            print("  %-50s %s" % (record["host"], record["verdict"]), file=sys.stderr)
        elif seen["n"] % PROGRESS_EVERY == 0 and seen["n"] < total:
            print("  checked %d of %d" % (seen["n"], total), file=sys.stderr)

    return progress


def _typed_host(text: str, quiet: bool = False) -> str:
    """Normalise one host given on the command line, saying so when it changed."""
    host, notes = normalize_host(text)
    if notes and not quiet:
        print("read %r as %s (%s)" % (text, host, ", ".join(notes)), file=sys.stderr)
    return host


def _dedupe(seq) -> list:
    seen, out = set(), []
    for item in seq:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _refused_domains(asked, sources):
    """[(domain, reason)] for each domain whose every certificate source refused.

    A domain is only in this list when it had sources and none of them answered. An empty list
    means every domain either answered or was never asked, and the caller says "no names" only then.
    """
    out = []
    for domain in asked:
        rows = [row for row in sources if row.get("domain") == domain]
        if rows and not any(row.get("ok") for row in rows):
            out.append((domain, ", ".join(
                "%s %s" % (row.get("source"), row.get("error") or "status %s" % row.get("status"))
                for row in rows)))
    return out


def _scan(args) -> int:
    started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    t0 = time.time()
    fpdb = engine.load_fingerprints(args.fingerprints)
    inputs, hosts, sources = [], [], []

    for domain in args.domains or []:
        inputs.append({"type": "domain", "value": domain})
        found = enum_mod.enumerate_domain(domain, tuple(args.sources), timeout=args.enumerate_timeout)
        sources.extend([dict(s, domain=domain) for s in found["sources"]])
        hosts.extend(found["hosts"])
        if not args.quiet:
            total = sum(1 for s in found["sources"] if s["ok"])
            print("enumerated %d hosts for %s from %d source(s)" % (len(found["hosts"]), domain, total),
                  file=sys.stderr)
            # A source that did not answer is the difference between "this domain has no subdomains"
            # and "one of the two places we ask did not answer", and the count alone cannot say
            # which. The JSON document always carried it; the line a person reads did not.
            for source in found["sources"]:
                if not source.get("ok"):
                    print("  note: %s did not answer for %s (%s), so this count is from the other "
                          "source only" % (source.get("source"), domain,
                                           source.get("error") or "status %s" % source.get("status")),
                          file=sys.stderr)
    for path in args.from_file or []:
        inputs.append({"type": "file", "value": os.path.abspath(path)})
        hosts.extend(_read_hosts(path))
    hosts.extend([_typed_host(h, args.quiet) for h in (args.hosts or [])])
    good, skipped = _valid_hosts_split(_dedupe(hosts))
    _say_skipped(skipped, args.quiet, bool(hosts))
    hosts = good
    given = len(hosts)
    truncated = None
    if args.limit:
        hosts = hosts[:args.limit]
        if len(hosts) < given:
            # --limit is for a run that cannot finish otherwise, and the run has to
            # say that it looked at part of the list: "100 hosts checked" reads as
            # the whole field when the field was 900.
            truncated = {"checked": len(hosts), "given": given}
    if not hosts:
        # "give a domain" is the wrong sentence when a domain was given and the
        # certificate sources answered nothing: it sends the reader to fix an input
        # that was fine.
        asked = [i["value"] for i in inputs if i.get("type") == "domain"]
        if asked:
            # Zero names is two different facts, and the record has kept them apart since
            # 2026-12-28: a source that answered and found nothing measured a domain with no
            # certificates, and a source that refused measured nothing at all. The scan's own line
            # said "the sources returned no names" for both, which is a claim about the domain that
            # a refusal never made.
            undecided = _refused_domains(asked, sources)
            if undecided:
                print("could not enumerate %s: every certificate source refused (%s), so this run "
                      "says nothing about the domain"
                      % (", ".join(domain for domain, _ in undecided),
                         "; ".join(reason for _, reason in undecided)), file=sys.stderr)
                return 3
            print("no hosts to check: the certificate sources answered and returned no names for %s"
                  % ", ".join(asked), file=sys.stderr)
        elif inputs:
            print("no hosts to check: %s produced no valid hostnames"
                  % ", ".join(i["value"] for i in inputs), file=sys.stderr)
        else:
            print("no hosts to check: give a domain, --from-file or a host", file=sys.stderr)
        return 2

    results = engine.scan(hosts, fpdb, concurrency=args.concurrency, timeout=args.timeout,
                          do_http=not args.no_http, progress=_progress_printer(args, len(hosts)),
                          discover=args.discover)
    doc = report.to_document(results, {
        "started_at": started_at,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "duration_ms": int((time.time() - t0) * 1000),
        "inputs": inputs,
        "sources": sources,
        "skipped_inputs": [{"value": h, "problem": p} for h, p in skipped],
        "truncated": truncated,
    })
    if not _emit(doc, args):
        return 2
    return _exit_code(doc, args.fail_on)


def _check(args) -> int:
    started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    t0 = time.time()
    fpdb = engine.load_fingerprints(args.fingerprints)
    gathered = [_typed_host(h, args.quiet) for h in (args.hosts or [])]
    for path in getattr(args, "from_file", None) or []:
        gathered.extend(_read_hosts(path))
    hosts, skipped = _valid_hosts_split(_dedupe(gathered))
    _say_skipped(skipped, args.quiet, bool(hosts))
    if not hosts:
        print("no valid hostnames given; pass a host, or --from-file with one per line",
              file=sys.stderr)
        return 2
    results = engine.scan(hosts, fpdb, concurrency=args.concurrency, timeout=args.timeout,
                          do_http=not args.no_http, discover=args.discover,
                          progress=_progress_printer(args, len(hosts)))
    doc = report.to_document(results, {
        "started_at": started_at,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "duration_ms": int((time.time() - t0) * 1000),
        "inputs": [{"type": "host", "value": h} for h in hosts],
        "skipped_inputs": [{"value": h, "problem": p} for h, p in skipped],
        "sources": [],
    })
    if not _emit(doc, args):
        return 2
    return _exit_code(doc, args.fail_on)


def _explain(args) -> int:
    fpdb = engine.load_fingerprints(args.fingerprints)
    host, notes = normalize_host(args.host)
    if notes:
        print("read %r as %s (%s)" % (args.host, host, ", ".join(notes)), file=sys.stderr)
    problem = hostname_problem(host)
    if problem:
        print("cannot check %r: %s" % (args.host, problem), file=sys.stderr)
        return 2
    record = engine.check_host(host, fpdb, do_http=not args.no_http, timeout=args.timeout,
                               discover=args.discover)
    print(report.render_json({"schema": 1, "tool": "dangle", "version": __version__,
                              "summary": engine.summarise([record]), "results": [record]}))
    return 0


def _probe(args) -> int:
    """Ask the provider what it says about these names, with no CNAME needed."""
    fpdb = engine.load_fingerprints(args.fingerprints)
    # The same check the other commands make. Without it, `dangle probe "hello world"`
    # asked the resolver about a string that was never a hostname and reported the
    # answer as a clean result.
    gathered = [_typed_host(h, args.quiet) for h in (args.hosts or [])]
    for path in getattr(args, "from_file", None) or []:
        gathered.extend(_read_hosts(path))
    hosts, skipped = _valid_hosts_split(_dedupe(gathered))
    _say_skipped(skipped, args.quiet, bool(hosts))
    if not hosts:
        print("no valid hostnames given; pass a provider name, like acme.herokuapp.com, "
              "or --from-file with one per line", file=sys.stderr)
        return 2
    results = []
    for host in hosts:
        results.append(engine.check_host(host, fpdb, do_http=not args.no_http,
                                         timeout=args.timeout, assume_target=True,
                                         discover=args.discover))
    doc = report.to_document(results, {"started_at": None, "finished_at": None, "duration_ms": None,
                                       "inputs": [{"type": "probe", "value": h} for h in hosts],
                                       "skipped_inputs": [{"value": h, "problem": p} for h, p in skipped],
                                       "sources": []})
    if not _emit(doc, args):
        return 2
    return _exit_code(doc, args.fail_on)


def _fingerprints(args) -> int:
    from . import verify
    fpdb = engine.load_fingerprints(args.fingerprints)
    known = {e["id"] for e in fpdb["entries"]}
    if args.only:
        unknown = [name for name in args.only if name not in known]
        if unknown:
            # `--only` with a name that is not in the table selected nothing, and
            # verifying nothing printed "Every fingerprint matched". A typo must not
            # produce a pass, in this command least of all.
            print("no such fingerprint: %s (see `dangle fingerprints` for the list)"
                  % ", ".join(unknown), file=sys.stderr)
            return 2
    if args.verify:
        result = verify.verify_all(fpdb, concurrency=args.concurrency, timeout=args.timeout,
                                   only=args.only)
        if args.json:
            print(report.render_json(result))
        else:
            print(verify.render_text(result))
        return verify.exit_code(result)
    if args.json:
        print(report.render_json(fpdb))
        return 0
    listed = [e for e in fpdb["entries"] if not args.only or e["id"] in args.only]
    counts = {}
    for entry in listed:
        counts[entry["class"]] = counts.get(entry["class"], 0) + 1
    print("dangle fingerprints, probed %s" % fpdb.get("probed_at"))
    print("%d entries: %s" % (len(listed),
                              ", ".join("%d %s" % (v, k) for k, v in sorted(counts.items()))))
    print("")
    for entry in listed:
        print("  %-22s %-28s %-11s claimable=%s" % (entry["id"], entry["service"], entry["class"],
                                                    "yes" if entry["claimable"] else "no"))
    print("")
    print("run `dangle fingerprints --verify` to re-probe every provider and prove the list still matches")
    return 0


def _emit(doc: dict, args) -> bool:
    """Write the report where it was asked for. False means it could not be written."""
    if args.out:
        text = report.render_json(doc) if args.format == "json" else (
            report.render_csv(doc) if args.format == "csv" else report.render_text(doc, args.show_candidates,
                                                                                    args.show_clean))
        try:
            with open(args.out, "w", encoding="utf-8", newline="") as fh:
                fh.write(text + ("\n" if not text.endswith("\n") else ""))
        except OSError as exc:
            # A directory that is not there is a write that failed, and saying
            # "cannot read" about an output path sends the reader to the wrong end
            # of the command.
            print("cannot write %s: %s" % (args.out, exc.strerror or exc), file=sys.stderr)
            return False
        if not args.quiet:
            print("wrote %s" % args.out, file=sys.stderr)
        # The same rule for every format: --out writes the report instead of printing
        # it, and --print-report asks for both. It used to depend on the format - text
        # and csv printed as well, json did not - which made "--out also writes" true
        # for two formats and false for the third, and left the help describing the
        # behaviour of the two.
        if not args.print_report:
            return True
    if args.format == "json":
        print(report.render_json(doc))
    elif args.format == "csv":
        sys.stdout.write(report.render_csv(doc))
    else:
        print(report.render_text(doc, args.show_candidates, args.show_clean))
    return True


def _exit_code(doc: dict, fail_on: str) -> int:
    if fail_on == "never":
        return 0
    if doc["summary"]["findings"] > 0:
        return 1
    if fail_on == "candidate" and doc["summary"]["candidates"] > 0:
        return 1
    s = doc["summary"]
    if s["hosts_checked"] and s["hosts_checked"] - s["unresolved"] == 0:
        # Nothing was decided: every host went unresolved. Exiting 0 here is the
        # false green in a CI job - the check "passed" because DNS was down, not
        # because the name was clean. 3 is its own code so a script can tell this
        # from a finding (1) and from a usage error (2).
        return 3
    return 0


def _seconds(text: str) -> float:
    """A timeout has to be a positive number of seconds.

    A negative one was accepted and every host came back unresolved, which reads as
    a measurement of the hosts rather than a typo in the flag.
    """
    value = float(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("a timeout has to be more than zero seconds")
    return value


def _workers(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("concurrency is a number of hosts checked at once, so at least 1")
    return value


def _count(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("a limit cannot be negative; 0 means every host")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dangle",
        description="Subdomain takeover checker that shows why it decided.",
        epilog="Every verdict carries its evidence. Findings need DNS and the provider's own word.",
    )
    parser.add_argument("--version", action="version", version="dangle %s" % __version__)
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p):
        p.add_argument("--json", action="store_true", help="print the JSON report instead of text")
        p.add_argument("--format", choices=["text", "json", "csv"], default="text", help="report format")
        p.add_argument("--out", help="write the report to this file instead of printing it; "
                                     "--print-report prints it as well")
        p.add_argument("--print-report", action="store_true", help="print the report as well as writing it")
        p.add_argument("--fingerprints", help="use this fingerprint file instead of the packaged one")
        p.add_argument("--timeout", type=_seconds, default=10.0, help="per-request timeout in seconds (default 10)")
        p.add_argument("--concurrency", type=_workers, default=8, help="hosts checked in parallel (default 8)")
        p.add_argument("--no-http", action="store_true", help="DNS only; do not send any HTTP request")
        p.add_argument("--discover", dest="discover", action="store_true", default=True,
                       help="on by default: for a host the fingerprint table did not confirm, measure the "
                            "provider's own unregistered-name page and decide from that instead of from the "
                            "table")
        p.add_argument("--no-discover", dest="discover", action="store_false",
                       help="table only; do not fetch the provider's unregistered-name page")
        p.add_argument("--show-candidates", action="store_true", help="show candidates with their evidence")
        p.add_argument("--show-clean", action="store_true",
                       help="show every decided host that is not a finding, with its reason")
        p.add_argument("--fail-on", choices=["dangling", "candidate", "never"], default="dangling",
                       help="what makes the exit code non-zero: a finding (1), a candidate (1), or "
                            "nothing (0). A run where no host could be decided exits 3 regardless, "
                            "unless --fail-on never says otherwise (default dangling)")
        p.add_argument("--verbose", action="store_true", help="print each host as it is checked")
        p.add_argument("--quiet", action="store_true", help="only the report, no progress notes")

    scan_p = sub.add_parser("scan", help="enumerate a domain from certificate transparency and check every subdomain",
                            description="Enumerate a domain's subdomains from certificate transparency, then check "
                                        "each one. --limit stops early; the report says how much of the list it "
                                        "covered.")
    scan_p.add_argument("domains", nargs="*", help="apex domains to scan")
    scan_p.add_argument("--from-file", action="append",
                        help="file of hostnames to check (repeatable); - reads standard input")
    scan_p.add_argument("--hosts", nargs="*", help="extra hostnames to check")
    scan_p.add_argument("--sources", nargs="*", default=["certspotter", "crt.sh"],
                        choices=["certspotter", "crt.sh"], help="certificate transparency sources")
    scan_p.add_argument("--enumerate-timeout", type=_seconds, default=60.0,
                        help="per-source timeout for the certificate lookup, in seconds (default 60)")
    scan_p.add_argument("--limit", type=_count, help="stop after this many hosts (for a quick look); 0 means every host")
    common(scan_p)
    scan_p.set_defaults(func=_scan)

    check_p = sub.add_parser("check", help="check explicit hostnames",
                             description="Check hostnames you already have. A pasted URL is read as its host, a "
                                         "name in its own script as its A-label, and what was dropped from an input "
                                         "is printed rather than assumed.")
    check_p.add_argument("hosts", nargs="*", help="hostnames to check")
    check_p.add_argument("--from-file", action="append",
                         help="file of hostnames to check, one per line (repeatable)")
    common(check_p)
    check_p.set_defaults(func=_check)

    explain_p = sub.add_parser("explain", help="one host, full evidence, JSON",
                               description="One host, every observation behind its verdict, as JSON. "
                                           "The same record the other commands print for it.")
    explain_p.add_argument("host", help="the hostname to explain")
    # explain prints JSON and always has, so --json changes nothing - but check, scan and probe all
    # take it, and a stranger who types the flag out of habit got a usage error instead of an
    # answer. Measured 2026-12-29 by running `dangle explain <host> --json`.
    explain_p.add_argument("--json", action="store_true",
                           help="accepted for consistency: explain prints JSON already")
    explain_p.add_argument("--fingerprints", help="use this fingerprint file instead of the packaged one")
    explain_p.add_argument("--timeout", type=_seconds, default=10.0, help="per-request timeout in seconds (default 10)")
    explain_p.add_argument("--no-http", action="store_true", help="DNS only; do not send any HTTP request")
    explain_p.add_argument("--discover", dest="discover", action="store_true", default=True,
                           help="on by default: also measure the provider's unregistered-name page")
    explain_p.add_argument("--no-discover", dest="discover", action="store_false",
                           help="table only; do not fetch the provider's unregistered-name page")
    explain_p.set_defaults(func=_explain)

    probe_p = sub.add_parser("probe", help="ask a provider what it says about a name, without a CNAME",
                             description="Ask the provider directly about a name in its own zone, with no CNAME "
                                         "needed: the question dangle's second observation asks, on its own.")
    probe_p.add_argument("hosts", nargs="*", help="provider hostnames, e.g. acme.herokuapp.com")
    # check and scan both read a file of hosts; probe did not, so a list of provider names could
    # only be probed one command line at a time - measured 2026-12-29 comparing the four commands'
    # options. hosts is nargs="*" so a file alone is a complete invocation.
    probe_p.add_argument("--from-file", action="append",
                         help="file of provider hostnames, one per line (repeatable)")
    common(probe_p)
    # probe asks about names the reader chose, so the reason each one came back with is the answer,
    # not a detail to ask for twice. --show-clean is on by default here and off everywhere else.
    probe_p.set_defaults(func=_probe, show_clean=True)

    fp_p = sub.add_parser("fingerprints", help="list the fingerprint database, or verify it against the providers",
                          description="List the provider fingerprints, or re-probe every provider and report what "
                                      "drifted. Verification asks the live provider, so it needs the network.")
    fp_p.add_argument("--verify", action="store_true", help="re-probe every provider and report drift")
    fp_p.add_argument("--only", nargs="*", help="verify only these entry ids (an unknown id is an error)")
    fp_p.add_argument("--json", action="store_true", help="print the JSON report instead of text")
    fp_p.add_argument("--fingerprints", help="use this fingerprint file instead of the packaged one")
    fp_p.add_argument("--timeout", type=_seconds, default=12.0, help="per-request timeout in seconds (default 12)")
    fp_p.add_argument("--concurrency", type=_workers, default=8, help="providers probed in parallel (default 8)")
    fp_p.set_defaults(func=_fingerprints)
    return parser


def main(argv=None) -> int:
    _stdout_utf8()
    parser = build_parser()
    args = parser.parse_args(argv)
    # --json is offered on every subcommand and was wired to nothing: the report
    # was emitted by args.format, so `dangle check host --json` printed text and a
    # script that parsed it got a traceback instead of a document. The flag now
    # means what its help says, and an explicit --format still wins.
    if getattr(args, "json", False) and getattr(args, "format", "text") == "text":
        args.format = "json"
    try:
        return args.func(args)
    except (FileNotFoundError, IsADirectoryError, PermissionError, NotADirectoryError) as exc:
        # A mistyped path is the user's typo, not a crash: a stack trace tells them
        # nothing they can act on and reads as the tool breaking under them.
        print("cannot read %s: %s" % (exc.filename or "that file", exc.strerror or exc),
              file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        # A stack trace is not what Ctrl-C means. Say the run stopped and use the
        # exit code a shell expects, so a wrapper script can tell interrupted from
        # failed.
        print("interrupted: the run stopped before it finished", file=sys.stderr)
        return 130
    except ValueError as exc:
        # A fingerprint file that is not JSON lands here; so does a malformed one.
        if args.fingerprints and getattr(args, "fingerprints", None):
            print("cannot use %s: %s" % (args.fingerprints, exc), file=sys.stderr)
            return 2
        raise


if __name__ == "__main__":
    sys.exit(main())
