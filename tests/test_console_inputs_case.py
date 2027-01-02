"""The console's proof has to be a proof, and the guard has to refuse a record that is not one.

check_console_inputs.py is the guard on the record bench/console_inputs.py writes by driving the live page in
a real browser. The console is the only part of dangle a stranger runs with their own data, so "the result is
a function of the input" needs a measurement in the repository and a guard that fails when it stops being
true. Nothing had ever made this guard fail.

The cases copy the real record - it is a large measured document and inventing one would prove the guard
agrees with a record nobody ships - and break one thing in the copy: the record is absent, it carries one
input instead of several, its inputs produce one verdict between them, a verdict the engine cannot produce
appears, or the console file no longer matches the hash the record was taken against.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_console_inputs  # noqa: E402

RECORD = os.path.join(ROOT, "bench", "data", "console-inputs.json")


def copy(changer=None):
    """The real record, copied, with one thing changed."""
    path = os.path.join(mkcase(), "console-inputs.json")
    shutil.copy(RECORD, path)
    if changer:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        changer(doc)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            json.dump(doc, fh, indent=1)
    return path


def run(guard, record):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = guard.main(["--record", record])
    return code, out.getvalue()


class ConsoleInputs(unittest.TestCase):
    def test_the_real_record_is_accepted(self):
        code, printed = run(check_console_inputs, RECORD)
        self.assertEqual(code, 0, printed)

    def test_a_missing_record_is_refused(self):
        code, printed = run(check_console_inputs, os.path.join(mkcase(), "absent.json"))
        self.assertNotEqual(code, 0, "a missing record was accepted: %s" % printed)

    def test_one_input_is_refused(self):
        code, printed = run(check_console_inputs, copy(lambda doc: doc.__setitem__(
            "inputs", (doc.get("inputs") or [])[:1])))
        self.assertNotEqual(code, 0, "a record with one input was accepted: %s" % printed)
        self.assertIn("at least two", printed)

    def test_inputs_that_produce_one_verdict_are_refused(self):
        def flatten(doc):
            rows = doc.get("inputs") or []
            for row in rows:
                row["verdict"] = rows[0].get("verdict")
        code, printed = run(check_console_inputs, copy(flatten))
        self.assertNotEqual(code, 0, "inputs producing one verdict were accepted: %s" % printed)
        self.assertIn("distinct verdict", printed)

    def test_a_verdict_the_engine_cannot_produce_is_refused(self):
        def plant(doc):
            (doc.get("inputs") or [{}])[0]["verdict"] = "made_up_verdict"
        code, printed = run(check_console_inputs, copy(plant))
        self.assertNotEqual(code, 0, "a verdict the engine cannot produce was accepted: %s" % printed)
        self.assertIn("made_up_verdict", printed)

    def test_a_console_that_changed_after_the_record_is_refused(self):
        code, printed = run(check_console_inputs, copy(lambda doc: doc.__setitem__(
            "console_sha256", "0" * 64)))
        self.assertNotEqual(code, 0, "a record taken against another console was accepted: %s" % printed)
        self.assertIn("console.html", printed)


if __name__ == "__main__":
    unittest.main()
