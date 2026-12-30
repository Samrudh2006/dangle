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
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


class RetakeProseGuard(unittest.TestCase):
    """check_retake_prose.py must refuse a page whose sentence disagrees with the retake record."""

    def test_a_sentence_that_disagrees_with_the_record_is_refused(self):
        """check_retake_prose.py must refuse a page number that the record does not say."""
        guard = load("check_retake_prose")
        with open(guard.PAGE, encoding="utf-8") as fh:
            original = fh.read()
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            code = guard.main(["--page", guard.PAGE, "--record", guard.RECORD])
        self.assertEqual(code, 0, "the committed page and record do not agree, so this case proves nothing")
        # Break a number the record actually states, in a copy of the page: a number the guard does not
        # read would prove nothing, which is what the first attempt at this case did.
        import json as _json
        import re as _re
        with open(guard.RECORD, encoding="utf-8") as fh:
            record = _json.load(fh)
        stated = []
        def walk(node):
            if isinstance(node, dict):
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
            elif isinstance(node, int) and not isinstance(node, bool):
                stated.append(node)
        walk(record)
        target = next((str(n) for n in stated
                       if n > 2 and _re.search(r"(?<![\d,])%d(?![\d,])" % n, original)), "")
        self.assertTrue(target, "no number the record states appears in the page, so this case proves nothing")
        broken = _re.sub(r"(?<![\d,])%s(?![\d,])" % target, str(int(target) + 1), original, count=1)
        self.assertNotEqual(broken, original, "the mutation did not change the page")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "facts.html")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(broken)
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = guard.main(["--page", path, "--record", guard.RECORD])
        self.assertEqual(code, 1, "the retake-prose guard accepted a page that disagrees with its record")


if __name__ == "__main__":
    unittest.main()
