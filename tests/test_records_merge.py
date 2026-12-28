"""The record rule: best evidence per key, never last write.

Five overwrite defects in one night, each patched where it last bit. This is the property
they all share, tested once against the record that produced four of them: a thinner run
after a fuller one leaves every number unchanged.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))

import field_cnames  # noqa: E402
import records  # noqa: E402


def block(domain, hosts, into=0):
    return {"domain": domain, "hosts": hosts, "hosts_into_a_provider": into,
            "hosts_with_a_cname": hosts, "providers": []}


class MergeRuleTest(unittest.TestCase):
    def test_the_better_entry_wins_regardless_of_order(self):
        fuller = block("a.com", 1000, 10)
        thinner = block("a.com", 200, 2)
        self.assertEqual(records.merge_by_key([fuller], [thinner], "domain",
                                              better=lambda n, o: n["hosts"] > o["hosts"]), [fuller])
        self.assertEqual(records.merge_by_key([thinner], [fuller], "domain",
                                              better=lambda n, o: n["hosts"] > o["hosts"]), [fuller])

    def test_count_only_blocks_are_not_mergeable_evidence(self):
        self.assertTrue(records.is_count_only({"hosts": 18, "verdicts": {"claimed": 18}}))
        self.assertFalse(records.is_count_only({"hosts": 2, "rows": [{"host": "a"}]}))

    def test_a_thinner_run_leaves_every_number_unchanged(self):
        # The test that would have caught all five defects, on the record that had four.
        fuller = {"domains": [block("a.com", 1000, 10), block("b.com", 500, 5)],
                  "scan": {"hosts": 3, "verdicts": {"claimed": 3},
                           "rows": [{"host": "h%d" % i, "verdict": "claimed"} for i in range(3)],
                           "findings": []}}
        thinner = {"domains": [block("a.com", 10, 0)],
                   "scan": {"hosts": 1, "verdicts": {"unverifiable": 1},
                            "rows": [{"host": "x", "verdict": "unverifiable"}], "findings": []}}
        domains = field_cnames.merge_blocks(fuller["domains"], thinner["domains"])
        scan = field_cnames.merge_scans(fuller["scan"], thinner["scan"])
        self.assertEqual([(b["domain"], b["hosts"]) for b in domains], [("a.com", 1000), ("b.com", 500)])
        self.assertEqual(scan["hosts"], 4)

    def test_a_count_only_scan_block_survives_a_thinner_run(self):
        old = {"hosts": 18, "verdicts": {"claimed": 18}}
        new = {"hosts": 2, "verdicts": {"unverifiable": 2},
               "rows": [{"host": "a", "verdict": "unverifiable"}, {"host": "b", "verdict": "unverifiable"}]}
        self.assertEqual(field_cnames.merge_scans(old, new), old)


if __name__ == "__main__":
    unittest.main()
