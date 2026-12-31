"""check_live compares content, not bytes, so a Windows checkout is not a broken deploy.

The guard fetches the served page and compares it with the file in the working tree. On Windows that
tree holds CRLF where the blob holds LF, so a byte comparison reports every text file as different -
green on Linux and macOS, red on windows-latest, which is the leg nobody runs locally. ioctrace fixed
this shape in one guard this morning and reintroduced it in another four hours later, so the
comparison is a named function with its own cases rather than an expression inside compare().

What these prove: CRLF against an LF commit is the same content, a real difference is still a
difference, and a file flagged binary is compared raw so a picture is never normalised into bytes a
reader does not download.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_live  # noqa: E402


class SameContent(unittest.TestCase):
    def test_crlf_against_lf_is_the_same_content(self):
        self.assertTrue(check_live.same_content("a\r\nb\r\n", "a\nb\n", binary=False))

    def test_a_real_difference_is_still_a_difference(self):
        self.assertFalse(check_live.same_content("a\r\nc\r\n", "a\nb\n", binary=False))

    def test_a_binary_file_is_compared_as_bytes(self):
        # A PNG that differs only in line-ending-shaped bytes is still a different PNG, and normalising
        # it would compare something nobody downloads.
        self.assertFalse(check_live.same_content(b"\x89PNG\r\n\x1a\n", b"\x89PNG\n\x1a\n", binary=True))
        self.assertTrue(check_live.same_content(b"\x89PNG\r\n", b"\x89PNG\r\n", binary=True))


if __name__ == "__main__":
    unittest.main()
