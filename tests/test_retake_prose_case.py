"""The re-take sentence has to be the record's, and a verdict the page omits has to be refused.

check_retake_prose.py holds the one sentence where a reader meets the re-take against
bench/data/negative-retake.json. Before it existed, changing the record left the sentence drifting in
silence - the failure check_page_prose exists for elsewhere, in the one paragraph nothing compared.

The cases copy the real page and the real record, because the fragments are the real ones: a fixture
invented here would prove the guard agrees with a sentence nobody ships. The record is then given a verdict
the page does not mention, and the page is stripped of one it does.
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

import check_retake_prose  # noqa: E402

RECORD = os.path.join(ROOT, "bench", "data", "negative-retake.json")
PAGE = os.path.join(ROOT, "docs", "facts.html")


def fixture(record_change=None, page_change=None):
    """(page path, record path) copied from the real ones, with one of them changed."""
    folder = mkcase()
    page = os.path.join(folder, "facts.html")
    record = os.path.join(folder, "negative-retake.json")
    shutil.copy(PAGE, page)
    with open(RECORD, encoding="utf-8") as fh:
        doc = json.load(fh)
    if record_change:
        record_change(doc)
    with open(record, "w", encoding="utf-8", newline="") as fh:
        json.dump(doc, fh)
    if page_change:
        with open(page, encoding="utf-8") as fh:
            text = fh.read()
        with open(page, "w", encoding="utf-8", newline="") as fh:
            fh.write(page_change(text))
    return page, record


def run(guard, page, record):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = guard.main(["--page", page, "--record", record])
    return code, out.getvalue()


class RetakeProse(unittest.TestCase):
    def test_the_real_page_and_record_are_accepted(self):
        code, printed = run(check_retake_prose, PAGE, RECORD)
        self.assertEqual(code, 0, printed)

    def test_a_verdict_in_the_record_the_page_does_not_mention_is_refused(self):
        def add_verdict(doc):
            doc.setdefault("after", {})["a_verdict_the_page_never_mentions"] = 7
        page, record = fixture(record_change=add_verdict)
        code, printed = run(check_retake_prose, page, record)
        self.assertNotEqual(code, 0, "a verdict the page hides was accepted: %s" % printed)
        self.assertIn("a_verdict_the_page_never_mentions", printed)

    def test_a_sentence_that_moved_away_from_the_record_is_refused(self):
        # The page says "217 to 212" for not_a_candidate; the record is changed so the sentence is stale.
        def shift(doc):
            doc["after"]["not_a_candidate"] = doc["after"].get("not_a_candidate", 0) + 3
        page, record = fixture(record_change=shift)
        code, printed = run(check_retake_prose, page, record)
        self.assertNotEqual(code, 0, "a sentence that no longer matches the record was accepted: %s" % printed)

    def test_a_record_with_no_counts_is_refused_rather_than_passing(self):
        page, record = fixture(record_change=lambda doc: (doc.pop("before", None), doc.pop("after", None)))
        code, printed = run(check_retake_prose, page, record)
        self.assertNotEqual(code, 0, "a record carrying no counts was accepted: %s" % printed)

    def test_a_path_on_another_drive_is_reported_rather_than_raising(self):
        # Windows puts the runner's workspace on D: and the temp directory on C:, and os.path.relpath
        # raises across drives - so the branch that reports a missing record crashed instead of reporting
        # it, on both Windows legs at 69aa36f. A message about a path must not be able to do that.
        import unittest.mock as mock
        with mock.patch.object(check_retake_prose.os.path, "relpath", side_effect=ValueError("mounts")):
            self.assertEqual(check_retake_prose.show("C:\\temp\\record.json"), "C:\\temp\\record.json")

    def test_a_missing_record_is_refused(self):
        code, printed = run(check_retake_prose, PAGE, os.path.join(mkcase(), "absent.json"))
        self.assertNotEqual(code, 0, "a missing record was accepted: %s" % printed)


if __name__ == "__main__":
    unittest.main()
