"""land.py must not trust `git push`'s exit status.

On 2026-12-29 a push printed "error: file .git/objects/pack/pack-4f7d...pack is not a GIT packfile"
over a store whose pack verifies clean, and printed "landed 0d5304d" anyway. The push had in fact
worked, but the same output would have appeared if it had not, so the landing now asks the remote
what ref it holds and refuses to call it landed when the two disagree.
"""
import os
import sys
import io
import time
import types
import unittest
from contextlib import redirect_stderr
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
        elif "log" in cmd and "--format=%ct" in cmd:
            out = str(int(time.time())) + "\n"
        elif "log" in cmd and "--format=%h %s" in cmd:
            out = "aaaaaaa the last commit\n"
        elif "log" in cmd and "--format=%an <%ae>|%cn <%ce>" in cmd:
            out = identity + "\n"
        elif "ls-remote" in cmd:
            out = ("%s\trefs/heads/main\n" % remote_sha) if remote_sha else ""
        return types.SimpleNamespace(returncode=0, stdout=out, stderr="")
    return run


class PushVerification(unittest.TestCase):
    def assert_no_write_push(self, calls, message):
        """No push that would write happened; the one push is the credential preflight.

        D-46: land.py asks `git push --dry-run` before it runs a single guard, because a landing that
        commits and then cannot authenticate leaves a commit that is on disk and nowhere else. That
        probe writes nothing. This case's subject is the push that would have written, so the assertion
        names it: every push in the call log is a dry run, and there is exactly one.
        """
        pushes = [c for c in calls if "push" in c]
        self.assertTrue(pushes, "the credential preflight never ran")
        self.assertTrue(all("--dry-run" in c for c in pushes), message + " (a push without --dry-run)")
        self.assertEqual(len(pushes), 1, "more than one push in a landing that refused: %r" % (pushes,))
    def setUp(self):
        # These cases are about what a landing does once its guards are green, so the sweep record is
        # not their subject: they hand land a record that passes rather than letting it read the real
        # one on this box, which would make them depend on whether a sweep happens to be in progress.
        # The record itself is tests/test_sweep_union.py's subject.
        patcher = mock.patch.object(land, "sweep_record_problems", lambda path: [])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.msg = os.path.join(ROOT, "tests", ".land-message.txt")
        with open(self.msg, "w", encoding="utf-8") as fh:
            fh.write("a message\n")
        # land refuses a message file that is not newer than the last commit, and the fake commit time
        # is int(time.time()) read microseconds after this write. On a fast runner both land in the
        # same second and the landing is refused for the wrong reason: on 2026-12-30 this test failed
        # on ubuntu-22.04 / python 3.9 and passed on the other six runners, which is how a test that
        # depends on the machine being slow hides. A minute ahead makes "newer" true by construction.
        ahead = time.time() + 60
        os.utime(self.msg, (ahead, ahead))
        self.addCleanup(os.unlink, self.msg)

    def test_matching_remote_is_reported_as_landed(self):
        calls = []
        with mock.patch.object(land, "run", fake_run(LOCAL, calls)):
            code = land.main(["--message-file", self.msg])
        self.assertEqual(code, 0)
        self.assertTrue(any("ls-remote" in c for c in calls), "the remote was never asked what it holds")

    def test_a_remote_that_disagrees_is_not_a_landing(self):
        calls = []
        with mock.patch.object(land, "run", fake_run("b" * 40, calls)), redirect_stderr(io.StringIO()):
            code = land.main(["--message-file", self.msg])
        self.assertEqual(code, 1)

    def test_a_message_file_older_than_the_last_commit_is_refused(self):
        """A land whose message was never written reuses the previous landing's words."""
        import time as _time
        calls = []
        with open(self.msg, "w", encoding="utf-8") as fh:
            fh.write("stale message\n")
        old = _time.time() - 3600
        os.utime(self.msg, (old, old))
        err = io.StringIO()
        with mock.patch.object(land, "run", fake_run(LOCAL, calls)), redirect_stderr(err):
            code = land.main(["--message-file", self.msg])
        self.assertEqual(code, 1)
        self.assertFalse(any("commit" in c for c in calls), "it committed with the previous message")
        self.assertIn("has not been modified since the last commit", err.getvalue())

    def test_the_same_stale_message_is_allowed_when_asked_for(self):
        import time as _time
        calls = []
        with open(self.msg, "w", encoding="utf-8") as fh:
            fh.write("deliberate re-land\n")
        old = _time.time() - 3600
        os.utime(self.msg, (old, old))
        with mock.patch.object(land, "run", fake_run(LOCAL, calls)):
            code = land.main(["--message-file", self.msg, "--reuse-message"])
        self.assertEqual(code, 0)

    def test_a_staged_blob_that_is_not_the_file_on_disk_stops_the_commit(self):
        calls = []
        err = io.StringIO()
        with mock.patch.object(land, "run", fake_run(LOCAL, calls, on_disk=ON_DISK)), redirect_stderr(err):
            code = land.main(["--message-file", self.msg])
        self.assertEqual(code, 1)
        self.assertFalse(any("commit" in c for c in calls), "it committed a blob that is not the file")
        self.assertIn("carries content that is not the file on disk", err.getvalue())
        self.assertIn("docs/index.html", err.getvalue())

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
                # The index agrees with the file; the commit does not - the case a single pre-commit
                # comparison cannot see.
                out = (ON_DISK if state["n"] == 1 else "e" * 40) + "\n"
            elif "rev-parse" in cmd and "HEAD" in cmd:
                out = LOCAL + "\n"
            elif "log" in cmd and "--format=" in joined:
                out = IDENTITY + "\n"
            elif "ls-remote" in cmd:
                out = LOCAL + "\trefs/heads/main\n"
            return types.SimpleNamespace(returncode=0, stdout=out, stderr="")

        err = io.StringIO()
        with mock.patch.object(land, "run", run), redirect_stderr(err):
            code = land.main(["--message-file", self.msg])
        self.assertEqual(code, 1)
        self.assert_no_write_push(calls, "it pushed a commit whose blob is not the file")
        self.assertIn("the commit carries content that is not the file on disk", err.getvalue())

    def test_a_commit_carrying_the_wrong_identity_is_refused_before_the_push(self):
        calls = []
        wrong = "Someone Else <someone@example.com>|Someone Else <someone@example.com>"
        err = io.StringIO()
        with mock.patch.object(land, "run", fake_run(LOCAL, calls, identity=wrong)), redirect_stderr(err):
            code = land.main(["--message-file", self.msg])
        self.assertEqual(code, 1)
        self.assertIn("Someone Else", err.getvalue())
        self.assert_no_write_push(calls, "it pushed a commit with the wrong identity")

    def test_an_unreadable_remote_is_not_a_landing(self):
        calls = []
        with mock.patch.object(land, "run", fake_run("", calls)), redirect_stderr(io.StringIO()):
            code = land.main(["--message-file", self.msg])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
