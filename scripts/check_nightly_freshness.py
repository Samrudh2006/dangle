#!/usr/bin/env python3
"""Fail when the runner-vantage record is more than 26 hours old.

The nightly re-probes all 66 fingerprints from a GitHub runner, and the page publishes what that run
found. A scheduled fire that never happened leaves a gap that looks exactly like a night where nothing
changed - on 29 December the fire due at 03:41Z created no run at all and nothing anywhere said so. It
was found by going and looking, three hours late.

So this states the age of the record on every run and refuses when it is older than a night and a
morning:

  ok   the record was verified 2 hours ago (2026-12-29T06:34:22Z), inside the 26-hour window
  FAIL the record was verified 29 hours ago (2026-12-28T01:00:00Z): the nightly has not fired since,
       so the runner-vantage numbers on the page are a day and a quarter old

It is a statement about freshness, not about breakage: a stale record means the page's nightly claim
is old, and the fix is to run the verification and commit the record, or to make the nightly fire.

    python3 scripts/check_nightly_freshness.py
    python3 scripts/check_nightly_freshness.py --record /tmp/old.json --now 2026-12-29T12:00:00Z
"""
from __future__ import annotations

import argparse
import calendar
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECORD = os.path.join(ROOT, "bench", "data", "fingerprints-verify.json")
WINDOW_HOURS = 26


def parse(ts: str):
    """Seconds since the epoch for a UTC timestamp. The record writes UTC, and mktime would read it
    as local time - on a machine in IST that is five and a half hours of phantom staleness."""
    return calendar.timegm(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S"))


def age_hours(record_path: str, now: float):
    with open(record_path, encoding="utf-8") as fh:
        doc = json.load(fh)
    started = doc.get("started_at")
    if not started:
        return None, None
    return (now - parse(started)) / 3600.0, started


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--record", default=RECORD)
    ap.add_argument("--now", default=None, help="ISO timestamp to measure from, for the self-test")
    args = ap.parse_args(argv)
    now = parse(args.now) if args.now else time.time()
    if not os.path.exists(args.record):
        print("  FAIL no verification record at %s" % os.path.relpath(args.record, ROOT))
        return 1
    age, started = age_hours(args.record, now)
    if age is None:
        print("  FAIL the record carries no started_at, so its freshness cannot be stated")
        return 1
    if age > WINDOW_HOURS:
        print("  FAIL the record was verified %.0f hours ago (%s): the nightly has not fired since, so "
              "the runner-vantage numbers on the page are that old" % (age, started))
        print("  run python3 -m dangle fingerprints --verify --json > bench/data/fingerprints-verify.json "
              "and commit it, or find out why the scheduled fire did not happen")
        return 1
    print("ok   the record was verified %.0f hours ago (%s), inside the %d-hour window"
          % (age, started, WINDOW_HOURS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
