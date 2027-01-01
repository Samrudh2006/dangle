"""The hover guard's verdict, held to a control that does not move and one that does.

The guard drives a real pointer in headless Chrome, which is the only way to see what a reader sees -
and the only way to write a case that never runs on a box without a browser. So the decision is a pure
function, hover_problems(), and these cases hand it the two measurements that matter: a control whose
computed styles are identical at rest and under the pointer, which must be refused, and one whose
styles moved, which must pass. Measured 2027-01-01 on this page's own button: eleven properties read,
none of them different, which is the fault the guard exists for.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_hover_change  # noqa: E402


def row(changed, kind="hover", name="Use now (a.btn)", state="measured"):
    return {"name": name, "state": state, "kind": kind, "changed": changed,
            "compared": check_hover_change.PROPS}


class HoverChange(unittest.TestCase):
    def test_a_control_that_computes_the_same_styles_is_refused(self):
        problems = check_hover_change.hover_problems([row({})])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("reader sees no change", problems[0])
        self.assertIn("hover", problems[0])

    def test_a_control_whose_background_moves_is_accepted(self):
        moved = {"background-color": ("rgb(20, 20, 14)", "rgb(138, 47, 29)")}
        self.assertEqual(check_hover_change.hover_problems([row(moved)]), [])

    def test_a_control_whose_transform_moves_is_accepted(self):
        """The value may be carried by any property a reader can see; reading one and calling the
        control static is how an instrument invents a fault."""
        moved = {"transform": ("none", "matrix(1, 0, 0, 1, 0, -1)")}
        self.assertEqual(check_hover_change.hover_problems([row(moved)]), [])

    def test_a_control_that_could_not_be_measured_is_refused(self):
        problems = check_hover_change.hover_problems([row({}, state="missing")])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("could not be measured", problems[0])

    def test_a_run_that_measured_nothing_is_refused(self):
        problems = check_hover_change.hover_problems([])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("examined nothing", problems[0])

    def test_the_property_list_is_wide_enough_to_see_a_fill_and_a_movement(self):
        for prop in ("background-color", "color", "transform", "outline-color", "box-shadow"):
            self.assertIn(prop, check_hover_change.PROPS,
                          "the instrument does not read %s, so a change there would score as none"
                          % prop)


if __name__ == "__main__":
    unittest.main()
