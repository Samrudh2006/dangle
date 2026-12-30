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


BLOB = "c" * 40          # what git recorded for the file
ON_DISK = "d" * 40       # what the file on disk hashes to


def fake_run(remote_sha, calls, identity=IDENTITY, recorded=BLOB, on_disk=BLOB):
    def run(cmd, **kwargs):
        calls.append(cmd)
        out = ""
        prefixed = [a for a in cmd if isinstance(a, str) and (a.startswith(":") or a.startswith("HEAD:"))]
        if "diff" in cmd and "--cached" in cmd:
            out = "docs/index.html\n"
        elif "show" in cmd and "--name-only" in cmd:
            out = "docs/index.html\n"
        elif "hash-object" in cmd:
            out = on_disk + "\n"
        elif "rev-parse" in cmd and prefixed:
            out = recorded + "\n"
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

    def test_a_staged_blob_that_is_not_the_file_on_disk_stops_the_commit(self):
        calls = []
        with mock.patch.object(land, "run", fake_run(LOCAL, calls, on_disk=ON_DISK)):
            code = land.main(["--message-file", self.msg])
        self.assertEqual(code, 1)
        self.assertFalse(any("commit" in c for c in calls), "it committed a blob that is not the file")

    def test_a_commit_whose_blob_is_not_the_file_on_disk_is_not_pushed(self):
        calls = []
        # The index agrees with the file; the commit does not. That is the case a single pre-commit
        # comparison cannot see, which is why the check runs again on HEAD.
        state = {"n": 0}

        def run(cmd, **kwargs):
            joined = " ".join(cmd)
            calls.append(cmd)
            out = ""
            if "diff" in cmd and "--cached" in cmd:
                out = "docs/index.html\n"
            elif "show" in cmd and "--name-only" in cmd:
                out = "docs/index.html\n"
            elif "hash-object" in cmd:
                out = ON_DISK + "\n"
            elif "rev-parse" in cmd and any(a.startswith(":") or a.startswith("HEAD:") for a in cmd):
                state["n"] += 1
                out = (BLOB if state["n"] == 1 else "e" * 40) + "\n"   # index ok, HEAD is NULs
            elif "rev-parse" in cmd and "HEAD" in cmd:
                out = LOCAL + "\n"
            elif "log" in cmd and "--format=" in joined:
                out = IDENTITY + "\n"
            elif "ls-remote" in cmd:
                out = LOCAL + "\trefs/heads/main\n"
            return types.SimpleNamespace(returncode=0, stdout=out, stderr="")

        with mock.patch.object(land, "run", run):
            code = land.main(["--message-file", self.msg])
        self.assertEqual(code, 1)
        self.assertFalse(any("push" in c for c in calls), "it pushed a commit whose blob is not the file")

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
