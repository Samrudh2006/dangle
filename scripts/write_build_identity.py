#!/usr/bin/env python3
"""Write the page's own build identity: a content fingerprint of the files it is made of.

GitHub Pages serves this repository straight from the branch's docs/ folder - there is no
deploy job between the commit and the site, so nothing can stamp a commit sha into the page
at deploy time. What the served page can carry instead is a fingerprint of itself: a checker
fetches docs/build.json, hashes the pages it just downloaded and compares. That identifies
the build from the served files alone, with no repository access, and a stale or half-applied
deploy shows up as a mismatch instead of an argument about which build was measured.

    python3 scripts/write_build_identity.py           # rewrite docs/build.json
    python3 scripts/check_build_identity.py           # verify it still matches

build.json hashes the pages and the stylesheet beside it, never itself: a file that hashed
itself could not be written.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys

import atomic_io  # noqa: E402  (scripts/ on sys.path)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")

# The files a reader actually receives, in the order the pages load them. Images are left out
# on purpose: they are content the pages point at, not the page, and a capture can be
# regenerated without the page changing.
FILES = ("index.html", "facts.html", "console.html", "theme.css", "fonts/fonts.css")


def digest(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def fingerprint(docs: str = DOCS) -> dict:
    pages = {}
    for name in FILES:
        path = os.path.join(docs, name)
        if os.path.exists(path):
            pages[name] = digest(path)
    return {"schema": 1, "note": NOTE, "pages": pages}


NOTE = ("The sha256 of each file this site is made of, so a checker can name the build it "
        "measured without access to the repository: fetch build.json, hash the page you got, "
        "compare. generated_from_commit is the commit whose tree these pages were generated from - "
        "always the parent of the commit that carries this file, because the record is written "
        "before that commit exists. This file does not hash itself.")


def head_commit(root: str = ROOT) -> str:
    """The commit the site is being built from, or "" when there is no repository to ask.

    The fingerprint answers "did the page change". It does not answer "which build is this", and a
    reader holding a served page needs both: soc-suite's sweep found a repository whose build record
    carried a commit label that an identity rewrite had erased, so the page advertised a build that
    does not exist while every guard was green. A label nothing checks is worse than no label.
    """
    import subprocess
    result = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True,
                            text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def main() -> int:
    data = fingerprint()
    commit = head_commit()
    if commit:
        # Named for what it is. The record is written before the commit that will carry it exists, so
        # this is always the parent: the tree the pages were generated from. Calling the field
        # "commit" implied the commit a reader is looking at, which is one ahead of the truth.
        data["generated_from_commit"] = commit
        data["generated_from_commit_short"] = commit[:7]
    out = os.path.join(DOCS, "build.json")
    atomic_io.write_json(out, data, sort_keys=True)
    print("wrote docs/build.json: %d file(s) hashed, commit %s"
          % (len(data["pages"]), data.get("generated_from_commit_short", "(no repository)")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
