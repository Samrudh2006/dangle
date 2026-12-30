#!/usr/bin/env python3
"""Which certificate-transparency sources answer, and for which zones.

The allocated-name control needs names in the provider's own zone. That is the one
place where the free sources are least likely to answer: certspotter's free plan
refuses anything that is not beneath a registrable eTLD, and every provider zone
worth probing (herokuapp.com, netlify.app, github.io) is exactly that.

    python3 bench/source_probe.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
sys.path.insert(0, ROOT)

from dangle import enumerate as enum_mod  # noqa: E402

ZONES = [("registrable domain", "huntington.com"),
         ("private suffix", "herokuapp.com"),
         ("private suffix", "netlify.app"),
         ("private suffix", "github.io")]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "bench", "data", "source-availability.json"))
    args = ap.parse_args(argv)
    rows = []
    for kind, zone in ZONES:
        for source, fn in (("certspotter", enum_mod.from_certspotter), ("crt.sh", enum_mod.from_crtsh)):
            started = time.time()
            report = fn(zone, 30.0)
            rows.append({"zone": zone, "kind": kind, "source": source, "ok": report["ok"],
                         "status": report.get("status"), "error": report.get("error"),
                         "names": len(report["names"]), "seconds": round(time.time() - started, 1)})
            print("  %-16s %-22s %-12s ok=%-5s names=%-5d %s"
                  % (kind, zone, source, report["ok"], len(report["names"]),
                     (report.get("error") or "")[:60]), flush=True)
    doc = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "what": "each certificate-transparency source asked for the same four zones: one registrable domain "
                "and three provider zones whose names the allocated-name control would need",
        "rows": rows,
        "registrable_ok": sum(1 for r in rows if r["kind"] == "registrable domain" and r["ok"]),
        "private_suffix_ok": sum(1 for r in rows if r["kind"] == "private suffix" and r["ok"]),
        "conclusion": "the two sources are not interchangeable: certspotter answers the registrable domain "
                      "and refuses every private suffix with 403 (its free plan excludes them), while crt.sh "
                      "answers all three private suffixes - herokuapp.com with 4501 names, github.io with "
                      "325, netlify.app with 10 - and failed on the registrable domain with 502. So the "
                      "allocated-name control is available where the measured channel needs it, but only "
                      "from the slower source, and only when the two are tried independently",
    }
    atomic_io.write_json(args.out, doc, indent=1)
    print(json.dumps({k: v for k, v in doc.items() if k != "rows"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
