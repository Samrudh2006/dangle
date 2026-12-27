"""Find the subdomains to check, from certificate transparency.

Two free sources, no API key, no paid tier:

  crt.sh        the public CT log search; slow, occasionally returns 5xx, so it
                is retried with backoff and a 502 is reported, never swallowed
  certspotter   the free CT API, used as the second source and as the fallback

Both are asked for the apex and its subdomains. Neither is asked to brute force
anything: dangle does not guess labels against a target's nameservers, so a scan
only ever looks at names that were published in a certificate.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.parse
import urllib.request

UA = "dangle/1.0 (+https://github.com/Samrudh2006/dangle)"


def _get(url: str, timeout: float, tries: int = 3) -> tuple:
    """GET with backoff, bounded by `timeout` in total. Returns (payload, status, error).

    `timeout` used to be per attempt, so three tries against a source that was
    timing out cost 3 x timeout plus 2+4 s of backoff: a caller asking for 8 s got
    32.9 s, measured on github.io, and one zone could take a third of a scan. The
    budget is the deadline now, and the retries fit inside it or do not happen.
    """
    last = None
    deadline = time.time() + max(timeout, 0.0)
    for attempt in range(tries):
        remaining = deadline - time.time()
        if remaining <= 0.5:
            break
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=remaining) as resp:
                return json.loads(resp.read().decode("utf-8", "replace")), resp.status, None
        except urllib.error.HTTPError as exc:
            last = "http_%s" % exc.code
            if exc.code in (429, 500, 502, 503, 504):
                time.sleep(min(2 * (attempt + 1), max(deadline - time.time(), 0)))
                continue
            return None, exc.code, last
        except Exception as exc:
            last = "%s: %s" % (type(exc).__name__, exc)
            time.sleep(min(2 * (attempt + 1), max(deadline - time.time(), 0)))
    return None, None, last or "timeout_budget_exhausted"


def from_crtsh(domain: str, timeout: float = 60.0) -> dict:
    url = "https://crt.sh/?%s" % urllib.parse.urlencode({"q": "%." + domain, "output": "json"})
    payload, status, error = _get(url, timeout)
    if payload is None:
        return {"source": "crt.sh", "ok": False, "status": status, "error": error, "names": []}
    names = set()
    for cert in payload:
        for name in (cert.get("name_value") or "").split("\n"):
            name = name.strip().lower().rstrip(".")
            if name.startswith("*."):
                name = name[2:]
            if name and (name == domain or name.endswith("." + domain)) and "*" not in name:
                names.add(name)
    return {"source": "crt.sh", "ok": True, "status": status, "error": None, "names": sorted(names)}


CERTSPOTTER_PAGES = 6   # 100 issuances a page; the cap keeps one domain bounded
def from_certspotter(domain: str, timeout: float = 30.0) -> dict:
    """Every page certspotter will give us, not just the first.

    One page is 100 issuances, and a single page under-reports badly: for
    huntington.com it returned 314 names while six pages returned 648. The source
    also answers when crt.sh is down, which is when the coverage matters most.
    """
    names = set()
    after = None
    status = None
    error = None
    deadline = time.time() + max(timeout, 0.0)
    pages = 0
    while pages < CERTSPOTTER_PAGES:
        remaining = deadline - time.time()
        if remaining <= 0.5:
            break
        query = {"domain": domain, "include_subdomains": "true", "expand": "dns_names"}
        if after:
            query["after"] = after
        url = "https://api.certspotter.com/v1/issuances?%s" % urllib.parse.urlencode(query)
        payload, status, error = _get(url, remaining)
        pages += 1
        if payload is None:
            if pages == 1:
                return {"source": "certspotter", "ok": False, "status": status, "error": error, "names": []}
            break
        for issuance in payload:
            for name in issuance.get("dns_names", []) or []:
                name = name.strip().lower().rstrip(".")
                if name.startswith("*."):
                    name = name[2:]
                if name and (name == domain or name.endswith("." + domain)) and "*" not in name:
                    names.add(name)
        if len(payload) < 100:
            break
        after = payload[-1].get("id")
        if not after:
            break
    return {"source": "certspotter", "ok": True, "status": status, "error": error,
            "names": sorted(names), "pages": pages}


SOURCES = {"crt.sh": from_crtsh, "certspotter": from_certspotter}


def enumerate_domain(domain: str, sources: tuple = ("crt.sh", "certspotter"), timeout: float = 60.0) -> dict:
    """Union of the sources that answered, with each source's own result kept."""
    domain = domain.strip().lower().rstrip(".")
    names, reports = set(), []
    per_source = {}
    todo = []
    for name in sources:
        fn = SOURCES.get(name)
        if fn is None:
            reports.append({"source": name, "ok": False, "error": "unknown_source", "names": []})
            continue
        todo.append((name, fn))
    # The sources were asked one after another, so a scan paid the sum: a crt.sh that
    # times out after 45 s was followed by certspotter's pages, and the enumeration took
    # 52.1 s on huntington.com when one source alone answered. Asked together, the wall
    # time is the slowest source rather than the sum, and neither source sees more
    # requests than before - the same two calls, at the same time.
    def timed(item):
        started = time.time()
        report = item[1](domain, timeout)
        report["seconds"] = round(time.time() - started, 1)
        return report

    if todo:
        with ThreadPoolExecutor(max_workers=len(todo)) as pool:
            answers = list(pool.map(timed, todo))
    else:
        answers = []
    for report in answers:
        per_source[report["source"]] = set(report["names"])
        reports.append({"source": report["source"], "ok": report["ok"], "status": report.get("status"),
                        "error": report.get("error"), "count": len(report["names"]),
                        # How long that source took, beside the seconds the whole
                        # enumeration took: with the sources concurrent the wall time is
                        # the slowest of these, and a source that refuses fast is visible
                        # as the cheap one it is.
                        "seconds": report.get("seconds")})
        names.update(report["names"])
    # What each source actually contributed. A count says how much a source returned;
    # unique says how much of it nothing else returned, which is the number that decides
    # whether a source is worth its requests - and the number a fallback argument needs.
    for report in reports:
        mine = per_source.get(report["source"], set())
        others = set()
        for other, their in per_source.items():
            if other != report["source"]:
                others |= their
        report["unique"] = len(mine - others)
        report["shared"] = len(mine & others)
    return {"domain": domain, "sources": reports, "hosts": sorted(names)}
