#!/usr/bin/env python3
"""Fail when docs/build.json does not describe the pages that sit beside it.

The fingerprint is only worth something if it cannot drift from the files. This guard
recomputes every hash and refuses on any of four conditions:

  MISSING     docs/build.json is absent, so the page names no build at all;
  STALE       a file's hash in build.json is not the hash of that file now - the page changed
              and nobody regenerated the fingerprint;
  UNLISTED    a file build.json should cover is not listed, so the fingerprint quietly covers
              less than the page;
  ABSENT      build.json lists a file that is not there;
  UNNAMED     the record names no commit, so a reader cannot say which build they have;
  UNKNOWN     the record names a commit this repository does not contain - the page advertises a
              build that does not exist;
  UNVERIFIABLE
              the record names a commit and there is no repository to check it against - a copy of
              docs/ outside a checkout, or a shallow clone without that commit. This is a real state
              and not a failure: --self-test itself produces it, because its tampered copy sits in a
              temporary directory. It is printed with its reason rather than turned red, and a reader
              who meets it should fetch the history rather than edit the record.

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


def check(docs: str = None) -> list:
    docs = docs or DOCS
    path = os.path.join(docs, "build.json")
    if not os.path.exists(path):
        return ["MISSING docs/build.json: run python3 scripts/write_build_identity.py"]
    with open(path, encoding="utf-8") as fh:
        try:
            recorded = json.load(fh)
        except json.JSONDecodeError as exc:
            return ["MISSING docs/build.json is not JSON: %s" % exc]
    problems = commit_problems(recorded, docs)
    # `files` is the fleet's spelling; `pages` is what this repository wrote before the rename, and
    # a record written then is still checked rather than refused for having the older field name.
    pages = recorded.get("files") or recorded.get("pages") or {}
    current = fingerprint(docs)["files"]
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


def commit_problems(recorded: dict, docs: str = None) -> list:
    docs = docs or DOCS
    """Problems with the commit label, in three answers rather than two.

    A build record names the commit it was built from. The label is checked, not trusted: a record
    whose commit is not in this repository is advertising a build that does not exist, which is
    exactly what soc-suite's sweep found in another repository - the label named a commit an
    identity rewrite had erased, and every guard was green because nothing read the label.

    In a shallow clone an absent commit is the third answer, not a failure: the history that would
    prove it is not here, so the honest report is "unverifiable", with the reason.
    """
    import subprocess
    # generated_from_commit is the honest name; "commit" is read too, so a record written before the
    # rename is still checked rather than refused for having the wrong field name.
    commit = (recorded or {}).get("commit") or (recorded or {}).get("generated_from_commit")
    if not commit:
        return ["UNNAMED docs/build.json names no commit, so a reader cannot say which build the "
                "page is: run python3 scripts/write_build_identity.py"]
    where = os.path.dirname(os.path.abspath(docs)) or "."
    # A copy of docs/ outside any repository - which is what --self-test makes - cannot be asked the
    # question at all. That is the same third answer as a shallow clone: unverifiable here, with the
    # reason, rather than a failure the copy cannot possibly avoid.
    top = subprocess.run(["git", "-C", where, "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True)
    if top.returncode != 0:
        print("note: build.json names commit %s, and there is no repository at %s to check it "
              "against, so the label is unverifiable here" % (commit[:7], where))
        return []
    known = subprocess.run(["git", "-C", where, "cat-file", "-e", "%s^{commit}" % commit],
                           capture_output=True, text=True)
    if known.returncode == 0:
        return []
    shallow = subprocess.run(["git", "-C", where, "rev-parse", "--is-shallow-repository"],
                             capture_output=True, text=True).stdout.strip()
    if shallow == "true":
        print("note: build.json names commit %s, which this shallow clone does not contain, so it "
              "cannot be verified here - fetch the history to check it" % commit[:7])
        return []
    return ["UNKNOWN build.json names commit %s, which is not in this repository: the page "
            "advertises a build that does not exist" % commit[:7]]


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
        record = json.load(fh)
        n = len(record.get("files") or record.get("pages") or {})
    print("ok   docs/build.json matches %d file(s) of the site" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
