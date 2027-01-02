"""A page whose figure disagrees with the benchmark has to be refused, by the figure.

check_page.py compares every number the page states with the file that produced it. Its only case
asserted that the shipped page agrees with the benchmark, which proves the guard accepts a consistent
page and says nothing about whether it can refuse an inconsistent one.

The case copies the real page and moves one figure - the "targets found" count, which the guard looks
for as an exact fragment built from the benchmark - and requires the refusal to name that figure. The
fragment is computed from bench/metrics.json the same way the guard computes it, so the case cannot
drift from the page it is testing: if the benchmark moves, the fragment moves with it. The mutation is
asserted to have landed, and the mutated value is asserted to be absent from the copy, so the case
cannot pass by handing the guard a page it never changed.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_page  # noqa: E402

PAGE = os.path.join(ROOT, "docs", "index.html")


def benchmark():
    with open(check_page.METRICS, encoding="utf-8") as fh:
        bench = json.load(fh)["data"]["results"]
    sens = bench["sensitivity"]
    dangle = next(t for t in sens["tools"] if t["tool"] == "dangle")
    return dangle["reported"], sens["labelled_positives"]


def page_with_a_moved_figure() -> str:
    """The real page, with the targets-found count moved by two."""
    found, of = benchmark()
    shown = "%d</b><span>of %d" % (found, of)
    wrong = "%d</b><span>of %d" % (found - 2, of)
    with open(PAGE, encoding="utf-8") as fh:
        page = fh.read()
    assert shown in page, "the figure the guard looks for is not on the shipped page"
    moved = page.replace(shown, wrong, 1)
    assert wrong in moved and shown not in moved, "the mutation did not land"
    path = os.path.join(mkcase(), "index.html")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(moved)
    return path


def run(guard, page: str):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = guard.main(["--page", page])
    return code, out.getvalue()


class PageNumbers(unittest.TestCase):
    def test_a_figure_that_moved_is_refused_by_name(self):
        code, printed = run(check_page, page_with_a_moved_figure())
        self.assertNotEqual(code, 0, "a page whose figure moved was accepted: %s" % printed)
        self.assertIn("targets found", printed)

    def test_the_shipped_page_is_accepted(self):
        code, printed = run(check_page, PAGE)
        self.assertEqual(code, 0, printed)


if __name__ == "__main__":
    unittest.main()
