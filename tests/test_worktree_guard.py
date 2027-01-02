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

import check_worktree_matches_index  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402


class WorktreeGuardTest(unittest.TestCase):
    def test_crlf_and_lf_hash_the_same(self):
        self.assertEqual(check_worktree_matches_index.blob_sha(check_worktree_matches_index.normalise(b"a\nb\nc\n")),
                         check_worktree_matches_index.blob_sha(check_worktree_matches_index.normalise(b"a\r\nb\r\nc\r\n")))

    def test_a_changed_word_hashes_differently(self):
        self.assertNotEqual(check_worktree_matches_index.blob_sha(check_worktree_matches_index.normalise(b"a\nb\n")),
                            check_worktree_matches_index.blob_sha(check_worktree_matches_index.normalise(b"a\nB\n")))

    def test_the_hash_is_a_git_blob_hash(self):
        # git hash-object of the empty file, so this stays tied to git's own format.
        self.assertEqual(check_worktree_matches_index.blob_sha(b""), "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391")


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
        real_run, real_sleep = check_worktree_matches_index.subprocess.run, check_worktree_matches_index.time.sleep
        check_worktree_matches_index.subprocess.run, check_worktree_matches_index.time.sleep = run, lambda _s: None
        try:
            out = check_worktree_matches_index.index_blobs_normalised([self.SHA])
        finally:
            check_worktree_matches_index.subprocess.run, check_worktree_matches_index.time.sleep = real_run, real_sleep
        self.assertEqual(len(calls), 2, "a single read was treated as a verdict")
        self.assertIn(self.SHA, out, "the second read was not used")

    def test_a_pack_that_stays_unreadable_is_still_called_corrupt(self):
        bad = b"error: file .git/objects/pack/x.pack is not a GIT packfile"
        calls, run = self._fake(bad, second_stderr=bad)
        real_run, real_sleep = check_worktree_matches_index.subprocess.run, check_worktree_matches_index.time.sleep
        check_worktree_matches_index.subprocess.run, check_worktree_matches_index.time.sleep = run, lambda _s: None
        try:
            with self.assertRaises(check_worktree_matches_index.CorruptObject) as caught:
                check_worktree_matches_index.index_blobs_normalised([self.SHA])
        finally:
            check_worktree_matches_index.subprocess.run, check_worktree_matches_index.time.sleep = real_run, real_sleep
        self.assertEqual(len(calls), 2)
        self.assertIn("read twice", str(caught.exception))


class WorktreeGuardExitCode(unittest.TestCase):
    """The guard must exit non-zero when it prints FAIL, in a real repository.

    Written because a claim about this exit code was made from `... | tail -1; echo $?`, which
    reports the exit status of tail and not of the check_worktree_matches_index. The guard was right and the measurement
    was wrong - so the measurement is a test now, taken from the process's own return code.
    """

    def make_repo(self):
        import shutil
        import subprocess
        tmp = mkcase()
        repo = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(repo, "scripts"))
        shutil.copy2(os.path.join(ROOT, "scripts", "check_worktree_matches_index.py"),
                     os.path.join(repo, "scripts"))
        with open(os.path.join(repo, "f.txt"), "w", encoding="utf-8") as fh:
            fh.write("aaaa\n")
        for cmd in (["git", "init", "-q"], ["git", "add", "-A"],
                    ["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                     "commit", "-qm", "one"]):
            subprocess.run(cmd, cwd=repo, check=True)
        self.addCleanup(shutil.rmtree, tmp, True)
        return repo

    def run_guard(self, repo, *args):
        import subprocess
        return subprocess.run([sys.executable, os.path.join(repo, "scripts",
                                                            "check_worktree_matches_index.py")]
                              + list(args), cwd=repo, capture_output=True, text=True)

    def test_a_changed_file_exits_one_in_strict_mode(self):
        repo = self.make_repo()
        with open(os.path.join(repo, "f.txt"), "w", encoding="utf-8") as fh:
            fh.write("bbbb\n")
        result = self.run_guard(repo, "--strict")
        self.assertEqual(result.returncode, 1,
                         "the guard printed FAIL and exited %d" % result.returncode)
        self.assertIn("FAIL", result.stdout)

    def test_a_clean_tree_exits_zero(self):
        repo = self.make_repo()
        result = self.run_guard(repo)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
