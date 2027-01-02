"""A landing's message has to be written after the work stopped, and the rule has to be enforced.

Twice on 2026-12-31 a commit carried a file its message did not describe, because the message was written
before the last change: d645644 and 61dec06 both carry a change to scripts/check_all.py that their messages
never mention. That is the natural order of work and the wrong order of a landing, so the check lives in
land.py rather than in a habit.

The site records a landing rewrites itself - README.md, the built pages, the measurement records - are always
newer than a message written before the run, so they are excluded by name and named in the output. A case
here proves both halves: a source file that moved is refused, and a record that moved is not.
"""
from __future__ import annotations

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import land  # noqa: E402


def touched_after(path, when):
    os.utime(path, (when + 10, when + 10))


class MessageFreshness(unittest.TestCase):
    def setUp(self):
        self.dir = mkcase()
        self.message = os.path.join(self.dir, "msg.txt")
        with open(self.message, "w", encoding="utf-8", newline="") as fh:
            fh.write("a message\n")
        self.now = time.time()
        # The check takes paths as the landing passes them - relative to the repository root - so the case
        # has to stand where the landing stands, or it reads this repository's files instead of its own.
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)

    def make(self, name, when):
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write("x\n")
        os.utime(path, (when, when))
        return name

    def test_a_source_file_changed_after_the_message_is_refused(self):
        later = self.make("scripts/check_all.py", self.now + 30)
        newer, _records = land.message_predates(self.message, [later])
        self.assertEqual(newer, [later], "a source file newer than the message was accepted")

    def test_a_source_file_changed_before_the_message_is_accepted(self):
        older = self.make("scripts/check_all.py", self.now - 60)
        os.utime(self.message, (self.now, self.now))
        newer, _records = land.message_predates(self.message, [older])
        self.assertEqual(newer, [])

    def test_the_opt_in_is_honoured_and_the_other_half_is_guarded(self):
        # Both halves, in one place, so the rule and its escape hatch cannot drift apart: a source file
        # newer than the message is refused when nobody asked for the reuse, and accepted when the caller
        # did. Measured 2026-12-31, when the rule alone turned the documented hatch red on every platform.
        later = self.make("scripts/check_all.py", self.now + 30)
        refused, _records = land.message_predates(self.message, [later])
        self.assertEqual(refused, [later])
        accepted, _records = land.message_predates(self.message, [later], reuse=True)
        self.assertEqual(accepted, [], "the documented opt-in did not exempt the check it exists for")

    def test_a_record_the_run_rewrites_is_left_out_and_named(self):
        record = self.make("README.md", self.now + 30)
        newer, records = land.message_predates(self.message, [record])
        self.assertEqual(newer, [], "a record the landing rewrites was treated as the change")
        self.assertEqual(records, [record], "the exclusion was silent")

    def test_the_engine_copies_are_left_out_too(self):
        record = self.make("docs/engine/report.py", self.now + 30)
        newer, records = land.message_predates(self.message, [record])
        self.assertEqual(newer, [])
        self.assertEqual(records, [record])

    def test_a_missing_file_is_not_a_refusal(self):
        newer, _records = land.message_predates(self.message, ["no/such/file.py"])
        self.assertEqual(newer, [])


if __name__ == "__main__":
    unittest.main()
