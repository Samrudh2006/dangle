"""The type scale rule, proved against the scales the pages actually shipped before it.

Both pages carried a cluster at the bottom: the console 30/16/14/13/12 with 14, 13 and 12 inside
1.17x, the landing page nine sizes down to 11.5 with two steps under 1.10x. Handing those exact
measurements to the guard is the cheapest proof that it refuses the thing it was written for, and
that the refusal names the element rather than reporting a count.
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


def console_roles(extra=()):
    """One element per console role at the size the scale says, plus anything a case adds."""
    base = [("h1", 30), ("p.lede", 16), (".brand", 16), ("#out", 14), ("#in", 14), ("button", 14),
            (".status", 12), (".back", 12), (".hint", 12), (".limits h2", 12), ("footer", 12),
            (".term-bar", 12)]
    return seen(*(base + list(extra)))


class TypeScale(unittest.TestCase):
    def test_the_scales_the_pages_ship_now_pass(self):
        self.assertEqual(check_type_scale.scale_problems(console_roles(),
                                                         check_type_scale.ROLES), [])
        # the landing page's scale after the 13-to-14 change, 256 elements measured 2027-01-02
        self.assertEqual(check_type_scale.scale_problems(
            seen(("h1", 46), ("h2", 30), ("h3", 24), ("p", 20), ("p", 16), ("td", 14), ("p.note", 12))),
            [])

    def test_the_console_scale_before_the_change_is_refused(self):
        """13px on the status pill is what the console shipped, and 13/14 is a 1.077x step."""
        problems = check_type_scale.scale_problems(console_roles([(".status", 13)]),
                                                   check_type_scale.ROLES)
        self.assertTrue(problems, "a 13px caption passed the step rule")
        text = " ".join(problems)
        self.assertIn("14px to 13px", text)
        self.assertIn("1.077", text)

    def test_the_landing_page_scale_before_the_change_is_refused(self):
        """Nine sizes with 14/13/12 inside 1.17x: the cluster the change existed to remove."""
        problems = check_type_scale.scale_problems(
            seen(("h1", 46), ("h2", 30), ("h3", 24), ("p", 20), ("p", 16), ("td", 14), ("td", 13),
                 ("p.note", 12), ("span.stage", 11.5)))
        text = " ".join(problems)
        self.assertTrue(problems, "the nine-size landing scale passed")
        self.assertIn("14px to 13px", text)
        self.assertIn("11.5px", text)

    def test_text_below_the_floor_is_named_not_counted(self):
        problems = check_type_scale.scale_problems(
            seen(("h1", 46), ("p", 16), ("td", 14), ("span.stage", 11.5)))
        text = " ".join(problems)
        self.assertIn("below the 12px floor", text)
        self.assertIn("span.stage", text)

    def test_a_missing_role_is_refused(self):
        """Losing every caption is losing a role, not a tidier page - so the guard says which one."""
        no_captions = [s for s in console_roles() if s["size"] != 12]
        problems = check_type_scale.scale_problems(no_captions, check_type_scale.ROLES)
        self.assertTrue(problems, "the console lost every caption and the guard agreed")
        self.assertIn("caption", " ".join(problems))

    def test_nothing_measured_is_not_a_pass(self):
        self.assertTrue(check_type_scale.scale_problems([]))

    def test_the_step_count_is_reported_not_asserted(self):
        """The rule is the step and the floor, never a count: six sizes and nine both pass when the
        steps hold, which is what stops the next person weakening the guard for an eighth size."""
        six = seen(("h1", 46), ("h2", 30), ("h3", 24), ("p", 20), ("p", 16), ("td", 14), ("p", 12))
        eight = seen(("h1", 60), ("h2", 46), ("h3", 34), ("h4", 26), ("p", 20), ("p", 16),
                     ("td", 14), ("p", 12))
        self.assertEqual(check_type_scale.scale_problems(six), [])
        self.assertEqual(check_type_scale.scale_problems(eight), [])
        self.assertEqual(len(check_type_scale.page_scale(six)["sizes"]), 7)
        self.assertEqual(len(check_type_scale.page_scale(eight)["sizes"]), 8)


if __name__ == "__main__":
    unittest.main()
