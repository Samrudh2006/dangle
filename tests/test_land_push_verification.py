"""land.py must not trust `git push`'s exit status.

On 2026-12-29 a push printed "error: file .git/objects/pack/pack-4f7d...pack is not a GIT packfile"
over a store whose pack verifies clean, and printed "landed 0d5304d" anyway. The push had in fact
worked, but the same output would have appeared if it had not, so the landing now asks the remote
what ref it holds and refuses to call it landed when the two disagree.
"""
import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import land  # noqa: E402

LOCAL = "a" * 40


IDENTITY = ("%s <%s>|%s <%s>" % (land.NAME, land.EMAIL, land.NAME, land.EMAIL))


def fake_run(remote_sha, calls, identity=IDENTITY):
    def run(cmd, **kwargs):
        calls.append(cmd)
        out = ""
        if "diff" in cmd and "--cached" in cmd:
            out = "docs/index.html\n"
        elif "rev-parse" in cmd and "HEAD" in cmd:
            out = LOCAL + "\n"
        elif "log" in cmd and "--format=%an <%ae>|%cn <%ce>" in cmd:
            out = identity + "\n"
        elif "ls-remote" in cmd:
            out = ("%s\trefs/heads/main\n" % remote_sha) if remote_sha else ""
        return types.SimpleNamespace(returncode=0, stdout=out, stderr="")
    return run


class PushVerification(unittest.TestCase):
    def setUp(self):
        self.msg = os.path.join(ROOT, "tests", ".land-message.txt")
        with open(self.msg, "w", encoding="utf-8") as fh:
            fh.write("a message\n")
        self.addCleanup(os.unlink, self.msg)

    def test_matching_remote_is_reported_as_landed(self):
        calls = []
        with mock.patch.object(land, "run", fake_run(LOCAL, calls)):
            code = land.main(["--message-file", self.msg])
        self.assertEqual(code, 0)
        self.assertTrue(any("ls-remote" in c for c in calls), "the remote was never asked what it holds")

    def test_a_remote_that_disagrees_is_not_a_landing(self):
        calls = []
        with mock.patch.object(land, "run", fake_run("b" * 40, calls)):
            code = land.main(["--message-file", self.msg])
        self.assertEqual(code, 1)

    def test_a_commit_carrying_the_wrong_identity_is_refused_before_the_push(self):
        calls = []
        wrong = "Someone Else <someone@example.com>|Someone Else <someone@example.com>"
        with mock.patch.object(land, "run", fake_run(LOCAL, calls, identity=wrong)):
            code = land.main(["--message-file", self.msg])
        self.assertEqual(code, 1)
        self.assertFalse(any("push" in c for c in calls), "it pushed a commit with the wrong identity")

    def test_an_unreadable_remote_is_not_a_landing(self):
        calls = []
        with mock.patch.object(land, "run", fake_run("", calls)):
            code = land.main(["--message-file", self.msg])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
