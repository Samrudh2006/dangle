"""The checkout is the commit's bytes, and the guard that keeps it true can fail.

`.gitattributes` carries `* -text` so git does not rewrite line endings on checkout; without it a
Windows checkout turns LF into CRLF and every file-against-blob comparison is comparing what the
platform wrote. The guard has to refuse both ways, and it has to work on the mutation harness's copy
of the tree, which has no `.git` - a guard that exited 3 there would look red on an unmodified copy,
which is how a harness reports a case that proves nothing.

The guard under test is scripts/check_checkout_bytes.py.

What these prove: a changed `.gitattributes` is refused, a tracked text file carrying a CRLF is
refused, the real tree passes, and a copy with no repository is walked rather than abandoned. What
they do not prove: that git honours the attribute on a given platform - that is the Windows leg's job.
"""
from __future__ import annotations

import os
import shutil
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_checkout_bytes  # noqa: E402


class CheckoutBytes(unittest.TestCase):
    def copy_tree(self):
        tmp = mkcase()
        repo = os.path.join(tmp, "repo")
        os.makedirs(repo)
        # newline="" because this file is the subject: a text-mode write on Windows turns its LF
        # into CRLF, and the guard then refuses the copy for the very fault it exists to catch -
        # which is what windows-latest reported on 2026-12-31, with the guard telling the truth.
        with open(os.path.join(repo, ".gitattributes"), "w", encoding="utf-8", newline="") as fh:
            fh.write("* -text\n")
        with open(os.path.join(repo, "README.md"), "w", encoding="utf-8", newline="") as fh:
            fh.write("line one\nline two\n")
        self.addCleanup(shutil.rmtree, tmp, True)
        return repo

    def test_a_changed_gitattributes_is_refused(self):
        repo = self.copy_tree()
        with open(os.path.join(repo, ".gitattributes"), "w", encoding="utf-8", newline="") as fh:
            fh.write("* text=auto\n")
        found = check_checkout_bytes.problems(repo)
        self.assertTrue(found, "an attributes file that no longer pins the bytes was accepted")
        self.assertIn("gitattributes", found[0])

    def test_a_text_file_carrying_a_crlf_is_refused(self):
        repo = self.copy_tree()
        with open(os.path.join(repo, "README.md"), "w", encoding="utf-8", newline="") as fh:
            fh.write("line one\r\nline two\r\n")
        found = check_checkout_bytes.problems(repo)
        self.assertTrue(found)
        self.assertTrue(any("README.md" in line for line in found), found)

    def test_a_clean_tree_passes(self):
        self.assertEqual(check_checkout_bytes.problems(self.copy_tree()), [])

    def test_a_copy_with_no_repository_is_walked_not_abandoned(self):
        # The mutation harness copies the tree without .git. Walking it is the difference between a
        # guard that answers and one that reports "cannot decide" on a copy nobody changed.
        repo = self.copy_tree()
        self.assertFalse(os.path.exists(os.path.join(repo, ".git")))
        self.assertIn("README.md", check_checkout_bytes.tracked(repo))

    def test_a_binary_file_is_never_inspected_for_line_endings(self):
        repo = self.copy_tree()
        with open(os.path.join(repo, "picture.png"), "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n\x00\x00")
        self.assertEqual(check_checkout_bytes.problems(repo), [])


if __name__ == "__main__":
    unittest.main()
