"""A self-test that mutates the artefact it is testing can corrupt the tree if it is killed.

check_landing_numbers.py's self-test wrote a broken cost record into bench/data/discover-cost.json
and restored it in a finally. A finally covers a normal exit and an exception; it does not cover a
kill. Measured fleet-wide on 2026-12-31: a harness killed at a timeout left a page reading "88
content rules" where HEAD says 87, and the next gate run read the tree the previous one had
corrupted - a check that writes during a check is not idempotent, so its second green says nothing
about its first red.

What this proves: running the self-test leaves the tracked record byte-identical. What it does not
prove: that no other check in the repository writes - that is a sweep, not a case.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECORD = os.path.join(ROOT, "bench", "data", "discover-cost.json")


def digest(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


class SelfTestLeavesTreeAlone(unittest.TestCase):
    def test_the_landing_numbers_self_test_does_not_touch_its_record(self):
        before = digest(RECORD)
        result = subprocess.run([sys.executable, "scripts/check_landing_numbers.py", "--self-test"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout[-400:] + result.stderr[-400:])
        self.assertEqual(digest(RECORD), before,
                         "the self-test changed the record it was testing")


if __name__ == "__main__":
    unittest.main()
