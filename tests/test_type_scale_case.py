"""The console's type scale, held to four sizes and a 1.10x step - proved on the old scale too.

The page set 30/16/14/13/12 before 2 January. Handing that same measurement to the guard is the
cheapest proof that the guard can refuse the thing it was written for, and that the refusal names the
13px element rather than reporting a count.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_type_scale  # noqa: E402


def seen(*pairs):
    return [{"key": k, "size": s, "weight": "400", "family": "mono"} for k, s in pairs]


def all_roles(extra=()):
    """One element per role, at the size the scale says, plus anything a case wants to add."""
    base = [("h1", 30), ("p.lede", 16), (".brand", 16), ("#out", 14), ("#in", 14), ("button", 14),
            (".status", 12), (".back", 12), (".hint", 12), (".limits h2", 12), ("footer", 12),
            (".term-bar", 12)]
    return seen(*(base + list(extra)))


class TypeScale(unittest.TestCase):
    def test_the_current_four_size_scale_passes(self):
        self.assertEqual(check_type_scale.scale_problems(all_roles()), [])

    def test_the_old_scale_is_refused_and_the_thirteen_is_named(self):
        """13px on the status pill is what the page shipped before the change, and 13/14 is a 1.077x step."""
        problems = check_type_scale.scale_problems(all_roles([(".status", 13)]))
        self.assertTrue(problems, "a 13px caption passed the four-size guard")
        text = " ".join(problems)
        self.assertIn(".status", text)
        self.assertIn("13px", text)

    def test_an_element_outside_the_scale_is_an_unowned_role(self):
        problems = check_type_scale.scale_problems(all_roles([("p.aside", 11)]))
        self.assertTrue(problems, "an 11px element passed as if it had a role")
        self.assertIn("p.aside", " ".join(problems))
        self.assertIn("outside the four-size scale", " ".join(problems))

    def test_a_missing_role_is_refused(self):
        """Losing every caption is losing a role, not a tidier page - so the guard says which one."""
        no_captions = [s for s in all_roles() if s["size"] != 12]
        problems = check_type_scale.scale_problems(no_captions)
        self.assertTrue(problems, "the page lost every caption and the guard agreed")
        self.assertIn("caption", " ".join(problems))

    def test_nothing_measured_is_not_a_pass(self):
        self.assertTrue(check_type_scale.scale_problems([]))


if __name__ == "__main__":
    unittest.main()
