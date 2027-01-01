"""A guard that never read the page must say so with a code, not only with a sentence.

Three guards drive the built page in headless Chrome. Each had a way to end without a verdict, and
each way said the wrong thing:

  check_grid_display   printed "this is not a layout verdict - nothing about the layout was measured"
                       and returned 1, which is the code for a layout that failed;
  check_console_offline, check_theme_control   had no instrument check at all, so a box without Chrome
                       died in a traceback, which is a red gate that reads exactly like a broken page.

A red gate for a flaky socket or a missing browser is how people learn to ignore red, so the code for
"cannot decide" is now the fleet's 3, and a missing browser is 77 (the sweep's older name for the same
thing) - the same pair check_grid_display already used for its missing instrument. These cases take the
paths a browser-less box takes, without needing a browser: the instrument check is answered by patching
it, and the never-read path is called directly. The last case is the one that would have caught the
original fault: the sentence says it is not a verdict, so the code must not be a failure.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_console_offline  # noqa: E402
import check_grid_display  # noqa: E402
import check_theme_control  # noqa: E402


def run(call):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = call()
    return code, out.getvalue()


class MissingInstrument(unittest.TestCase):
    def test_grid_display_without_a_browser_cannot_decide(self):
        with mock.patch.object(check_grid_display, "instrument_available", return_value=False):
            code, printed = run(check_grid_display.main)
        self.assertEqual(code, 77, printed)
        self.assertIn("UNEXERCISED", printed)

    def test_console_offline_without_a_browser_cannot_decide(self):
        with mock.patch.object(check_console_offline, "instrument_available", return_value=False):
            code, printed = run(check_console_offline.main)
        self.assertEqual(code, 77, printed)
        self.assertIn("UNEXERCISED", printed)

    def test_theme_control_without_a_browser_cannot_decide(self):
        with mock.patch.object(check_theme_control, "instrument_available", return_value=False):
            code, printed = run(check_theme_control.main)
        self.assertEqual(code, 77, printed)
        self.assertIn("UNEXERCISED", printed)


class NeverRead(unittest.TestCase):
    def test_a_page_the_browser_never_read_is_not_a_layout_failure(self):
        """The guard's own words: "this is not a layout verdict". The code has to agree."""
        code, printed = run(lambda: check_grid_display.could_not_check(1, "socket closed twice"))
        self.assertIn("not a layout verdict", printed)
        self.assertEqual(code, 3, "a page that was never read was reported as a layout failure")
        self.assertNotEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
