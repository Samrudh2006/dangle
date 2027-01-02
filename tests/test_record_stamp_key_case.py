"""A stamp moves the record, not the sweep's key - and a changed hash or a changed page still does.

docs/build.json names its build in a field called "commit". The normaliser in records_content only
knew "generated_from_commit", so every stamp moved the records hash and with it the sweep's key: a
landing that changed nothing but the stamp re-ran all fifty guards over a tree whose code had not
changed. Measured 2027-01-02 - four land calls of 95 seconds each, all of it regeneration and
re-checking, none of it about the change.

The two directions matter equally. A key that ignores the stamp saves the window; a key that ignores
the file's hashes would stop catching a hand edit of a figure, which is what the records component
exists for.
"""
from __future__ import annotations

import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_all  # noqa: E402

BUILD = os.path.join(ROOT, "docs", "build.json")
PAGE = os.path.join(ROOT, "docs", "robots.txt")


def rewrite(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


class RecordStampKey(unittest.TestCase):
    def test_a_stamp_alone_does_not_move_the_key(self):
        with open(BUILD, encoding="utf-8") as fh:
            original = fh.read()
        before = check_all.tree_key()
        match = re.search(r'"commit":\s*"([0-9a-f]{7,40})"', original)
        self.assertIsNotNone(match, "docs/build.json no longer carries a commit field to normalise")
        try:
            rewrite(BUILD, original[:match.start(1)] + "0" * len(match.group(1)) + original[match.end(1):])
            after = check_all.tree_key()
        finally:
            rewrite(BUILD, original)
        self.assertEqual(before, after,
                         "stamping a record moved the sweep's key, so a record-only landing re-runs "
                         "every guard over code that did not change")

    def test_a_changed_hash_in_the_record_still_moves_the_key(self):
        with open(BUILD, encoding="utf-8") as fh:
            original = fh.read()
        before = check_all.tree_key()
        match = re.search(r'"([^"]+\.(?:html|js|css|svg))":\s*"([0-9a-f]{64})"', original)
        self.assertIsNotNone(match, "docs/build.json no longer carries per-file hashes")
        try:
            rewrite(BUILD, original[:match.start(2)] + "0" * 64 + original[match.end(2):])
            after = check_all.tree_key()
        finally:
            rewrite(BUILD, original)
        self.assertNotEqual(before, after,
                            "a hand edit of a hash in the record no longer moves the key, so the "
                            "sweep would reuse a verdict over content nobody measured")

    def test_a_changed_page_still_moves_the_key(self):
        with open(PAGE, "rb") as fh:
            original = fh.read()
        before = check_all.tree_key()
        try:
            with open(PAGE, "ab") as fh:
                fh.write(b"\n")
            after = check_all.tree_key()
        finally:
            with open(PAGE, "wb") as fh:
                fh.write(original)
        self.assertNotEqual(before, after, "editing a page did not move the key")
        self.assertEqual(check_all.tree_key(), before, "the page was not restored")


if __name__ == "__main__":
    unittest.main()
