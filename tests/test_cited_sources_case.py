"""A page that cites a result file nobody can reach has to be refused, not read.

check_cited_sources.py exists for one fault: a page states a number and cites the file that produced
it, and a reader who clones cannot reach that file. Its only case asserted that the shipped pages pass,
which proves the guard accepts a good tree and says nothing about whether it can refuse a citation to
nothing. This case builds a root with one page citing a result-shaped path that is not tracked, and
requires the refusal, by name.

The root is a temp directory with no git repository in it, which is the same thing the guard sees for a
path nobody committed: git ls-files --error-unmatch fails there, so the citation counts as untracked.
The mutation is asserted to have landed - the cited path is in the page the guard reads - so the case
cannot pass by serving the guard a page it never touched.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_cited_sources  # noqa: E402

CITED = "results/no-such-figure.json"


def root_with_a_dangling_citation() -> str:
    """A checkout whose README cites a result file that is not in it."""
    root = mkcase()
    page = os.path.join(root, "README.md")
    with open(page, "w", encoding="utf-8") as fh:
        fh.write("# a page\n\nEvery host is counted in %s, which produced the figure above.\n" % CITED)
    with open(page, encoding="utf-8") as fh:
        assert CITED in fh.read(), "the mutation did not land: the citation is not in the page"
    # docs/index.html is in PAGES, so the guard needs it to exist and be readable.
    os.makedirs(os.path.join(root, "docs"))
    with open(os.path.join(root, "docs", "index.html"), "w", encoding="utf-8") as fh:
        fh.write("<!doctype html><html><body>no citations here</body></html>")
    return root


def run(guard, root: str):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = guard.main(["--root", root])
    return code, out.getvalue()


class CitedSources(unittest.TestCase):
    def test_a_citation_to_a_file_nobody_committed_is_refused(self):
        code, printed = run(check_cited_sources, root_with_a_dangling_citation())
        self.assertNotEqual(code, 0, "a citation to an untracked file was accepted: %s" % printed)
        self.assertIn(CITED, printed)
        self.assertIn("not in the repository", printed)

    def test_a_page_the_guard_cannot_read_is_refused(self):
        """The other branch: a page listed in PAGES that the checkout does not carry."""
        home = mkcase()
        code, printed = run(check_cited_sources, home)
        self.assertNotEqual(code, 0, "a checkout with no pages was accepted: %s" % printed)
        self.assertIn("does not carry it", printed)


if __name__ == "__main__":
    unittest.main()
