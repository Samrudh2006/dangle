"""Write a measurement record when asked, and otherwise compare it with the committed one.

Four guards here - a11y, contrast, page weight, detector canary - used to rewrite their own record on
every run. That is not a check, it is a renderer with a pass line: every gate run left four tracked
files modified, so `git status` could no longer tell a real data change from a guard that had merely
run, and check_worktree_matches_index could never be green after a gate. On 2026-12-29 another lane ran
this repository's check_all and had to discard four files before it could commit.

The rule now: a check reads the committed record and fails when the fresh measurement differs from it.
Writing is a deliberate act, `--write`, the way a renderer is run; and the record it writes is the same
text the check compares against, so the two cannot drift.

Timestamps are not part of the comparison: a record's measured_at says when it was measured, and a check
that failed because the clock moved would fail on every run and mean nothing.
"""
from __future__ import annotations

import json
import os

import atomic_io  # noqa: E402  (scripts/ on sys.path)

TIME_KEYS = {"measured_at", "started_at", "checked_at", "probed_at", "rechecked_at"}


def _without_times(text: str) -> str:
    def strip(node):
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if k not in TIME_KEYS}
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node
    return json.dumps(strip(json.loads(text)), sort_keys=True)


def _shown(path: str) -> str:
    """The path as a person would say it: relative to here when it can be, absolute when it cannot.

    os.path.relpath raises on Windows when the two paths are on different drives, which is what a
    temporary file under C: and a checkout under D: are. That crashed the missing-record branch in CI on
    2026-12-30, on a machine this one cannot see.
    """
    try:
        return os.path.relpath(path)
    except ValueError:
        return path


def settle(doc: dict, path: str, write: bool, script: str):
    """Write the record, or return a message saying why the committed one no longer matches."""
    text = json.dumps(doc, indent=1) + "\n"
    if write:
        atomic_io.write_text(path, text)
        return None
    if not os.path.exists(path):
        return "no committed record at %s: run python3 %s --write and commit it" % (
            _shown(path), script)
    with open(path, encoding="utf-8") as fh:
        committed = fh.read()
    if _without_times(committed) != _without_times(text):
        return ("the committed record is out of date: run python3 %s --write and commit the result, "
                "or find out why the measurement moved" % script)
    return None
