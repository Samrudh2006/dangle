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


class PackRewriteTest(unittest.TestCase):
    """A pack being rewritten reads as a pack that is not a packfile.

    On 2026-12-30 a land died on exactly that while its own fetch was rewriting the pack, and the
    message that followed told the reader the object store could not be read. The first read is
    not a verdict; the second one is.
    """

    SHA = "a" * 40

    def _fake(self, first_stderr, second_stderr=b"", body=b"hello\n"):
        calls = []

        def run(cmd, **kwargs):
            calls.append(cmd)
            stderr = first_stderr if len(calls) == 1 else second_stderr
            stdout = b"" if stderr else (self.SHA.encode() + b" blob %d\n" % len(body)) + body
            import subprocess as real
            return real.CompletedProcess(cmd, 1 if stderr else 0, stdout, stderr)

        return calls, run

    def test_a_pack_being_rewritten_is_read_again_before_it_is_called_corrupt(self):
        calls, run = self._fake(b"error: file .git/objects/pack/x.pack is not a GIT packfile")
        real_run, real_sleep = guard.subprocess.run, guard.time.sleep
        guard.subprocess.run, guard.time.sleep = run, lambda _s: None
        try:
            out = guard.index_blobs_normalised([self.SHA])
        finally:
            guard.subprocess.run, guard.time.sleep = real_run, real_sleep
        self.assertEqual(len(calls), 2, "a single read was treated as a verdict")
        self.assertIn(self.SHA, out, "the second read was not used")

    def test_a_pack_that_stays_unreadable_is_still_called_corrupt(self):
        bad = b"error: file .git/objects/pack/x.pack is not a GIT packfile"
        calls, run = self._fake(bad, second_stderr=bad)
        real_run, real_sleep = guard.subprocess.run, guard.time.sleep
        guard.subprocess.run, guard.time.sleep = run, lambda _s: None
        try:
            with self.assertRaises(guard.CorruptObject) as caught:
                guard.index_blobs_normalised([self.SHA])
        finally:
            guard.subprocess.run, guard.time.sleep = real_run, real_sleep
        self.assertEqual(len(calls), 2)
        self.assertIn("read twice", str(caught.exception))
