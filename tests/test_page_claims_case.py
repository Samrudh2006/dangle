"""A sentence about a limit has to be the limit the code enforces, and the guard has to say so.

check_page_claims.py exists because the numbers on the page were guarded against metrics and the sentences
were not: on 2026-12-28 two of them went stale in one night, and a number that is guarded beside a sentence
that is not is a page that is half checked.

The cases copy the pages and the record they cite into a temporary root and break one thing at a time. The
first version of the guard checked that the word "nine" appeared anywhere on the page - a page contains
"nine" in several places - and it passed when the sentence was wrong. So the case that matters here is the
one that changes the number in the sentence itself, not the word's presence.
"""
from __future__ import annotations

import contextlib
import io
import os
import re
import shutil
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_page_claims  # noqa: E402


def fixture(change=None, page="docs/facts.html"):
    """A root holding the real pages and the record they cite, with one page changed."""
    root = mkcase()
    shutil.copy(os.path.join(ROOT, "README.md"), os.path.join(root, "README.md"))
    os.makedirs(os.path.join(root, "docs"))
    for name in ("facts.html", "index.html", "console.html"):
        source = os.path.join(ROOT, "docs", name)
        if os.path.exists(source):
            shutil.copy(source, os.path.join(root, "docs", name))
    os.makedirs(os.path.join(root, "bench", "data"))
    shutil.copy(os.path.join(ROOT, "bench", "data", "discover.json"),
                os.path.join(root, "bench", "data", "discover.json"))
    if change:
        path = os.path.join(root, page)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(change(text))
    return root


def run(guard, root):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = guard.main(["--root", root])
    return code, out.getvalue()


class PageClaims(unittest.TestCase):
    def test_the_real_pages_are_accepted(self):
        code, printed = run(check_page_claims, ROOT)
        self.assertEqual(code, 0, printed)

    def test_a_ceiling_sentence_that_disagrees_with_the_code_is_refused(self):
        def shift(text):
            return re.sub(r"(\w+) requests at most", "ten requests at most", text, count=1)
        code, printed = run(check_page_claims, fixture(shift))
        self.assertNotEqual(code, 0, "a sentence naming the wrong ceiling was accepted: %s" % printed)
        self.assertIn("requests at most", printed)

    def test_a_page_with_no_ceiling_sentence_at_all_is_refused(self):
        def drop(text):
            return re.sub(r"(\w+) requests at most(?: per host)? before redirects", "", text)
        code, printed = run(check_page_claims, fixture(drop))
        self.assertNotEqual(code, 0, "a page with no ceiling sentence was accepted: %s" % printed)

    def test_a_missing_page_is_refused_rather_than_skipped(self):
        root = fixture()
        os.unlink(os.path.join(root, "README.md"))
        code, printed = run(check_page_claims, root)
        self.assertNotEqual(code, 0, "a missing page was accepted: %s" % printed)
        self.assertIn("README.md", printed)


if __name__ == "__main__":
    unittest.main()
