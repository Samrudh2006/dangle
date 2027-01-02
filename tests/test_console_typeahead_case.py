"""The type-ahead guard refuses a lost keystroke and an enabled button, and passes a page that holds both.

A field that accepts input and silently drops it is worse than a spinner, because the reader believes
they have been heard. The cases hand the guard the two ways that goes wrong - the value lost when the
engine reports ready, and the run button live before the runtime can answer - plus a silent wait.

The guard is named in full here rather than aliased on import: check_self_tests reads the class body
for the guard's module name, and an alias hides it. That is how this case was invisible to the census
on 2027-01-02 while it was sitting in the tree passing.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_console_typeahead  # noqa: E402

TYPED = check_console_typeahead.TYPED
GOOD_BEFORE = {"typed": TYPED, "status_before_ready": "starting a Python runtime in this tab",
               "run_disabled_while_booting": True}
GOOD_AFTER = {"value": TYPED, "run_disabled": False, "status": "engine ready - dangle 1.0.0"}


class TypeAhead(unittest.TestCase):
    def test_a_page_that_holds_the_keystroke_passes(self):
        self.assertEqual(check_console_typeahead.problems(GOOD_BEFORE, GOOD_AFTER), [])

    def test_a_keystroke_lost_when_the_engine_ready_is_refused(self):
        lost = dict(GOOD_AFTER, value="dangle-nfott6n9oi1u.herokuapp.com")
        found = check_console_typeahead.problems(GOOD_BEFORE, lost)
        self.assertTrue(found, "the text typed during boot vanished and the guard agreed")
        self.assertIn("lost", " ".join(found))

    def test_a_live_button_before_the_runtime_is_refused(self):
        found = check_console_typeahead.problems(
            dict(GOOD_BEFORE, run_disabled_while_booting=False), GOOD_AFTER)
        self.assertTrue(found, "the run button was live during boot and the guard agreed")
        self.assertIn("before the engine is ready", " ".join(found))

    def test_a_silent_wait_is_refused(self):
        found = check_console_typeahead.problems(
            dict(GOOD_BEFORE, status_before_ready="  "), GOOD_AFTER)
        self.assertTrue(found, "the page said nothing while booting and the guard agreed")
        self.assertIn("status pill", " ".join(found))

    def test_a_disabled_field_is_refused(self):
        """The affordance is the point: a reader who cannot type during the wait has three seconds of
        nothing to do, and a field that looks live but refuses input is worse."""
        found = check_console_typeahead.problems(dict(GOOD_BEFORE, field_disabled=True), GOOD_AFTER)
        self.assertTrue(found, "the field was disabled during boot and the guard agreed")
        self.assertIn("cannot type", " ".join(found))

    def test_a_missing_field_is_named(self):
        found = check_console_typeahead.problems({"error": "no #host field on the page"}, GOOD_AFTER)
        self.assertEqual(found, ["no #host field on the page"])


if __name__ == "__main__":
    unittest.main()
