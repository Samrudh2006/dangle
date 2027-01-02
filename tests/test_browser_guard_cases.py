"""The three guards that drive a browser: the decision has to fail without one.

check_grid_display, check_console_offline and check_theme_control were the last guards in the gate with
no case that had ever made them fail. Their decisions lived inside main(), behind a headless browser, so
the only way to reach a refusal was a broken page in a real browser - expensive enough that nobody wrote
one. Two of them now keep the decision in a function of the measurement, and these cases hand those
functions a broken measurement:

  a grid flattened to display:block at 1440, a measurement with no grid at all, and a page where
    nothing was found to check;
  a console that left its run button enabled with nothing behind it, and one whose status does not
    name what failed or does not say that nothing was sent.

The theme guard keeps its browser case, because what it checks is a control's behaviour in the browser
and there is nothing to hand it: a page that declares the dark palette with no control on it is served
from a temp directory and the guard must refuse it. That one costs a few seconds and it is the only
case in the gate that drives Chrome for a refusal.
"""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_console_offline  # noqa: E402
import check_grid_display  # noqa: E402
import check_theme_control  # noqa: E402

GOOD_SEEN = {"status": "Nothing was sent anywhere. The runtime did not arrive: pip install dangle",
             "disabled": True, "out": "nothing to send"}


def run(call):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = call()
    return code, out.getvalue()


class Layout(unittest.TestCase):
    def test_a_flattened_grid_is_refused(self):
        problems = check_grid_display.layout_problems(
            {"rows_checked": 40, "grids": 31, "flat": [{"cls": "grid", "children": 4}]})
        self.assertTrue(problems, "a grid computing to display:block was accepted")
        self.assertIn("display:block", problems[0])

    def test_a_measurement_with_no_grid_is_refused(self):
        problems = check_grid_display.layout_problems({"rows_checked": 40, "grids": 0, "flat": []})
        self.assertTrue(problems, "a page with no grid was accepted")
        self.assertIn("single column", problems[0])

    def test_a_measurement_that_found_nothing_is_refused(self):
        problems = check_grid_display.layout_problems({"rows_checked": 0, "grids": 0, "flat": []})
        self.assertTrue(any("examined nothing" in p for p in problems), problems)

    def test_the_real_measurement_shape_is_accepted(self):
        self.assertEqual(check_grid_display.layout_problems(
            {"rows_checked": 40, "grids": 31, "flat": []}), [])


class OfflineConsole(unittest.TestCase):
    def test_an_enabled_run_button_is_refused(self):
        seen = dict(GOOD_SEEN, disabled=False)
        failures = check_console_offline.scenario_failures(
            "no runtime", seen, "runtime", "network")
        self.assertTrue(failures, "a console that left the run button enabled was accepted")
        self.assertIn("still enabled", failures[0])

    def test_a_status_that_does_not_name_the_failure_is_refused(self):
        seen = dict(GOOD_SEEN, status="Nothing was sent anywhere. pip install dangle")
        failures = check_console_offline.scenario_failures(
            "no runtime", seen, "runtime", "network")
        self.assertTrue(any("does not name what failed" in f for f in failures), failures)

    def test_a_status_that_does_not_say_nothing_was_sent_is_refused(self):
        seen = dict(GOOD_SEEN, status="The runtime did not arrive: pip install dangle")
        failures = check_console_offline.scenario_failures(
            "no runtime", seen, "runtime", "network")
        self.assertTrue(any("nothing was sent" in f for f in failures), failures)

    def test_a_console_that_blames_the_network_is_refused(self):
        seen = dict(GOOD_SEEN, status=GOOD_SEEN["status"] + " the network refused the request")
        failures = check_console_offline.scenario_failures(
            "no runtime", seen, "runtime", "network")
        self.assertTrue(any("blames something that did not fail" in f for f in failures), failures)

    def test_the_real_scenario_shape_is_accepted(self):
        self.assertEqual(check_console_offline.scenario_failures(
            "no runtime", GOOD_SEEN, "runtime", "network"), [])


class ThemeControl(unittest.TestCase):
    def test_a_palette_with_no_control_is_refused(self):
        """The one case here that drives Chrome: a page with the dark palette and nothing to click."""
        if not shutil.which(os.environ.get("CHROME", "google-chrome")):
            self.skipTest("no headless Chrome on this box")
        home = mkcase()
        with open(os.path.join(home, "bare.html"), "w", encoding="utf-8") as fh:
            fh.write("<!doctype html><html data-theme=\"dark\"><body><p>no control here</p>"
                     "</body></html>")
        with unittest.mock.patch.object(check_theme_control, "DOCS", home):
            code, printed = run(check_theme_control.main)
        self.assertNotEqual(code, 0, "a palette with no control was accepted: %s" % printed)


if __name__ == "__main__":
    unittest.main()
