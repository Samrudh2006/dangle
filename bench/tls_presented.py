#!/usr/bin/env python3
"""What the certificate says, for the rows whose TLS check failed.

The tool refuses to read a page through a certificate that does not verify, so 48 rows stay
undecidable. That refusal is right, and it leaves a question the page cannot answer: does the
provider hold a certificate for the name at all?

A certificate is not the page. The handshake happens before any content is trusted, and the
certificate the provider presents is a fact about the provider's configuration: if its names do not
include the host, the provider is not configured for that name, whatever the page would have said.
This measures that fact and nothing beyond it - the verdicts do not change, and the page keeps
refusing to read through a chain it cannot verify.

    python3 bench/tls_presented.py --workers 8
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import ssl
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
OUT = os.path.join(ROOT, "bench", "data", "tls-presented.json")
TIMEOUT = 15.0


def tlvs(data: bytes):
    """Every top-level element of a DER blob, as (tag, value)."""
    out, i = [], 0
    while i + 1 < len(data):
        tag = data[i]
        i += 1
        length = data[i]
        i += 1
        if length & 0x80:
            n = length & 0x7F
            if n == 0 or i + n > len(data):
                break
            length = int.from_bytes(data[i:i + n], "big")
            i += n
        if i + length > len(data):
            break
        out.append((tag, data[i:i + length]))
        i += length
    return out


def names_in(der: bytes, oid: bytes):
    """The strings a Name carries for one attribute OID, found by walking its DER."""
    found, start = [], 0
    while True:
        at = der.find(oid, start)
        if at < 0:
            return found
        start = at + len(oid)
        for tag, value in tlvs(der[start:start + 300]):
            if tag in (0x0C, 0x13, 0x16):
                found.append(value.decode("utf-8", "replace"))
                break
            if tag not in (0x1E,):
                break


def sans_in(der: bytes):
    """The dNSNames in the subjectAltName extension, if the certificate has one."""
    oid = b"\x06\x03\x55\x1d\x11"  # 2.5.29.17
    at = der.find(oid)
    if at < 0:
        return None
    tail = der[at + len(oid):at + len(oid) + 8 + 4000]
    octets = [v for tag, v in tlvs(tail) if tag == 0x04]
    if not octets:
        return None
    names = []
    for tag, value in tlvs(octets[0]):
        if tag != 0x30:  # the GeneralNames SEQUENCE
            continue
        for gtag, gvalue in tlvs(value):
            if gtag == 0x82:  # [2] dNSName
                names.append(gvalue.decode("ascii", "replace").lower())
    return names


def names_the_host(host: str, sans):
    """Does a certificate name cover this host, with one-label wildcards?"""
    host = host.lower().rstrip(".")
    for name in sans or []:
        if name == host:
            return True
        if name.startswith("*."):
            rest = name[1:]
            # The leading dot in rest already carries the label boundary, so a name with one
            # wildcard label has the same dot count as rest. Counting one more accepts
            # two-label hosts, which the standard library's check rejects.
            if host.endswith(rest) and host.count(".") == rest.count("."):
                return True
    return False


def verify_message(host: str):
    """The exact reason a normal, verifying handshake refuses this name."""
    ctx = ssl.create_default_context()
    try:
        with socket.create_connection((host, 443), timeout=TIMEOUT) as sock:
            with ctx.wrap_socket(sock, server_hostname=host):
                return None, None
    except ssl.SSLCertVerificationError as exc:
        return getattr(exc, "verify_message", None) or str(exc), getattr(exc, "verify_code", None)
    except Exception as exc:
        return "%s: %s" % (type(exc).__name__, exc), None


def presented(host: str):
    """The certificate the provider presents, read without trusting anything in it."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection((host, 443), timeout=TIMEOUT) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as tls:
            der = tls.getpeercert(binary_form=True)
            version = tls.version()
    if not der:
        return {"certificate": None, "tls_version": version}
    parts = tlvs(der)
    tbs = tlvs(parts[0][1])[0][1] if parts else b""
    fields = tlvs(tbs)
    if fields and fields[0][0] == 0xA0:  # explicit version
        fields = fields[1:]
    # issuer, validity and subject are three SEQUENCEs in that order; validity is the one whose
    # children are two times, so it is the anchor rather than a guess at an index.
    issuer, subject, not_after = b"", b"", None
    for index, (tag, value) in enumerate(fields):
        if tag != 0x30:
            continue
        times = [v.decode("ascii", "replace") for t2, v in tlvs(value) if t2 in (0x17, 0x18)]
        if len(times) == 2:
            not_after = times[1]
            issuer = fields[index - 1][1] if index >= 1 and fields[index - 1][0] == 0x30 else b""
            subject = fields[index + 1][1] if index + 1 < len(fields) and fields[index + 1][0] == 0x30 else b""
            break
    sans = sans_in(der)
    return {
        "certificate": {
            "subject_cn": (names_in(subject, b"\x06\x03\x55\x04\x03") or [None])[0],
            "subject_o": (names_in(subject, b"\x06\x03\x55\x04\x0a") or [None])[0],
            "issuer_cn": (names_in(issuer, b"\x06\x03\x55\x04\x03") or [None])[0],
            "not_after": not_after,
            "dns_names": sans,
            "dns_name_count": None if sans is None else len(sans),
            "bytes": len(der),
        },
        "tls_version": version,
    }


def measure(host: str):
    row = {"host": host}
    try:
        row.update(presented(host))
    except Exception as exc:
        row["error"] = "%s: %s" % (type(exc).__name__, exc)
        return row
    message, code = verify_message(host)
    row["verify_message"] = message
    row["verify_code"] = code
    cert = row.get("certificate")
    if cert:
        row["host_named_by_the_certificate"] = names_the_host(host, cert.get("dns_names"))
    else:
        row["host_named_by_the_certificate"] = None
    return row


def classify(row):
    """One label per row, so a reader can see whether 48 failures are one thing."""
    if row.get("error"):
        return "the provider did not complete a handshake"
    if not row.get("certificate"):
        return "the provider presented no certificate"
    message = (row.get("verify_message") or "").lower()
    if row.get("verify_message") is None:
        return "the chain verifies in this pass; the obstacle is something else"
    if row.get("host_named_by_the_certificate") is False:
        return "the certificate does not name the host"
    if "expired" in message:
        return "the certificate names the host but has expired"
    if "self-signed" in message or "self signed" in message:
        return "the certificate names the host but is self-signed"
    if "unable to get local issuer" in message or "unable to get issuer" in message:
        return "the certificate names the host but its chain does not reach a root"
    if row.get("host_named_by_the_certificate"):
        return "the certificate names the host and the chain still failed"
    return "unclassified"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    scan = json.load(open(os.path.join(ROOT, "bench", "data", "field-cnames.json")))["scan"]["rows"]
    targets = [r for r in scan if r.get("verdict") == "unverifiable"]
    if args.limit:
        targets = targets[:args.limit]
    started = time.time()
    rows = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for row in pool.map(measure, [r["host"] for r in targets]):
            rows.append(row)
    by_host = {r["host"]: r for r in targets}
    groups, providers = {}, {}
    for row in rows:
        label = classify(row)
        groups.setdefault(label, []).append(row["host"])
        provider = (by_host.get(row["host"]) or {}).get("provider") or "unknown"
        providers.setdefault(label, {}).setdefault(provider, 0)
        providers[label][provider] += 1
    not_named = [r for r in rows if r.get("host_named_by_the_certificate") is False]
    presented = {}
    for row in not_named:
        cn = ((row.get("certificate") or {}).get("subject_cn") or "(no common name)")
        presented[cn] = presented.get(cn, 0) + 1
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "does the provider hold a certificate that names the host, for the rows whose TLS check failed",
        "note": ("the handshake is read without trusting it: the verdicts do not change, and the tool "
                 "still refuses to read a page through a chain it cannot verify. A certificate that "
                 "does not name the host says the provider is not configured for that name; it does "
                 "not by itself say the name can be claimed."),
        "rows": len(rows),
        "elapsed_s": round(time.time() - started, 1),
        "presented_names": dict(sorted(presented.items(), key=lambda kv: -kv[1])),
        "verifies_in_this_pass": len(groups.get(
            "the chain verifies in this pass; the obstacle is something else", [])),
        "no_handshake": len(groups.get("the provider did not complete a handshake", [])),
        "groups": {k: {"count": len(v), "examples": v[:3], "providers": providers.get(k, {})}
                   for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1]))},
        "hosts": {r["host"]: {k: v for k, v in r.items() if k != "host"} for r in rows},
    }
    atomic_io.write_json(args.out, doc, indent=1, sort_keys=True)
    for label, group in sorted(doc["groups"].items(), key=lambda kv: -kv[1]["count"]):
        print("%4d  %s  %s" % (group["count"], label, group["providers"]))
    print("%d rows in %.1fs -> %s" % (len(rows), doc["elapsed_s"], os.path.relpath(args.out, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
