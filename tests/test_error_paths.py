"""A wrong input gets a sentence a person can act on, not a stack trace.

Two things were wrong and both were in the output rather than the engine: a
mistyped path crashed with a traceback, and a run where nothing could be resolved
still ended with "a clean run is the normal result". The second is the worse one,
because it reads as a pass.
"""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from dangle import cli, engine, report


def _summary(**kw):
    base = {"hosts_checked": 1, "findings": 0, "candidates": 0, "unverifiable": 0,
            "dead_cnames": 0, "claimed": 0, "not_a_candidate": 0, "unresolved": 0}
    base.update(kw)
    return base


def _text(summary):
    doc = {"schema": 1, "tool": "dangle", "version": "test", "summary": summary,
           "results": [{"host": "a.example.com", "verdict": "unresolved"}]}
    return report.render_text(doc)


class ErrorPathTests(unittest.TestCase):
    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_a_missing_host_file_is_named_not_raised(self):
        code, _, err = self._run(["check", "--from-file", "/tmp/definitely-not-here-9d2f.txt"])
        self.assertEqual(code, 2)
        self.assertIn("cannot read /tmp/definitely-not-here-9d2f.txt", err)
        self.assertNotIn("Traceback", err)

    def test_a_missing_fingerprint_file_is_named_not_raised(self):
        code, _, err = self._run(["fingerprints", "--verify", "--fingerprints",
                                  "/tmp/definitely-not-here-9d2f.json"])
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)
        self.assertNotIn("Traceback", err)

    def test_a_fingerprint_file_with_no_entries_is_refused(self):
        # It would decide nothing, and a run that decides nothing still prints
        # "no dangling records found" - the one answer that must never be an accident.
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump({"generated_at": "2026-12-28"}, fh)
            path = fh.name
        try:
            with self.assertRaises(ValueError) as ctx:
                engine.load_fingerprints(path)
            self.assertIn("no fingerprint entries", str(ctx.exception))
            code, _, err = self._run(["check", "blog.example.com", "--fingerprints", path])
            self.assertEqual(code, 2)
            self.assertIn("no fingerprint entries", err)
        finally:
            os.unlink(path)

    def test_the_shipped_database_loads(self):
        self.assertTrue(engine.load_fingerprints()["entries"])


class DroppedInputTests(unittest.TestCase):
    """A run over part of its input says so where the reader is looking."""

    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_a_bad_line_is_reported_even_when_quiet(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
            fh.write("blog.example.com\nhello world\n")
            path = fh.name
        try:
            # --timeout 0 leaves the one real host unresolved, which is exit 3 on its
            # own (nothing decided); the note is what this test is about.
            code, out, err = self._run(["check", "--from-file", path, "--quiet", "--timeout", "0"])
            self.assertEqual(code, 3)
            self.assertIn("1 input was not checked", out)
            self.assertIn("a hostname cannot contain a space", out)
            self.assertEqual(err, "")
        finally:
            os.unlink(path)

    def test_the_document_carries_what_was_dropped(self):
        doc = report.to_document([{"host": "a.example.com", "verdict": "claimed"}],
                                 {"skipped_inputs": [{"value": "hello world",
                                                      "problem": "a hostname cannot contain a space"}]})
        self.assertEqual(doc["skipped_inputs"][0]["value"], "hello world")
        self.assertIn("not checked", report.render_text(doc))

    def test_a_clean_document_has_no_note(self):
        doc = report.to_document([{"host": "a.example.com", "verdict": "claimed"}], {})
        self.assertNotIn("not checked", report.render_text(doc))


class CleanRunSentenceTests(unittest.TestCase):
    def test_a_run_where_nothing_resolved_does_not_call_itself_clean(self):
        text = _text(_summary(unresolved=1))
        self.assertIn("says nothing about it", text)
        self.assertNotIn("clean run is the normal result", text)

    def test_undecided_hosts_are_named_as_undecided(self):
        text = _text(_summary(unverifiable=2, claimed=1))
        self.assertIn("2 hosts could not be decided either way", text)
        self.assertNotIn("clean run is the normal result", text)

    def test_a_fully_decided_run_keeps_the_normal_sentence(self):
        text = _text(_summary(claimed=1))
        self.assertIn("A clean run is the normal result.", text)

    def test_a_finding_is_still_a_finding(self):
        text = _text(_summary(findings=1, unresolved=3))
        self.assertNotIn("No dangling records found", text)


if __name__ == "__main__":
    unittest.main()
