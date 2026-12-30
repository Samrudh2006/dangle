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


if __name__ == "__main__":
    unittest.main()
