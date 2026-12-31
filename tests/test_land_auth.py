"""A landing must know it can push before it commits, not after.

Measured 2026-12-31: a land ran every guard, committed, and only then met
"could not read Username for 'https://github.com'" - a real commit on disk and nothing on the
remote. The fix is a preflight, and a preflight is only worth having if it fails when it should,
so these cases hand it the two answers git gives and check which one it calls a failure.

What these cases prove: auth_check reports the failure when the push probe fails, reports success
when it succeeds, and asks a write probe rather than a read. What they deliberately do not prove:
that git will authenticate on a given machine. That is the machine's business, and the probe is
the thing that asks it.
"""
from __future__ import annotations

import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import land  # noqa: E402


def result(returncode, stdout="", stderr=""):
    return types.SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)


class LandingAuth(unittest.TestCase):
    def test_auth_check_reports_gits_own_words_when_it_cannot_push(self):
        def fake_run(cmd, **kwargs):
            self.assertIn("push", cmd)
            self.assertIn("--dry-run", cmd)
            return result(128, stderr="fatal: could not read Username for 'https://github.com'\n")

        with mock.patch.object(land, "run", fake_run):
            why = land.auth_check()
        self.assertTrue(why)
        self.assertIn("could not read Username", why)

    def test_auth_check_is_silent_when_the_push_probe_succeeds(self):
        # push prints its verdict on stderr and nothing on stdout, so a check that required stdout
        # would call a working push a failure. That was the first version of this function.
        with mock.patch.object(land, "run",
                               lambda cmd, **kw: result(0, stderr="Everything up-to-date\n")):
            self.assertIsNone(land.auth_check())

    def test_the_probe_is_a_write_probe_not_a_read(self):
        # ls-remote reads a public repository's refs without any credential, so it answers a
        # different question than the one a landing has. This case fails if the probe goes back to it.
        seen = []

        def fake_run(cmd, **kwargs):
            seen.append(cmd)
            return result(0)

        with mock.patch.object(land, "run", fake_run):
            land.auth_check()
        self.assertTrue(seen)
        self.assertNotIn("ls-remote", seen[0])
        self.assertIn("push", seen[0])

    def test_no_token_means_no_credential_arguments(self):
        with mock.patch.object(land, "TOKEN_FILE", "/nonexistent/token-for-a-test"):
            self.assertEqual(land.credential_args(), [])

    def test_a_token_file_becomes_a_one_shot_helper(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            token = os.path.join(tmp, "token")
            with open(token, "w", encoding="utf-8") as fh:
                fh.write("secret\n")
            with mock.patch.object(land, "TOKEN_FILE", token):
                args = land.credential_args()
        self.assertEqual(args[:1], ["-c"])
        self.assertTrue(args[1].startswith("credential.helper="))
        self.assertIn(token, args[1])
        # The token itself must never reach an argument line: the helper reads the file.
        self.assertNotIn("secret", " ".join(args))


if __name__ == "__main__":
    unittest.main()
