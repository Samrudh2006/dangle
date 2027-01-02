"""The sweep writes the record it hashes before it hashes it, and that is the property, not the symptom.

bench/results/runner.json carries the test count and is part of the records hash. Written at the end
of a run, the write moves the key the sweep has just recorded, so the next batch finds a different
tree and starts from zero - measured 2027-01-02, every landing needed a second full sweep for exactly
this, and with another lane pushing every twenty minutes a sweep rarely finished before HEAD moved.

These cases hold the order, the no-op that makes it stable, and the rewrite that would move the key
if the order were wrong.
"""
from __future__ import annotations

import inspect
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_all  # noqa: E402

RUNNER = os.path.join(ROOT, "bench", "results", "runner.json")


class SweepRecordOrder(unittest.TestCase):
    def test_the_record_is_written_before_the_tree_is_hashed(self):
        """A source-order assertion, because the fault is an order and no value can show it.

        If these two lines are ever swapped back, the sweep returns to moving its own key, and the
        only visible symptom is that every landing takes one more full sweep than it should.
        """
        source = inspect.getsource(check_all.run_all)
        write_at = source.find("_write_runner_record(_now")
        hash_at = source.find('key = tree_key() if state_path else ""')
        self.assertNotEqual(write_at, -1, "the sweep no longer writes the record before hashing")
        self.assertNotEqual(hash_at, -1, "the sweep no longer hashes the tree in run_all")
        self.assertLess(write_at, hash_at,
                        "the sweep hashes the tree before it writes runner.json, so its own write "
                        "moves the key it records")

    def test_collecting_the_suite_gives_the_count_the_suite_runs(self):
        collected = check_all.collected_tests()
        self.assertIsNotNone(collected, "the collection step failed, so the record cannot be stabilised")
        self.assertGreater(collected, 0)

    def test_a_matching_record_is_not_rewritten(self):
        """The no-op is what makes the key stable: a write on every run is the fault."""
        with open(RUNNER, encoding="utf-8") as fh:
            current = json.load(fh)
        wrote = check_all._write_runner_record(current["tests"], current["guards"],
                                              current.get("floor", 0))
        self.assertFalse(wrote, "the sweep rewrote a record that already matched, which moves the key")

    def test_a_stale_record_would_move_the_records_hash(self):
        """The rewrite this order exists to get out of the way: same file, different count."""
        with open(RUNNER, "rb") as fh:
            original = fh.read()
        before = check_all.records_content()
        try:
            stale = json.loads(original.decode("utf-8"))
            stale["tests"] = stale["tests"] + 1
            with open(RUNNER, "w", encoding="utf-8") as fh:
                json.dump(stale, fh, indent=1)
            after = check_all.records_content()
        finally:
            with open(RUNNER, "wb") as fh:
                fh.write(original)
        self.assertNotEqual(before, after,
                            "runner.json is out of the records hash, so a hand edit of the test "
                            "count would not be caught")
        self.assertEqual(check_all.records_content(), before, "the record was not restored")


if __name__ == "__main__":
    unittest.main()
