#!/usr/bin/env python3
"""Two guards that had no case at all: plant the fault in a copy and require the refusal.

A guard that runs and passes has never executed the branch that prints FAIL, so its green says "no fault
found", not "this can find one". These are the first two of the 31 the census counted, and they are the
page ones: a11y and contrast are guards whose failure branch is a page that ships wrong.

The fault is planted in a temporary copy, never in the tracked page, and the guard is pointed at the copy
by replacing the module's own page list. Each test also asserts the mutation changed the bytes, so a test
that silently stopped mutating cannot pass as a test that proved anything.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# On sys.path because one case imports check_all directly rather than through load(). Without it that
# case passed only when an earlier test in the same process had already put scripts/ there, so it
# failed when run alone - and the census, which runs each naming case on its own, reported the guard
# as unproved. Measured 2026-12-31: "ModuleNotFoundError: No module named 'check_all'".
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def load(name):
    path = os.path.join(ROOT, "scripts", name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AccessibilityGuard(unittest.TestCase):
    def test_a_page_with_two_h1s_is_refused(self):
        """check_a11y.py must refuse a page with two h1 headings."""
        guard = load("check_a11y")
        with open(os.path.join(ROOT, "docs", "index.html"), encoding="utf-8") as fh:
            original = fh.read()
        # A second h1 is a real fault a screen reader announces: the outline stops having one top.
        broken = original.replace("<h1>", "<h1>Duplicate</h1><h1>", 1)
        self.assertNotEqual(broken, original, "the mutation did not change the bytes, so it proves nothing")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "index.html")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(broken)
            real = guard.PAGES
            guard.PAGES = [path]
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    code = guard.main([])
            finally:
                guard.PAGES = real
        self.assertEqual(code, 1, "the a11y guard accepted a page with two h1 headings")
        self.assertIn("h1", out.getvalue())


class ContrastGuard(unittest.TestCase):
    def test_a_page_whose_text_is_invisible_is_refused(self):
        """check_contrast.py must refuse text the same colour as the paper it sits on."""
        guard = load("check_contrast")
        source = guard.SOURCES[0]
        rel = source[0]
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            original = fh.read()
        # Text the same colour as the paper it sits on: the lowest ratio a page can have.
        broken = original.replace("--ink:", "--ink: #f7f1e3; --unused:", 1)
        self.assertNotEqual(broken, original, "the mutation did not change the bytes, so it proves nothing")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, os.path.basename(rel))
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(broken)
            real = guard.SOURCES
            guard.SOURCES = [(path, source[1])] + [s for s in guard.SOURCES if s[0] != rel]
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    code = guard.main([])
            finally:
                guard.SOURCES = real
        self.assertEqual(code, 1, "the contrast guard accepted text at the paper's own colour")


class PageWeightGuard(unittest.TestCase):
    """check_page_weight.py must refuse both shapes: a page over its budget, and a bundle that grew
    sideways without changing its total."""

    def run_guard(self, pattern, budget, expected_files, size):
        guard = load("check_page_weight")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "page.html")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("x" * size)
            self.assertGreaterEqual(os.path.getsize(path), size,
                                    "the mutation did not produce the bytes it claims")
            real_budgets, real_record = guard.BUDGETS, guard.RECORD
            guard.BUDGETS = [("a page", path, budget, expected_files)]
            guard.RECORD = os.path.join(tmp, "page-weight.json")
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    code = guard.main(["--write"])
            finally:
                guard.BUDGETS, guard.RECORD = real_budgets, real_record
        return code, out.getvalue()

    def test_a_page_over_its_budget_is_refused(self):
        """check_page_weight.py must refuse a page over its budget."""
        code, out = self.run_guard("page.html", 1000, 1, 2000)
        self.assertEqual(code, 1, "the weight guard accepted a page over its budget")
        self.assertIn("over its 1000-byte budget", out)

    def test_a_bundle_that_grew_sideways_is_refused(self):
        """check_page_weight.py must refuse a bundle whose file count changed."""
        code, out = self.run_guard("page.html", 100_000, 2, 500)
        self.assertEqual(code, 1, "the weight guard accepted a bundle with the wrong file count")
        self.assertIn("expects 2", out)


class MetricsGuard(unittest.TestCase):
    """check_metrics.py must refuse when the builder says the record no longer matches."""

    def test_a_builder_that_disagrees_is_refused(self):
        """check_metrics.py must print FAIL and exit non-zero when build_metrics --check fails."""
        guard = load("check_metrics")

        class Failed:
            returncode = 1
            stdout = "FAIL 123 figures, 23 sources, one figure no longer matches its record\n"
            stderr = ""

        real = guard.subprocess.run
        guard.subprocess.run = lambda *a, **k: Failed()
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                code = guard.main()
        finally:
            guard.subprocess.run = real
        self.assertEqual(code, 1, "the metrics guard accepted a builder that reported a mismatch")
        self.assertIn("FAIL 123 figures", out.getvalue())


class EngineSyncGuard(unittest.TestCase):
    """check_engine_sync.py must refuse when the shipped engine and the package disagree."""

    def test_a_shipped_copy_that_drifted_is_refused(self):
        """check_engine_sync.py must exit non-zero when sync_engine --check fails."""
        guard = load("check_engine_sync")

        class Failed:
            returncode = 1
            stdout = "FAIL docs/engine/dns.py differs from dangle/dns.py\n"
            stderr = ""

        real = guard.subprocess.run
        guard.subprocess.run = lambda *a, **k: Failed()
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                code = guard.main()
        finally:
            guard.subprocess.run = real
        self.assertEqual(code, 1, "the engine-sync guard accepted a drifted shipped copy")
        self.assertIn("differs from", out.getvalue())


class ArtifactOrderGuard(unittest.TestCase):
    """check_workflow_artifact_order.py must refuse an upload of a file no earlier step writes."""

    def test_an_upload_of_an_unwritten_file_is_refused(self):
        """check_workflow_artifact_order.py must refuse an artifact nothing writes."""
        guard = load("check_workflow_artifact_order")
        workflow = """name: ci
on: [push]
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/upload-artifact@v4
        with:
          name: results
          path: |
            results/missing.json
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ci.yml")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(workflow)
            real = guard.WORKFLOWS
            guard.WORKFLOWS = [path]
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    code = guard.main()
            finally:
                guard.WORKFLOWS = real
        self.assertEqual(code, 1, "the artifact guard accepted an upload nothing writes")
        self.assertIn("no earlier step writes it", out.getvalue())


class HeaderSvgGuard(unittest.TestCase):
    """check_header_svg.py must refuse a picture whose big number is not the figure's value."""

    def test_a_drawn_number_that_is_not_the_figure_is_refused(self):
        """check_header_svg.py must refuse a header whose drawn number disagrees with its record."""
        import re
        guard = load("check_header_svg")
        with open(guard.SVG, encoding="utf-8") as fh:
            original = fh.read()
        match = re.search(r'(font-size="38"[^>]*>)\s*(\d[\d,]*)\s*(</text>)', original, re.S)
        self.assertIsNotNone(match, "no big number in the header to change, so this case proves nothing")
        drawn = match.group(2)
        wrong = str(int(drawn.replace(",", "").split()[0]) + 1)
        broken = original[:match.start(2)] + wrong + original[match.end(2):]
        self.assertNotEqual(broken, original, "the mutation did not change the bytes")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "header.svg")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(broken)
            real = guard.SVG
            guard.SVG = path
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    code = guard.main()
            finally:
                guard.SVG = real
        self.assertEqual(code, 1, "the header guard accepted a drawn number that is not the figure")
        self.assertIn(wrong, out.getvalue())


class FlattenedScanGuard(unittest.TestCase):
    """check_flattened_scan.py must refuse a record whose buckets do not add up."""

    def test_buckets_that_do_not_add_up_are_refused(self):
        """check_flattened_scan.py must refuse a record whose buckets disagree with checked."""
        import json as _json
        guard = load("check_flattened_scan")
        with open(guard.RECORD, encoding="utf-8") as fh:
            doc = _json.load(fh)
        name = (doc.get("resolvers") or [None])[0]
        self.assertIsNotNone(name, "the record names no resolver, so this case proves nothing")
        before = doc["per_resolver"][name].get("checked")
        doc["per_resolver"][name]["checked"] = before + 1
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "flattened-scan.json")
            with open(path, "w", encoding="utf-8") as fh:
                _json.dump(doc, fh)
            self.assertNotEqual(_json.load(open(path))["per_resolver"][name]["checked"], before,
                                "the mutation did not change the record")
            real = guard.RECORD
            guard.RECORD = path
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    code = guard.main()
            finally:
                guard.RECORD = real
        self.assertEqual(code, 1, "the flattened-scan guard accepted buckets that do not add up")
        self.assertIn("checked says", out.getvalue())


class RunnerRecordRepair(unittest.TestCase):
    """check_all.py must say when it had to rewrite the record it checks, not repair it silently."""

    def test_a_stale_record_is_reported_as_repaired(self):
        """check_all.py must report a stale runner record rather than quietly rewriting it."""
        import check_all
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "bench", "results"))
            real = check_all.ROOT
            check_all.ROOT = tmp
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    # Values chosen to be obviously synthetic: this case is about whether a write
                    # happened, and a number copied from the real record would go stale the moment the
                    # suite grew - a fixture nobody told it was one.
                    stale = check_all._write_runner_record(7, 3, 2)
                    current = check_all._write_runner_record(7, 3, 2)
            finally:
                check_all.ROOT = real
            written = os.path.exists(os.path.join(tmp, "bench", "results", "runner.json"))
        self.assertTrue(stale, "a stale record was rewritten without saying so")
        self.assertFalse(current, "a current record was reported as rewritten")
        self.assertTrue(written, "the record was reported as written but is not on disk")


if __name__ == "__main__":
    unittest.main()


class GeneratedCommittedGuard(unittest.TestCase):
    """check_generated_committed.py must refuse a split across the generated page copies.

    A real git repository, not a stub: the guard's subject is `git diff --name-only HEAD --` over
    three paths, and a case that replaced that call would prove the guard reacts to a list rather
    than that it can see the split. Three files committed, one of them then edited, and the guard
    pointed at that repository.
    """

    def setUp(self):
        self.tmp = mkcase()
        subprocess.run(["git", "init", "-q"], cwd=self.tmp, check=True)
        for rel in ("facts.html", "site/index.html", "docs/facts.html"):
            path = os.path.join(self.tmp, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("same text\n")
        subprocess.run(["git", "add", "-A"], cwd=self.tmp, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "commit", "-qm", "the three copies"], cwd=self.tmp, check=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_one_copy_changed_and_the_others_not_is_refused(self):
        guard = load("check_generated_committed")
        path = os.path.join(self.tmp, "facts.html")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("different text\n")
        self.assertEqual(subprocess.run(["git", "-C", self.tmp, "diff", "--name-only", "HEAD"],
                                        capture_output=True, text=True).stdout.strip(),
                         "facts.html", "the mutation did not reach the repository")
        original = guard.ROOT
        guard.ROOT = self.tmp
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = guard.main()
        finally:
            guard.ROOT = original
        self.assertNotEqual(code, 0, "the guard passed a split across the generated copies")
        self.assertIn("FAIL", out.getvalue())

    def test_all_three_changed_together_is_allowed(self):
        # The other half of the case: a guard that refused every uncommitted change would be a guard
        # people switch off, so the honest state has to pass.
        guard = load("check_generated_committed")
        for rel in ("facts.html", "site/index.html", "docs/facts.html"):
            with open(os.path.join(self.tmp, rel), "w", encoding="utf-8") as fh:
                fh.write("all three moved\n")
        original = guard.ROOT
        guard.ROOT = self.tmp
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                code = guard.main()
        finally:
            guard.ROOT = original
        self.assertEqual(code, 0)


class ReadmeRowNumbersGuard(unittest.TestCase):
    """check_readme_row_numbers.py must refuse a README row whose number its source does not carry.

    A real repository with a real README and a real source file, because the guard's subject is the
    text of a row against the file that row names: a case that handed it a parsed structure would
    prove it reacts to a list rather than that it can read a table.
    """

    def setUp(self):
        self.tmp = mkcase()
        subprocess.run(["git", "init", "-q"], cwd=self.tmp, check=True)
        os.makedirs(os.path.join(self.tmp, "bench", "results"), exist_ok=True)
        with open(os.path.join(self.tmp, "bench", "results", "runner.json"), "w",
                  encoding="utf-8") as fh:
            fh.write('{"tests": 12}\n')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_readme(self, value):
        with open(os.path.join(self.tmp, "README.md"), "w", encoding="utf-8") as fh:
            fh.write("## Figures\n\n"
                     "| Figure | Value | Read from |\n"
                     "|---|---|---|\n"
                     "| Tests in the suite | %s | `bench/results/runner.json` |\n" % value)

    def test_a_row_stating_a_number_its_source_lacks_is_reported(self):
        guard = load("check_readme_row_numbers")
        self.write_readme("999")
        problems, checked, _notes = guard.check(self.tmp)
        self.assertTrue(checked, "the guard found no rows at all, so this case proves nothing")
        self.assertTrue(problems, "a row claiming 999 over a source that says 12 was accepted")
        self.assertTrue(any("999" in p for p in problems), problems)

    def test_a_one_digit_number_that_drifted_is_still_caught(self):
        # The filter was len(norm(n)) > 1, so every one-digit figure was exempt from the comparison:
        # a row edited 9 -> 8 was accepted while the same row edited 9 -> 77 was caught, and the
        # only tell was the checked count. A one-digit drift is exactly the shape a real drift takes.
        guard = load("check_readme_row_numbers")
        with open(os.path.join(self.tmp, "bench", "results", "runner.json"), "w",
                  encoding="utf-8") as fh:
            fh.write('{"tests": 9}\n')
        self.write_readme("8")
        problems, checked, _notes = guard.check(self.tmp)
        self.assertTrue(checked, "the guard found no rows at all")
        self.assertTrue(problems, "a row claiming 8 over a source that says 9 was accepted")
        self.assertTrue(any("8" in p for p in problems), problems)

    def test_a_one_digit_number_that_matches_is_accepted(self):
        guard = load("check_readme_row_numbers")
        with open(os.path.join(self.tmp, "bench", "results", "runner.json"), "w",
                  encoding="utf-8") as fh:
            fh.write('{"tests": 9}\n')
        self.write_readme("9")
        problems, _checked, _notes = guard.check(self.tmp)
        self.assertEqual([p for p in problems if "Tests in the suite" in p], [])

    def test_a_row_that_matches_its_source_is_accepted(self):
        # The other half: a guard that reports every row is a guard people switch off.
        guard = load("check_readme_row_numbers")
        self.write_readme("12")
        problems, _checked, _notes = guard.check(self.tmp)
        self.assertEqual([p for p in problems if "999" in p or "Tests in the suite" in p], [])


class CommitIdentityRefusal(unittest.TestCase):
    """check_commit_identity.py must refuse with exit 3 in a shallow clone, not exit 1.

    A refusal is not a verdict. Exit 1 says a commit is wrong, which a harness acts on by reverting;
    exit 3 says the check could not read what it needs, which it acts on by fetching. Measured
    2026-12-31: in a --depth 1 clone this refused with exit 1 and a FAIL: prefix, so a sweep could
    not tell it from a red guard. Both branches are proved here, in a real shallow clone.
    """

    def setUp(self):
        self.tmp = mkcase()
        self.source = os.path.join(self.tmp, "source")
        os.makedirs(self.source)
        subprocess.run(["git", "init", "-q"], cwd=self.source, check=True)
        with open(os.path.join(self.source, "a.txt"), "w", encoding="utf-8") as fh:
            fh.write("one\n")
        subprocess.run(["git", "add", "-A"], cwd=self.source, check=True)
        # The identity the guard expects, so the second case exercises the verdict branch rather than
        # the refusal: a repository of "t <t@example.com>" would fail for the right reason at the
        # wrong place, and the case would prove nothing about exit 3.
        subprocess.run(["git", "-c", "user.name=Venkata Satya Samrudh Dwivedula",
                        "-c", "user.email=samrudhdwivedula12@gmail.com",
                        "commit", "-qm", "first"], cwd=self.source, check=True)
        self.shallow = os.path.join(self.tmp, "shallow")
        subprocess.run(["git", "clone", "-q", "--depth", "1",
                        "file://" + self.source, self.shallow], check=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_shallow_clone_refuses_with_exit_three_and_no_fail_prefix(self):
        guard = load("check_commit_identity")
        original = guard.ROOT
        guard.ROOT = self.shallow
        try:
            with contextlib.redirect_stderr(io.StringIO()) as err:
                code = guard.main([])
        finally:
            guard.ROOT = original
        self.assertEqual(code, 3, "a shallow clone must refuse with 3, not 1")
        message = err.getvalue()
        self.assertIn("cannot check", message)
        self.assertNotIn("FAIL:", message)
        self.assertIn("--unshallow", message)

    def test_a_complete_history_is_read_and_passes(self):
        # The other branch: the refusal must not swallow the verdict on a repository it can read.
        guard = load("check_commit_identity")
        original = guard.ROOT
        guard.ROOT = self.source
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                code = guard.main([])
        finally:
            guard.ROOT = original
        self.assertEqual(code, 0)
