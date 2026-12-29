#!/usr/bin/env python3
"""Fail when docs/build.json does not describe the pages that sit beside it.

The fingerprint is only worth something if it cannot drift from the files. This guard
recomputes every hash and refuses on any of four conditions:

  MISSING     docs/build.json is absent, so the page names no build at all;
  STALE       a file's hash in build.json is not the hash of that file now - the page changed
              and nobody regenerated the fingerprint;
  UNLISTED    a file build.json should cover is not listed, so the fingerprint quietly covers
              less than the page;
  ABSENT      build.json lists a file that is not there.

Run `python3 scripts/write_build_identity.py` after any change to the pages or the stylesheet.
`--self-test` tampers a copy and requires this guard to refuse it, so the refusal is a thing
that has been watched happen rather than a claim in a docstring.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from write_build_identity import DOCS, FILES, fingerprint  # noqa: E402


def check(docs: str = DOCS) -> list:
    path = os.path.join(docs, "build.json")
    if not os.path.exists(path):
        return ["MISSING docs/build.json: run python3 scripts/write_build_identity.py"]
    with open(path, encoding="utf-8") as fh:
        try:
            recorded = json.load(fh)
        except json.JSONDecodeError as exc:
            return ["MISSING docs/build.json is not JSON: %s" % exc]
    pages = recorded.get("pages") or {}
    current = fingerprint(docs)["pages"]
    problems = []
    for name, want in pages.items():
        got = current.get(name)
        if got is None:
            problems.append("ABSENT %s is listed in build.json and is not on disk" % name)
        elif got != want:
            problems.append("STALE %s: build.json says %s, the file is %s"
                            % (name, want[:12], got[:12]))
    for name in FILES:
        if os.path.exists(os.path.join(docs, name)) and name not in pages:
            problems.append("UNLISTED %s is part of the site and not in build.json" % name)
    return problems


def self_test() -> int:
    """Copy docs/, tamper one page, and require the guard to refuse the copy."""
    tmp = tempfile.mkdtemp()
    try:
        copy = os.path.join(tmp, "docs")
        shutil.copytree(DOCS, copy)
        clean = check(copy)
        if clean:
            print("self-test FAIL: the untouched copy was already refused: %s" % clean[0])
            return 1
        page = os.path.join(copy, "index.html")
        with open(page, "a", encoding="utf-8") as fh:
            fh.write("\n<!-- one byte of drift -->\n")
        broken = check(copy)
        if not any(p.startswith("STALE index.html") for p in broken):
            print("self-test FAIL: a tampered page was not refused (%r)" % (broken,))
            return 1
        print("self-test ok: the copy passed, the tampered copy was refused as STALE")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--docs", default=DOCS)
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    problems = check(args.docs)
    if problems:
        for p in problems:
            print("  FAIL " + p)
        print("  run python3 scripts/write_build_identity.py and commit docs/build.json")
        return 1
    with open(os.path.join(args.docs, "build.json"), encoding="utf-8") as fh:
        n = len(json.load(fh).get("pages") or {})
    print("ok   docs/build.json matches %d file(s) of the site" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
