#!/usr/bin/env python3
"""A partial scan can only move forward if the record carries what it has not scanned.

Measured 2026-12-28: the field record held 88 decided hosts of 182 candidates, and the next
run's certificate enumeration returned only hosts that were already scanned. With the
candidates taken from that run alone there was nothing to scan, so the record could never
reach the other 94 - the scan looked finished at 48% coverage. The queue is the fix.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "bench"))

import field_cnames  # noqa: E402  (bench/ is on the path: the script imports its siblings by name)

scan_queue, scan_todo = field_cnames.scan_queue, field_cnames.scan_todo


class ScanQueueTest(unittest.TestCase):
    def test_a_thinner_enumeration_falls_back_to_the_queue(self):
        previous = {"rows": [{"host": "a.example.test", "verdict": "claimed"}],
                    "queue": ["b.example.test", "c.example.test"]}
        self.assertEqual(scan_todo(previous, ["a.example.test"]),
                         ["b.example.test", "c.example.test"])

    def test_new_candidates_come_before_the_queue(self):
        previous = {"rows": [], "queue": ["old.example.test"]}
        self.assertEqual(scan_todo(previous, ["new.example.test"]),
                         ["new.example.test"])

    def test_the_queue_keeps_what_is_still_undecided_and_drops_what_is_not(self):
        previous = {"rows": [{"host": "a.example.test"}],
                    "queue": ["b.example.test", "c.example.test"]}
        queue = scan_queue(previous, ["a.example.test", "d.example.test"],
                           [{"host": "a.example.test"}, {"host": "b.example.test"}])
        self.assertEqual(queue, ["c.example.test", "d.example.test"])

    def test_a_decided_host_never_comes_back(self):
        previous = {"rows": [], "queue": ["a.example.test"]}
        self.assertEqual(scan_queue(previous, ["a.example.test"], [{"host": "a.example.test"}]),
                         [])

    def test_a_run_with_no_new_candidates_still_has_work_from_the_queue(self):
        """The scan gate has to ask the queue too, not just this run's candidates."""
        previous = {"rows": [{"host": "a.example.test"}], "queue": ["b.example.test"]}
        self.assertTrue(field_cnames.scan_has_work(previous, []))
        self.assertTrue(field_cnames.scan_has_work(previous, ["c.example.test"]))

    def test_nothing_to_do_is_nothing_to_do(self):
        self.assertFalse(field_cnames.scan_has_work({"rows": [], "queue": []}, []))

    def test_max_scan_still_caps_the_run(self):
        previous = {"rows": [], "queue": []}
        self.assertEqual(len(scan_todo(previous, ["x%d.test" % i for i in range(10)], 3)), 3)


if __name__ == "__main__":
    unittest.main()
