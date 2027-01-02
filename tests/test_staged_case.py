"""A commit that intends to change a file git will not stage has to be refused.

check_staged.py exists for the fault that shipped a page still carrying yesterday's stamp: after a sandbox
restart a restored file keeps an older mtime, git's stat cache calls it unchanged, `git add` skips it
silently and `git status` reports a clean tree. The commit then carries the previous bytes.

The stat-cache skip itself cannot be reproduced on this filesystem: git reads the inode's ctime as well as
its mtime, and ctime cannot be set back, so a hand-rolled skip stages normally here. What is built instead is
the state that fault leaves behind - an intended file whose blob equals HEAD's, and a changed file the commit
would leave out - which is what the guard reads and what it must refuse. The cases say which one they are
building rather than pretending to the other.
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

import check_staged  # noqa: E402


def git(root, *args):
    return subprocess.run(["git"] + list(args), cwd=root, capture_output=True, text=True)


def build():
    """A repository with one committed file."""
    root = mkcase()
    with open(os.path.join(root, "page.html"), "w", encoding="utf-8", newline="") as fh:
        fh.write("A")
    for args in (("init", "-q"), ("config", "user.name", "A"), ("config", "user.email", "a@example.invalid"),
                 ("add", "-A"), ("commit", "-qm", "one")):
        git(root, *args)
    return root




class Staged(unittest.TestCase):
    def test_an_intended_file_that_cannot_change_is_refused(self):
        # The state a skipped `git add` leaves: the commit says it changes this file, and the file's blob is
        # still HEAD's, so the commit cannot carry anything.
        root = build()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = check_staged.main(["--root", root, "--intends", "page.html"])
        printed = out.getvalue()
        self.assertNotEqual(code, 0, "an intended file identical to HEAD was accepted: %s" % printed)
        self.assertIn("page.html", printed)

    def test_an_edit_that_was_staged_is_accepted(self):
        root = build()
        with open(os.path.join(root, "page.html"), "w", encoding="utf-8", newline="") as fh:
            fh.write("B")
        git(root, "add", "page.html")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = check_staged.main(["--root", root, "--intends", "page.html"])
        self.assertEqual(code, 0, out.getvalue())

    def test_a_change_the_commit_would_leave_behind_is_refused(self):
        # The other direction: a file differs from HEAD and nothing staged it, so the commit would drop it.
        root = build()
        with open(os.path.join(root, "extra.html"), "w", encoding="utf-8", newline="") as fh:
            fh.write("C")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = check_staged.main(["--root", root, "--intends-all"])
        printed = out.getvalue()
        self.assertNotEqual(code, 0, "a file the commit would leave behind was accepted: %s" % printed)
        self.assertIn("extra.html", printed)

    def test_an_edit_that_is_staged_is_seen_by_intends_all(self):
        root = build()
        with open(os.path.join(root, "page.html"), "w", encoding="utf-8", newline="") as fh:
            fh.write("B")
        git(root, "add", "page.html")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = check_staged.main(["--root", root, "--intends-all"])
        self.assertEqual(code, 0, out.getvalue())


if __name__ == "__main__":
    unittest.main()
