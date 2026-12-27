"""The guard's own arithmetic, without a git repository.

The end-to-end proofs live in the commit message: a CRLF-only checkout passes in strict
mode, and CRLF plus one changed word fails. These tests pin the two functions those
proofs rest on, so a later edit to either one is caught here rather than on a
windows-latest job.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_worktree_matches_index as guard  # noqa: E402


class WorktreeGuardTest(unittest.TestCase):
    def test_crlf_and_lf_hash_the_same(self):
        self.assertEqual(guard.blob_sha(guard.normalise(b"a\nb\nc\n")),
                         guard.blob_sha(guard.normalise(b"a\r\nb\r\nc\r\n")))

    def test_a_changed_word_hashes_differently(self):
        self.assertNotEqual(guard.blob_sha(guard.normalise(b"a\nb\n")),
                            guard.blob_sha(guard.normalise(b"a\nB\n")))

    def test_the_hash_is_a_git_blob_hash(self):
        # git hash-object of the empty file, so this stays tied to git's own format.
        self.assertEqual(guard.blob_sha(b""), "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391")


if __name__ == "__main__":
    unittest.main()
