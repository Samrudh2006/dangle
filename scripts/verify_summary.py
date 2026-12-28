#!/usr/bin/env python3
"""Print the nightly fingerprint verification as Markdown, for the run summary.

A job that only exits 1 into a CI run nobody opens is a schedule that reports to nobody. This turns
bench/data/fingerprints-verify.json - or the file the nightly job writes - into the three lines a
person reads on the run page, with every entry that is not a match named and its reason.

    python3 scripts/verify_summary.py fingerprint-verify.json
"""
from __future__ import annotations

import json
import sys


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: verify_summary.py <verify.json>", file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8") as fh:
        doc = json.load(fh)
    s = doc.get("summary") or {}
    print("## Fingerprint verification")
    print("")
    print("%d entries: %d matched, %d drifted, %d unreachable, %d unprobeable"
          % (s.get("entries", 0), s.get("matched", 0), s.get("drifted", 0), s.get("unreachable", 0),
             s.get("unprobeable", 0)))
    for row in doc.get("results") or []:
        if row.get("result") == "match":
            continue
        detail = row.get("detail") or {}
        why = detail.get("why") or detail.get("error") or "see the artifact"
        print("- `%s` %s: %s" % (row.get("id"), row.get("result"), why))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
