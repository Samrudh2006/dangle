"""Each bin a guard can sit in without running has a ceiling that only goes down.

The reconciliation proves every found guard is accounted for. It cannot tell an accounted-for
guard that is doing nothing from one that is doing its job, so the bins carry ceilings: a number
written down, printed every run, and raised only by a commit that argues with it.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_all  # noqa: E402


class CeilingTest(unittest.TestCase):

    def test_the_bins_at_their_ceilings_are_quiet(self):
        self.assertEqual(check_all.ceiling_problems(
            check_all.MAX_EXEMPT, check_all.MAX_NEEDS_ARGS, check_all.MAX_UNEXERCISED), [])

    def test_each_bin_over_its_ceiling_is_named(self):
        over = check_all.ceiling_problems(check_all.MAX_EXEMPT + 1,
                                          check_all.MAX_NEEDS_ARGS + 1,
                                          check_all.MAX_UNEXERCISED + 1)
        self.assertEqual(len(over), 3, over)
        self.assertTrue(any("exempt" in line for line in over))
        self.assertTrue(any("arguments" in line for line in over))
        self.assertTrue(any("unexercised" in line for line in over))
