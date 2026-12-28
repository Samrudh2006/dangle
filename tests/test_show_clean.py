#!/usr/bin/env python3
"""A decided host that is not a finding still has a reason, and probe's answer is that reason.

Measured 2026-12-29: `dangle probe herokuapp.com` printed "1 clean" and nothing about the zone root
the engine had just recognised - so the command that asks "would a record pointing here be
claimable?" answered with a count.
"""
from __future__ import annotations

import unittest

from dangle import cli, report


def doc(verdict, reason):
    return {
        "version": "1.0.0",
        "finished_at": "2026-12-29T00:00:00Z",
        "results": [{"host": "herokuapp.com", "verdict": verdict, "reason": reason,
                     "provider": None, "dns": {"hops": [], "target": "herokuapp.com"},
                     "evidence": {}}],
        "summary": {"hosts_checked": 1, "findings": 0, "candidates": 0, "unverifiable": 0,
                    "dead_cnames": 0, "claimed": 0, "not_a_candidate": 1, "unresolved": 0},
    }


class ShowClean(unittest.TestCase):
    def test_the_reason_is_shown_when_asked_for(self):
        text = report.render_text(doc("not_a_candidate", "the name is the provider's own zone root"),
                                  show_clean=True)
        self.assertIn("DECIDED (1)", text)
        self.assertIn("the name is the provider's own zone root", text)

    def test_nothing_is_added_by_default(self):
        text = report.render_text(doc("not_a_candidate", "the name is the provider's own zone root"))
        self.assertNotIn("DECIDED", text)

    def test_probe_asks_for_it_and_check_does_not(self):
        probe = cli.build_parser().parse_args(["probe", "acme.herokuapp.com"])
        check = cli.build_parser().parse_args(["check", "example.com"])
        self.assertTrue(probe.show_clean)
        self.assertFalse(check.show_clean)


if __name__ == "__main__":
    unittest.main()
