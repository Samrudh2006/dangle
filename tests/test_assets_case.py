"""A page that asks for a file the repository does not contain has to be refused.

check_assets.py exists because three sites shipped a stylesheet or script that was never in the repository:
loghawk asked for a system.js that did not exist, ioctrace linked pages it did not have, soc-suite linked a
fonts.css that was not there. The page loads, the reader sees fallback type or a dead control, and the only
trace is a 404 in devtools.

Each case builds its own repository with one page, because the guard reads what git tracks rather than what
is on disk: a case pointed at this repository would pass or fail on whatever the last landing added.
"""
from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_assets  # noqa: E402

PAGE = '<!doctype html><html><head><link rel="stylesheet" href="%s"></head><body>x</body></html>\n'


def build(href, with_asset=True, tracked=True):
    """A repository with one page that asks for `href`, and optionally the file it asks for."""
    root = mkcase()
    with open(os.path.join(root, "index.html"), "w", encoding="utf-8", newline="") as fh:
        fh.write(PAGE % href)
    if with_asset:
        name = href.split("?")[0].split("#")[0]
        path = os.path.join(root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True) if os.path.dirname(path) else None
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write("/* css */\n")
    subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True, text=True)
    if tracked:
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True, text=True)
    else:
        # Tracked, but not the page: git knows this repository and does not know the page, which is the
        # case the filter exists for. An empty index is different - the guard then scans everything,
        # deliberately, because a directory that is not a git checkout has no tracked set to trust.
        with open(os.path.join(root, ".gitignore"), "w", encoding="utf-8", newline="") as fh:
            fh.write("*.html\n")
        subprocess.run(["git", "add", ".gitignore"], cwd=root, capture_output=True, text=True)
    return root


def run(guard, root):
    """Run the guard as a command. The module is passed in so every case names what it is testing."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = guard.main(["--root", root])
    return code, out.getvalue()


class Assets(unittest.TestCase):
    def test_a_reference_to_a_file_that_is_not_there_is_refused(self):
        code, printed = run(check_assets, build("theme.css", with_asset=False))
        self.assertNotEqual(code, 0, "a page asking for a missing stylesheet was accepted: %s" % printed)
        self.assertIn("theme.css", printed)

    def test_a_reference_to_a_file_that_is_there_is_accepted(self):
        code, printed = run(check_assets, build("theme.css"))
        self.assertEqual(code, 0, printed)

    def test_a_page_that_is_not_tracked_is_not_scanned(self):
        # A gitignored build directory is not part of the site, and scanning it reports faults nobody
        # can fix. The tracked set is the set that ships: a good tracked page passes even while an
        # untracked page beside it asks for a file that is not there.
        root = build("theme.css")
        with open(os.path.join(root, "build.html"), "w", encoding="utf-8", newline="") as fh:
            fh.write(PAGE % "missing-from-the-build.css")
        with open(os.path.join(root, ".gitignore"), "w", encoding="utf-8", newline="") as fh:
            fh.write("build.html\n")
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True, text=True)
        code, printed = run(check_assets, root)
        self.assertEqual(code, 0, printed)

    def test_no_pages_at_all_is_a_refusal_not_a_pass(self):
        empty = mkcase()
        subprocess.run(["git", "init", "-q"], cwd=empty, capture_output=True, text=True)
        code, printed = run(check_assets, empty)
        self.assertNotEqual(code, 0, "a repository with no pages was accepted: %s" % printed)


if __name__ == "__main__":
    unittest.main()
