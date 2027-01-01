"""The hero's track count, held to the standard's acceptance rather than to the stylesheet.

The design standard reads the grid from the computed grid-template-columns: twelve resolved tracks at
1440, one at 390. A rule inside a media query nobody reaches, or a span that forces implicit tracks,
both look right in the file and compute to something else in the page - which is why the number is
measured in a browser and why the verdict is a pure function that a case can hand a wrong count.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_grid_display  # noqa: E402


class GridTracks(unittest.TestCase):
    def test_nine_tracks_where_the_standard_says_twelve_is_refused(self):
        got = {"tracks:.hero": " ".join(["75px"] * 9)}
        problems = check_grid_display.track_problems(got, 1440)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("9 track(s)", problems[0])
        self.assertIn("12", problems[0])

    def test_twelve_tracks_at_1440_and_one_at_390_are_accepted(self):
        self.assertEqual(check_grid_display.track_problems(
            {"tracks:.hero": " ".join(["75px"] * 12)}, 1440), [])
        self.assertEqual(check_grid_display.track_problems(
            {"tracks:.hero": "354px"}, 390), [])

    def test_a_hero_that_was_not_found_is_refused(self):
        problems = check_grid_display.track_problems({}, 1440)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("was not found", problems[0])

    def test_the_display_value_is_not_mistaken_for_the_columns(self):
        """Reading the wrong key compared a track count against the word "grid", which is a check that
        cannot fail for the reason it was written for. Measured 2027-01-01, on the first run of this
        guard after the hero became twelve tracks."""
        problems = check_grid_display.track_problems({".hero": "grid"}, 1440)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("was not found", problems[0])


if __name__ == "__main__":
    unittest.main()
