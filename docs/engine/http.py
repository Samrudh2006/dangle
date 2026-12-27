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
                "x-cache", "location", "cf-ray", "x-vercel-id", "x-nf-request-id")


def fetch(url: str, timeout: float = 10.0, context=None) -> dict:
    ctx = context or ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    _REQUESTS["count"] += 1
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw = resp.read(BODY_CAP)
            return _result(url, resp.status, resp.geturl(), resp.headers, raw, started, None, None)
    except urllib.error.HTTPError as exc:
        raw = exc.read(BODY_CAP)
        return _result(url, exc.code, exc.geturl(), exc.headers, raw, started, None, None)
    except ssl.SSLCertVerificationError as exc:
        return {"url": url, "status": None, "final_url": None, "headers": {}, "body": "",
                "body_sha256": None, "body_bytes": 0, "elapsed_ms": _ms(started),
                "error": "tls: %s" % exc, "error_class": "tls"}
    except Exception as exc:  # DNS failure, timeout, connection reset
        return {"url": url, "status": None, "final_url": None, "headers": {}, "body": "",
                "body_sha256": None, "body_bytes": 0, "elapsed_ms": _ms(started),
                "error": "%s: %s" % (type(exc).__name__, exc), "error_class": "transport"}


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
