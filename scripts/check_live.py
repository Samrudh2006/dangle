#!/usr/bin/env python3
"""Does the page GitHub Pages serves match the page in this checkout?

Every other guard reads the repository, which proves the repository is consistent
with itself and says nothing about what a visitor gets. A deploy that did not happen,
or happened from an older commit, leaves stale numbers on the live page while every
guard stays green - the one member of the stale-artefact family a visitor can see.

The rule this check follows: a difference it cannot attribute is not a failure. It
asks the deployment which commit it built from. When that is not this checkout, it
prints "unverified" with both commits and passes, because otherwise it would go red
on every page-changing push while Pages is still deploying, and a guard that cries
wolf during every deploy teaches people to ignore it. It fails only when the
deployment says it built this commit and the served page still differs.

    python3 scripts/check_live.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Printed beside this guard's result by check_all: it reads the live site.
REQUIRES = ("network",)

BASE = "https://samrudh2006.github.io/dangle"
PAGES = [("/", "docs/index.html"),
         ("/facts.html", "docs/facts.html"),
         # The console is the artifact a visitor actually operates, and until now it
         # was the one served page no guard compared with the repository.
         ("/console.html", "docs/console.html")]
RUNS = "https://api.github.com/repos/Samrudh2006/dangle/actions/runs?per_page=1&event=push"
BUILDS = "https://api.github.com/repos/Samrudh2006/dangle/pages/builds/latest"


def fetch(url, timeout=20.0):
    req = urllib.request.Request(url, headers={"User-Agent": "dangle-check-live/1.0",
                                               "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def local_head():
    out = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True)
    return out.stdout.strip() or None


def deployed_commit():
    """The commit Pages actually built. None when unknown.

    This used to read the newest push workflow run, which is the wrong question during
    the run itself: on 2026-12-28 the guards job on 33fa1e6 failed fifteen seconds after
    the push, because that run's own head_sha was the commit it was asking about while
    Pages was still serving the previous build. The Pages builds API answers the
    question directly, so a page-changing push is "unverified" until the build lands
    instead of red while it is in flight. The workflow-run read stays as the fallback
    for when the builds endpoint is unavailable.
    """
    try:
        build = json.loads(fetch(BUILDS))
        commit = build.get("commit")
        if commit:
            return commit
    except Exception:
        pass
    try:
        data = json.loads(fetch(RUNS))
    except Exception:
        return None
    runs = data.get("workflow_runs") or []
    return (runs[0].get("head_sha") if runs else None)


def main() -> int:
    head = local_head()
    served_from = deployed_commit()
    problems = []
    unverified = []
    for url, rel in PAGES:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            problems.append("%s is missing from this checkout" % rel)
            continue
        with open(path, encoding="utf-8") as fh:
            committed = fh.read()
        try:
            served = fetch(BASE + url)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            unverified.append("%s could not be fetched (%s)" % (url, type(exc).__name__))
            continue
        if served == committed:
            continue
        if served_from and head and served_from != head:
            unverified.append("%s differs, but GitHub Pages last deployed %s and this checkout is %s"
                              % (url, served_from[:7], head[:7]))
        elif served_from == head:
            problems.append("%s differs from %s and the deployment says it built %s"
                            % (url, rel, head[:7]))
        else:
            unverified.append("%s differs and the deployed commit could not be read" % url)
    # The console record is taken against the working tree now, so this is the check
    # that the deployed page runs the same engine the repository holds.
    engine_dir = os.path.join(ROOT, "docs", "engine")
    if os.path.isdir(engine_dir):
        for name in sorted(os.listdir(engine_dir)):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(engine_dir, name), "rb") as fh:
                committed = fh.read().decode("utf-8", "replace")
            try:
                served = fetch("%s/engine/%s" % (BASE, name))
            except (urllib.error.URLError, OSError, ValueError) as exc:
                unverified.append("/engine/%s could not be fetched (%s)" % (name, type(exc).__name__))
                continue
            if served == committed:
                continue
            if served_from and head and served_from != head:
                unverified.append("/engine/%s differs, but GitHub Pages last deployed %s and this "
                                  "checkout is %s" % (name, served_from[:7], head[:7]))
            elif served_from == head:
                problems.append("/engine/%s differs from docs/engine/%s and the deployment says it "
                                "built %s" % (name, name, head[:7]))
    for line in unverified:
        print("unverified: %s" % line)
    if problems:
        for line in problems:
            print("FAIL: %s" % line, file=sys.stderr)
        return 1
    print("%d served pages checked against the committed copies%s"
          % (len(PAGES), "" if unverified else ", every one identical"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
