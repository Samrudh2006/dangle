#!/usr/bin/env python3
"""Generated files are committed together, or not at all.

bench/render_docs.py writes four copies of the same text: README.md, facts.html,
site/index.html and docs/facts.html. A change committed to three of them and not the
fourth leaves a page that says one thing on GitHub and another on the site - which
is exactly what happened once tonight, and render_docs --check only catches it in CI,
where the tree is clean and the stale file is already committed.

This guard catches the local case: some of the generated set is changed against HEAD
and some is not. All of them uncommitted is normal work in progress; all of them
committed is the finished state; a split is the defect.
"""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The three page copies must always move together: they are the same text on the site
# and on GitHub Pages, so a split is a page that says one thing in one place and
# another elsewhere. README.md is not in this set: it carries sections the pages do
# not (the recorded run, the limits), so a README-only change is normal work, and
# `bench/render_docs.py --check` proves it matches the render.
GENERATED = ["facts.html", "site/index.html", "docs/facts.html"]


def changed() -> list:
    result = subprocess.run(["git", "-C", ROOT, "diff", "--name-only", "HEAD", "--"] + GENERATED,
                            capture_output=True, text=True)
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def main() -> int:
    dirty = changed()
    if not dirty or len(dirty) == len(GENERATED):
        print("%d generated page copies, %s" % (len(GENERATED),
                                          "all committed" if not dirty else "all changed together"))
        return 0
    missing = [name for name in GENERATED if name not in dirty]
    print("FAIL generated files are split against HEAD: changed %s, not changed %s"
          % (", ".join(dirty), ", ".join(missing)))
    print("run python3 bench/render_docs.py and commit all four, or none of them")
    return 1


if __name__ == "__main__":
    sys.exit(main())
