"""One GET, recorded properly.

dangle never writes to a target: no PUT, no POST, no bucket creation, no app
registration. The only request it makes to a candidate host is a single GET, the
same one a browser makes when someone visits the subdomain. What comes back is
the second half of the verdict, so the response is stored whole (status, final
URL, selected headers, body hash and the body itself up to a cap).
"""
from __future__ import annotations

import hashlib
import ssl
import time
import urllib.error
import urllib.request

UA = "dangle/1.0 (+https://github.com/Samrudh2006/dangle)"

# How many HTTP requests this process has made, so a default that spends requests
# can be justified with a number instead of a feeling.
_REQUESTS = {"count": 0}


def request_count() -> int:
    return _REQUESTS["count"]


def reset_request_count() -> None:
    _REQUESTS["count"] = 0
BODY_CAP = 300_000
KEEP_HEADERS = ("content-type", "server", "x-powered-by", "via", "x-served-by",
                "x-cache", "location", "cf-ray", "x-vercel-id", "x-nf-request-id",
                # A 401 with no challenge is less than the truth: the header is how
                # the response says what it wants.
                "www-authenticate", "proxy-authenticate")

# The host under test is untrusted by definition, and it supplies the URL. A 302
# from it must not be able to point this tool at something the tool can reach and
# the person cannot: cloud metadata, loopback, a private network. Blocking on the
# resolved address matters more than blocking on the name, because a public name
# can resolve to 169.254.169.254 and a name check would pass it.
MAX_REDIRECTS = 5
METADATA_ADDRESSES = {"169.254.169.254", "169.254.170.2", "100.100.100.200", "fd00:ec2::254"}


class RedirectRefused(Exception):
    def __init__(self, status, location, reason):
        super().__init__(reason)
        self.status = status
        self.location = location
        self.reason = reason


def _blocked_ip(text: str):
    """Why this address must not be fetched, or None."""
    import ipaddress
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return None
    if text in METADATA_ADDRESSES:
        return "metadata address"
    if ip.is_loopback:
        return "loopback address"
    if ip.is_link_local:
        return "link-local address"
    if ip.is_private:
        return "private address"
    if ip.is_reserved or ip.is_multicast or ip.is_unspecified:
        return "reserved address"
    if ip.version == 4 and ip in ipaddress.ip_network("100.64.0.0/10"):
        return "carrier-grade NAT address"
    return None


def resolve_addresses(host: str):
    import socket
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError as exc:
        return [], "resolution failed: %s" % exc
    return sorted({info[4][0] for info in infos}), None


def redirect_allowed(origin_host: str, newurl: str):
    """(allowed, reason). A hop is allowed only if it stays on the original host
    and every address that host resolves to is a public unicast address."""
    from urllib.parse import urlsplit
    parts = urlsplit(newurl)
    if parts.scheme not in ("http", "https"):
        return False, "scheme %r is not http or https" % parts.scheme
    host = (parts.hostname or "").lower()
    if not host:
        return False, "no host in the redirect target"
    if host != origin_host.lower():
        return False, "host changed to %s (the original is %s)" % (host, origin_host)
    addresses, error = resolve_addresses(host)
    if error:
        return False, error
    for address in addresses:
        why = _blocked_ip(address)
        if why:
            return False, "%s resolves to %s (%s)" % (host, address, why)
    return True, None


class _PolicyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only when redirect_allowed says so, and records every hop."""

    def __init__(self, origin_host: str):
        self.origin_host = origin_host
        self.chain = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        allowed, reason = redirect_allowed(self.origin_host, newurl)
        self.chain.append({"status": code, "location": newurl, "allowed": allowed,
                           "reason": reason})
        if not allowed:
            raise RedirectRefused(code, newurl, reason)
        if len(self.chain) > MAX_REDIRECTS:
            raise RedirectRefused(code, newurl, "more than %d redirects" % MAX_REDIRECTS)
        # Each hop is a request to somebody's infrastructure, so each hop counts.
        _REQUESTS["count"] += 1
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, timeout: float = 10.0, context=None) -> dict:
    from urllib.parse import urlsplit
    ctx = context or ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    handler = _PolicyRedirectHandler((urlsplit(url).hostname or "").lower())
    opener = urllib.request.build_opener(handler, urllib.request.HTTPSHandler(context=ctx))
    _REQUESTS["count"] += 1
    started = time.time()
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(BODY_CAP)
            out = _result(url, resp.status, resp.geturl(), resp.headers, raw, started, None, None)
            out["redirects"] = handler.chain
            return out
    except RedirectRefused as exc:
        out = {"url": url, "status": exc.status, "final_url": exc.location, "headers": {},
               "body": "", "body_sha256": None, "body_bytes": 0, "elapsed_ms": _ms(started),
               "error": "redirect_refused: %s" % exc.reason, "error_class": "redirect",
               "redirects": handler.chain}
        return out
    except urllib.error.HTTPError as exc:
        raw = exc.read(BODY_CAP)
        out = _result(url, exc.code, exc.geturl(), exc.headers, raw, started, None, None)
        out["redirects"] = handler.chain
        return out
    except ssl.SSLCertVerificationError as exc:
        return {"url": url, "status": None, "final_url": None, "headers": {}, "body": "",
                "body_sha256": None, "body_bytes": 0, "elapsed_ms": _ms(started),
                "error": "tls: %s" % exc, "error_class": "tls", "redirects": handler.chain}
    except Exception as exc:  # DNS failure, timeout, connection reset
        return {"url": url, "status": None, "final_url": None, "headers": {}, "body": "",
                "body_sha256": None, "body_bytes": 0, "elapsed_ms": _ms(started),
                "error": "%s: %s" % (type(exc).__name__, exc), "error_class": "transport",
                "redirects": handler.chain}


def _ms(started: float) -> int:
    return int((time.time() - started) * 1000)


def _result(url, status, final_url, headers, raw, started, _a, _b) -> dict:
    body = raw.decode("utf-8", "replace")
    return {
        "url": url,
        "status": status,
        "final_url": final_url,
        "headers": {k.lower(): v for k, v in headers.items() if k.lower() in KEEP_HEADERS},
        "body": body,
        "body_sha256": hashlib.sha256(raw).hexdigest(),
        "body_bytes": len(raw),
        "elapsed_ms": _ms(started),
        "error": None,
        "error_class": None,
        "redirects": [],
    }


def fetch_site(host: str, timeout: float = 10.0) -> dict:
    """GET the host over https, then http if https could not be used at all.

    Both attempts are kept. A TLS hostname mismatch is evidence in its own right
    (the provider does not hold a certificate for that name any more), so it is
    recorded rather than thrown away, and it is not treated as proof of anything
    on its own.
    """
    attempts = []
    first = fetch("https://%s/" % host, timeout)
    attempts.append(first)
    if first["status"] is not None:
        return {"attempts": attempts, "chosen": first, "tls_error": None}
    second = fetch("http://%s/" % host, timeout)
    attempts.append(second)
    tls_error = first["error"] if first.get("error_class") == "tls" else None
    return {"attempts": attempts, "chosen": second, "tls_error": tls_error}
