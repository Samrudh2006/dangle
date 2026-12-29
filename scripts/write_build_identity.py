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
        "compare. This file does not hash itself.")


def main() -> int:
    data = fingerprint()
    out = os.path.join(DOCS, "build.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print("wrote docs/build.json: %d file(s) hashed" % len(data["pages"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
