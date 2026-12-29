#!/usr/bin/env python3
"""A negative answer that decides a verdict has to survive a second attempt.

D-28 measured one row answering NXDOMAIN and then NOERROR four times in five DoH attempts, and two
passes of the same script over the same 84 rows disagreeing about how many rows would have changed. A
verdict built on the first attempt is the attempt's luck, so the engine now asks again before a
negative decides anything, and this pins what "again" has to say.
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import dns, engine  # noqa: E402


def answer(status="NXDOMAIN", records=None, answered=True):
    return {"answered": answered, "status": status, "records": records or [],
            "resolvers_asked": 2, "agreeing_resolvers": 2}


class SecondAttemptTest(unittest.TestCase):
    def setUp(self):
        self.delay = engine.SECOND_ATTEMPT_DELAY
        engine.SECOND_ATTEMPT_DELAY = 0

    def tearDown(self):
        engine.SECOND_ATTEMPT_DELAY = self.delay

    def test_the_same_negative_stands(self):
        with mock.patch.object(engine.dns, "query", return_value=answer()):
            self.assertTrue(engine._second_attempt("x.example", "NXDOMAIN")["stands"])

    def test_a_record_on_the_second_attempt_breaks_it(self):
        records = [{"name": "x.example", "data": "1.2.3.4"}]
        with mock.patch.object(engine.dns, "query", return_value=answer("NOERROR", records)):
            second = engine._second_attempt("x.example", "NXDOMAIN")
        self.assertFalse(second["stands"])
        self.assertEqual(second["addresses"], ["1.2.3.4"])

    def test_an_unanswered_second_attempt_is_not_agreement(self):
        with mock.patch.object(engine.dns, "query", return_value=answer("UNANSWERED", answered=False)):
            self.assertFalse(engine._second_attempt("x.example", "NXDOMAIN")["stands"])

    def test_an_empty_answer_stands_only_against_an_empty_answer(self):
        with mock.patch.object(engine.dns, "query", return_value=answer("NOERROR")):
            self.assertTrue(engine._second_attempt("x.example", "NOERROR")["stands"])
            self.assertFalse(engine._second_attempt("x.example", "NXDOMAIN")["stands"])

    def test_it_asks_past_the_cache(self):
        with mock.patch.object(engine.dns, "query", return_value=answer()) as asked:
            engine._second_attempt("x.example", "NXDOMAIN")
        self.assertTrue(asked.call_args.kwargs.get("fresh"))


class HostVerdictTest(unittest.TestCase):
    """The engine's host branch: the verdict follows the second attempt, not the first."""

    def setUp(self):
        self.delay = engine.SECOND_ATTEMPT_DELAY
        engine.SECOND_ATTEMPT_DELAY = 0
        self.chain = {"answered": True, "target": "gone.example", "target_status": "NXDOMAIN",
                      "addresses": [], "hops": [{"name": "gone.example", "status": "NXDOMAIN"}]}
        self.db = {"entries": []}

    def tearDown(self):
        engine.SECOND_ATTEMPT_DELAY = self.delay

    def run_check(self, second):
        with mock.patch.object(engine.dns, "cname_chain", return_value=dict(self.chain)), \
                mock.patch.object(engine.dns, "query", return_value=second):
            return engine._fingerprint_check("gone.example", self.db, do_http=False)

    def test_a_confirmed_negative_still_decides_the_row(self):
        record = self.run_check(answer())
        self.assertEqual(record["verdict"], engine.NOT_A_CANDIDATE)
        self.assertEqual(record["reason"], "host_does_not_exist")
        self.assertTrue(record["evidence"]["second_attempt"]["stands"])

    def test_a_negative_contradicted_on_the_second_attempt_leaves_the_row_unknown(self):
        record = self.run_check(answer("NOERROR", [{"name": "gone.example", "data": "1.2.3.4"}]))
        self.assertEqual(record["verdict"], engine.UNVERIFIABLE)
        self.assertIn("second attempt", record["reason"])
        self.assertFalse(record["evidence"]["second_attempt"]["stands"])


class FreshCacheTest(unittest.TestCase):
    def setUp(self):
        dns._CACHE.clear()

    def tearDown(self):
        dns._CACHE.clear()

    def test_fresh_skips_the_cache_and_does_not_write_it(self):
        calls = []

        def fake(name, rrtype, url, timeout):
            calls.append(url)
            return {"Status": 3, "Answer": [], "_elapsed_ms": 1}

        with mock.patch.object(dns, "_query", fake):
            dns.query("cache.example", 1)
            first = len(calls)
            dns.query("cache.example", 1)          # cached: no new request
            cached = len(calls)
            dns.query("cache.example", 1, fresh=True)
            fresh = len(calls)
        self.assertEqual(cached, first)
        self.assertGreater(fresh, cached)


if __name__ == "__main__":
    unittest.main()
