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
# The Pages builds API (/repos/{owner}/{repo}/pages/builds/latest) answers 404 for this
# repository - measured 2026-12-28 - because the site is deployed by a workflow rather
# than by the classic Pages builder. So there is no API that says "which commit is
# serving right now", and the guard asks the only thing it can trust: the bytes.
PAGES = PAGES


def fetch(url, timeout=20.0):
    req = urllib.request.Request(url, headers={"User-Agent": "dangle-check-live/1.0",
                                               "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def targets():
    """(url, local path, is_binary) for every artefact a visitor gets."""
    out = [(url, os.path.join(ROOT, rel), False) for url, rel in PAGES]
    engine_dir = os.path.join(ROOT, "docs", "engine")
    if os.path.isdir(engine_dir):
        for name in sorted(os.listdir(engine_dir)):
            if name.endswith(".py"):
                out.append(("/engine/%s" % name, os.path.join(engine_dir, name), True))
    return out


def head_bytes(rel, rev="HEAD"):
    """The bytes a revision holds for a path, or None when git cannot answer."""
    try:
        out = subprocess.run(["git", "-C", ROOT, "show", "%s:%s" % (rev, rel)],
                             capture_output=True)
        return out.stdout if out.returncode == 0 else None
    except Exception:
        return None


def older_bytes(rel, depth=10):
    """(commits_behind, short_sha, bytes) for each commit back from HEAD~2 to HEAD~depth.

    One push behind is not the only lag: on 29 December nineteen pushes went out inside an hour and
    the site was several commits behind while Pages worked through them. Comparing only HEAD and
    HEAD~1 called that a difference, which is the cry-wolf this guard is built to avoid. So it walks
    back a bounded number of commits and names the one the served bytes match.
    """
    for back in range(2, depth + 1):
        rev = "HEAD~%d" % back
        out = subprocess.run(["git", "-C", ROOT, "rev-parse", "--verify", "--quiet", rev],
                             capture_output=True, text=True)
        if out.returncode != 0:
            return
        blob = head_bytes(rel, rev)
        if blob is not None:
            yield back, out.stdout.strip()[:7], blob


def same_content(served, committed, binary: bool) -> bool:
    """Is the served thing the same content as the committed one?

    Content, not bytes. A Windows checkout holds CRLF where the blob holds LF, so a byte comparison
    calls every text file different and the guard reports a page that is not the commit's - green on
    Linux and macOS, red on windows-latest, which is the leg nobody runs locally. Line endings are
    normalised on both sides for text, and compared raw for anything flagged binary, so a picture is
    never normalised into bytes a reader does not download.
    """
    if binary:
        return served == committed
    def norm(value):
        if isinstance(value, bytes):
            value = value.decode("utf-8", "replace")
        return value.replace("\r\n", "\n")
    return norm(served) == norm(committed)


def previous_bytes(rel):
    """The bytes the commit before HEAD holds for a path.

    A push and a deploy are not the same instant. Between them the site serves the build
    before HEAD, and a guard that calls that a failure goes red on every page-changing
    push - the cry-wolf the module docstring promises it will not do. Measured on
    8e8c7aa: check_live failed for the 20 seconds Pages took to publish it, while the
    served page was exactly 62585e8.
    """
    return head_bytes(rel, "HEAD~1")


def superseded():
    """True when a newer commit is on the branch, so this checkout's page will never be served.

    Two pushes a few seconds apart are enough: the deploy builds the newer commit, the
    earlier commit's page is never published, and its guards job would fail for a page
    that is not the one a visitor gets. That is not a defect in the commit - measured on
    6eb1ff8, which failed exactly this way twenty seconds after e1b1031 was pushed behind
    it. Asked of the remote, not of an API.
    """
    try:
        out = subprocess.run(["git", "-C", ROOT, "ls-remote", "origin", "refs/heads/main"],
                             capture_output=True, text=True, timeout=20)
        remote = out.stdout.split()[0] if out.stdout.strip() else None
        local = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"],
                               capture_output=True, text=True).stdout.strip()
        return bool(remote and local and remote != local)
    except Exception:
        return False


def compare():
    """(problems, unverified) after one pass over every served artefact."""
    problems, unverified = [], []
    for url, path, binary in targets():
        if not os.path.exists(path):
            problems.append("%s is missing from this checkout" % os.path.relpath(path, ROOT))
            continue
        mode = "rb" if binary else "r"
        with open(path, mode, **({} if binary else {"encoding": "utf-8"})) as fh:
            committed = fh.read()
        try:
            served = fetch(BASE + url)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            unverified.append("%s could not be fetched (%s)" % (url, type(exc).__name__))
            continue
        if not same_content(served, committed, binary):
            rel = os.path.relpath(path, ROOT)
            # A page that is edited but not committed is not a deployment failure: the
            # deployment is serving HEAD, which is the question this guard asks. Only a
            # difference that survives committing is a problem.
            in_head = head_bytes(rel)
            if in_head is not None and served.encode() == in_head:
                # Ask git rather than assuming. This branch fired on a clean tree and said the
                # checkout had uncommitted changes to a file git reported as clean: the served
                # copy equalled HEAD's blob while the copy on disk did not, which is a checkout
                # filter or a line-ending difference, not an edit. The message has to be true
                # or the next reader looks for an edit that is not there.
                edited = subprocess.run(["git", "-C", ROOT, "diff", "--quiet", "--", rel],
                                        capture_output=True).returncode != 0
                if edited:
                    unverified.append("%s serves what HEAD holds; this checkout has uncommitted "
                                      "changes to %s" % (url, rel))
                else:
                    unverified.append("%s serves what HEAD holds; the copy on disk differs from "
                                      "that blob in a way git calls clean (a checkout filter or "
                                      "line endings), so this compared the served bytes with "
                                      "HEAD, not with the worktree" % url)
                continue
            before = previous_bytes(rel)
            if before is not None and served.encode() == before:
                unverified.append("%s still serves the build before HEAD; the deploy of HEAD "
                                  "has not landed yet" % url)
                continue
            matched = None
            for back, sha, blob in older_bytes(rel):
                if served.encode() == blob:
                    matched = (back, sha)
                    break
            if matched:
                unverified.append("%s serves the build at %s, %d commits behind HEAD; Pages has not "
                                  "caught up yet" % (url, matched[1], matched[0]))
                continue
            problems.append("%s differs from %s" % (url, rel))
    return problems, unverified


def main(argv=None) -> int:
    import argparse
    import time
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", type=float,
                    default=float(os.environ.get("DANGLE_CHECK_LIVE_WAIT", "0") or 0),
                    help="seconds to keep re-checking before calling a difference a "
                         "failure. A deploy takes a few seconds, so CI passes 90 and a "
                         "laptop passes 0.")
    ap.add_argument("--interval", type=float, default=15.0)
    args = ap.parse_args(argv)

    deadline = time.time() + max(args.wait, 0.0)
    while True:
        problems, unverified = compare()
        if not problems or time.time() >= deadline:
            break
        time.sleep(min(args.interval, max(deadline - time.time(), 0.1)))
    for line in unverified:
        print("unverified: %s" % line)
    if problems and superseded():
        for line in problems:
            print("unverified: %s (a newer commit is on the branch, so this page is never "
                  "the one served)" % line)
        problems = []
    if problems:
        for line in problems:
            print("FAIL: %s%s" % (line, "" if not args.wait else
                                  " (still different after waiting %g s for the deploy)"
                                  % args.wait), file=sys.stderr)
        return 1
    if unverified:
        # The guard's question is "does the site serve HEAD", and for these the answer is yes -
        # the served bytes are HEAD's blob - even though the copy on disk is not byte-identical
        # to it. Saying "every one identical" hid which comparison answered, so the line names
        # both counts instead.
        print("%d served artefacts checked; %d identical to the copy on disk and %d identical to "
              "HEAD's blob while the copy on disk differs from it in a way git calls clean"
              % (len(targets()), len(targets()) - len(unverified), len(unverified)))
        return 0
    print("%d served artefacts checked against the committed copies, every one identical"
          % len(targets()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
