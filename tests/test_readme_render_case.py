"""A README that does not render is a broken README, and the guard has to say so.

check_readme_render.py sees three failures no other guard can, because they are only visible in the
rendered page: an image the README points at that is not there, a line of pipes that is not in a table, and
a live link that no longer answers.

The cases are offline and write their own README, so they never depend on what the shipped one says today
and never touch the network. The shipped README is checked too, offline, because a case that only ever
looked at fixtures would prove the guard works on text nobody reads.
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

import check_readme_render  # noqa: E402

GOOD = """# a readme

An image: ![chart](chart.png)

| column | other |
| --- | --- |
| one | two |
"""


def write(text, with_image=True):
    folder = mkcase()
    path = os.path.join(folder, "README.md")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    if with_image:
        with open(os.path.join(folder, "chart.png"), "wb") as fh:
            fh.write(b"\x89PNG\r\n")
    return path


def run(guard, readme):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = guard.main(["--offline", "--readme", readme])
    return code, out.getvalue()


class ReadmeRender(unittest.TestCase):
    def test_the_shipped_readme_renders(self):
        code, printed = run(check_readme_render, os.path.join(ROOT, "README.md"))
        self.assertEqual(code, 0, printed)

    def test_an_image_that_is_not_there_is_refused(self):
        code, printed = run(check_readme_render, write(GOOD, with_image=False))
        self.assertNotEqual(code, 0, "a README pointing at a missing image was accepted: %s" % printed)
        self.assertIn("chart.png", printed)

    def test_pipes_outside_a_table_are_refused(self):
        broken = GOOD + "\nThis paragraph | has pipes | in it.\n"
        code, printed = run(check_readme_render, write(broken))
        self.assertNotEqual(code, 0, "a paragraph of pipes was accepted: %s" % printed)

    def test_a_table_row_cut_loose_by_a_blank_line_is_refused(self):
        broken = """# a readme

| column | other |
| --- | --- |
| one | two |

| three | four |
"""
        code, printed = run(check_readme_render, write(broken))
        self.assertNotEqual(code, 0, "a row cut loose by a blank line was accepted: %s" % printed)

    def test_a_missing_readme_is_refused(self):
        code, printed = run(check_readme_render, os.path.join(mkcase(), "README.md"))
        self.assertNotEqual(code, 0, "a missing README was accepted: %s" % printed)


if __name__ == "__main__":
    unittest.main()
