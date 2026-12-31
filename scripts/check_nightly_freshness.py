#!/usr/bin/env python3
"""Fail when the nightly has not fired for more than 36 hours, or when the record is that old.

The nightly re-probes all 66 fingerprints from a GitHub runner, and the page publishes what that run
found. A scheduled fire that never happened leaves a gap that looks exactly like a night where nothing
changed - on 29 December the fire due at 03:41Z created no run at all, and it was found by going to the
API and looking, three hours late.

Two things can be stale, and they are not the same thing, so this says which one it examined:

  with a token   asks the API for the newest scheduled run and fails when it is more than 36 hours old.
                 This is the question the guard exists to answer: did the fire happen?
  without one    falls back to the age of bench/data/fingerprints-verify.json, the committed record of
                 the last verification. That file is only rewritten when someone runs the verification
                 and commits it, so an old record means the numbers on the page are old - it does not
                 by itself mean the nightly is broken, and the message says so.

    python3 scripts/check_nightly_freshness.py
    python3 scripts/check_nightly_freshness.py --runs-json /tmp/runs.json --now 2026-12-29T12:00:00Z
"""
from __future__ import annotations

import argparse
import calendar
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECORD = os.path.join(ROOT, "bench", "data", "fingerprints-verify.json")
# 36 hours, not 26. The cron is 03:41Z and the fire on 2026-12-29 landed at 11:33Z - nearly eight
# hours late, which is the scheduler's normal behaviour here, not an incident. At 26 hours a late
# fire left two hours of margin, so the first slow day would have turned the local gate red for
# GitHub's clock rather than for the code. The window has to cover a late fire plus a margin wide
# enough that a red here still means what it says.
WINDOW_HOURS = 36


def parse(ts: str):
    """Seconds since the epoch for a UTC timestamp. The record and the API both write UTC, and mktime
    would read that as local time - on a machine in IST that is five and a half hours of phantom
    staleness, which the first draft of this guard reported."""
    return calendar.timegm(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S"))


def newest_scheduled_run(repo: str, token: str):
    """(created_at, id) of the newest run that the schedule started, or (None, None)."""
    url = ("https://api.github.com/repos/%s/actions/workflows/ci.yml/runs"
           "?event=schedule&per_page=1" % repo)
    request = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "User-Agent": "dangle-nightly-freshness"})
    with urllib.request.urlopen(request, timeout=20) as fh:
        doc = json.load(fh)
    runs = doc.get("workflow_runs") or []
    if not runs:
        return None, None
    return runs[0].get("created_at"), runs[0].get("id")


def stated_window():
    """The window the README tells a reader, checked against the one this guard enforces.

    The number was typed in two places - the constant here and the sentence on the page - and a
    typed number beside a read number disagrees eventually. This is the same fault as a row that
    cites a file that does not carry its value, one level down: the prose would keep saying 26 hours
    after the guard moved to 36.
    """
    try:
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return 0
    stated = set(re.findall(r"not older than (\d+) hours", text))
    if not stated:
        print("  FAIL the README no longer states a window for the verification record, so a reader "
              "cannot tell what this guard enforces")
        return 1
    wrong = sorted(n for n in stated if int(n) != WINDOW_HOURS)
    if wrong:
        print("  FAIL the README says the record may be %s hours old; this guard enforces %d"
              % (" and ".join(wrong), WINDOW_HOURS))
        return 1
    return 0


def report_schedule(started, run_id, now):
    if not started:
        print("  FAIL the schedule has never started a run of this workflow, so the runner-vantage "
              "numbers on the page come from a manual run and nothing keeps them fresh")
        return 1
    age = (now - parse(started)) / 3600.0
    if age > WINDOW_HOURS:
        print("  FAIL the newest scheduled run is from %s, %.0f hours ago: the nightly has not fired "
              "since then, so the runner-vantage record is %.0f hours stale (a dropped fire, not a "
              "quiet night)" % (started, age, age))
        return 1
    print("ok   the newest scheduled run is from %s, %.0f hours ago (run %s), inside the %d-hour window"
          % (started, age, run_id, WINDOW_HOURS))
    return 0


def report_record(path, now):
    if not os.path.exists(path):
        print("  FAIL no verification record at %s" % os.path.relpath(path, ROOT))
        return 1
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    started = doc.get("started_at")
    if not started:
        print("  FAIL the record carries no started_at, so its freshness cannot be stated")
        return 1
    age = (now - parse(started)) / 3600.0
    if age > WINDOW_HOURS:
        print("  FAIL the record was verified %.0f hours ago (%s): the numbers on the page are that "
              "old, and nothing here can say whether the nightly fired" % (age, started))
        print("  run python3 -m dangle fingerprints --verify --json > bench/data/fingerprints-verify.json "
              "and commit it, or find out why the scheduled fire did not happen")
        return 1
    # 3, not 0. The age was measured and is inside its window, but the question this check is named
    # after - did the nightly fire - was not examined, because there is no token and no saved runs
    # response to read. Exiting 0 would let the strong sentence ("inside the window") stand for an
    # answer to a question that was never asked; 77 is this repository's code for "the instrument was
    # not on this box", the fleet's code for "cannot decide", which the sweep bins as unexercised and keeps out of the floor.
    print("  unverified: the record's age was measured (%.0f hours, inside the %d-hour window), but "
          "whether the scheduled run fired was not examined - no GITHUB_TOKEN and no --runs-json"
          % (age, WINDOW_HOURS))
    return 3


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--record", default=RECORD)
    ap.add_argument("--runs-json", default=None,
                    help="a saved runs response, so the schedule check can be exercised without a token")
    ap.add_argument("--now", default=None, help="ISO timestamp to measure from, for the self-test")
    args = ap.parse_args(argv)
    now = parse(args.now) if args.now else time.time()

    # Checked before anything else: a guard that enforces a number the page does not state is
    # answering a question nobody asked it, and the reader is told a different one.
    wrong = stated_window()
    if wrong:
        return wrong

    if args.runs_json:
        with open(args.runs_json, encoding="utf-8") as fh:
            runs = (json.load(fh).get("workflow_runs") or [])
        started, run_id = (runs[0].get("created_at"), runs[0].get("id")) if runs else (None, None)
        return report_schedule(started, run_id, now)

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if token and repo:
        try:
            started, run_id = newest_scheduled_run(repo, token)
        except Exception as exc:  # a network or permission failure is not a pass
            print("  FAIL could not read the schedule's runs from %s: %s" % (repo, exc))
            return 1
        return report_schedule(started, run_id, now)

    return report_record(args.record, now)


if __name__ == "__main__":
    sys.exit(main())
