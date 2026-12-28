"""The merge that keeps a throttled run from shrinking the record.

Three overwrite defects hit bench/field_cnames.py in one night, and each was fixed after it
had already damaged the record: a refused run wrote zeros over the totals, a scan with
nothing to scan wrote over the precision block, and a re-run that enumerated fewer names
replaced a fuller block and moved the rate from 36.8 to 42.6 per thousand. These tests pin
the third.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))

import field_cnames  # noqa: E402


def block(domain, hosts, into=0):
    return {"domain": domain, "hosts": hosts, "hosts_into_a_provider": into,
            "hosts_with_a_cname": hosts, "providers": []}


class MergeBlocksTest(unittest.TestCase):
    def test_a_fuller_previous_block_survives_a_thin_rerun(self):
        out = field_cnames.merge_blocks([block("a.com", 1000, 10)], [block("a.com", 200, 2)])
        self.assertEqual(out, [block("a.com", 1000, 10)])

    def test_a_fuller_rerun_replaces_the_previous_block(self):
        out = field_cnames.merge_blocks([block("a.com", 200, 2)], [block("a.com", 1000, 10)])
        self.assertEqual(out, [block("a.com", 1000, 10)])

    def test_domains_are_kept_together_and_sorted(self):
        out = field_cnames.merge_blocks([block("b.com", 10)], [block("a.com", 5)])
        self.assertEqual([b["domain"] for b in out], ["a.com", "b.com"])

    def test_a_block_without_a_domain_is_ignored(self):
        out = field_cnames.merge_blocks([{"hosts": 5}], [block("a.com", 1)])
        self.assertEqual([b["domain"] for b in out], ["a.com"])


if __name__ == "__main__":
    unittest.main()
