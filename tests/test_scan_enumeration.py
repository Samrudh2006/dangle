#!/usr/bin/env python3
"""A scan that found no names says whether that is a zero or a refusal.

The record has kept these apart since 2026-12-28; the line a person reads did not, and said "the
certificate sources returned no names" whether one answered with nothing or both refused. Measured
2026-12-29 on dangle-empty-test.example, where certspotter answered 403 and crt.sh answered empty:
the run is a measured zero, and the note says which source was missing.
"""
from __future__ import annotations

import unittest

from dangle import cli


class RefusedDomains(unittest.TestCase):
    def test_every_source_refusing_is_undecided(self):
        rows = [{"domain": "a.example", "source": "crt.sh", "ok": False, "status": 429},
                {"domain": "a.example", "source": "certspotter", "ok": False,
                 "error": "timeout"}]
        out = cli._refused_domains(["a.example"], rows)
        self.assertEqual(len(out), 1)
        self.assertIn("crt.sh status 429", out[0][1])
        self.assertIn("certspotter timeout", out[0][1])

    def test_one_answer_beside_one_refusal_is_a_measured_zero(self):
        rows = [{"domain": "b.example", "source": "crt.sh", "ok": True, "count": 0},
                {"domain": "b.example", "source": "certspotter", "ok": False, "status": 403}]
        self.assertEqual(cli._refused_domains(["b.example"], rows), [])

    def test_a_domain_that_was_never_asked_is_not_undecided(self):
        self.assertEqual(cli._refused_domains(["c.example"], []), [])


if __name__ == "__main__":
    unittest.main()
