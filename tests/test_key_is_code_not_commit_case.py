"""The sweep's key is keyed to the code's content, not to the name of the commit that carries it.

A record names a commit, and a commit that changes only records moves HEAD without changing a byte any
guard measures. Keyed to HEAD, that re-ran all fifty guards for a stamp - measured 2027-01-02, on the
landing that recorded 8d240e5, which moved nothing but docs/build.json's commit field. Keyed to the
tracked blobs with the records left out, a record-only commit keeps its key and a code commit does not.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_all  # noqa: E402


class KeyIsCode(unittest.TestCase):
    def test_the_key_is_built_from_the_worktree_and_the_records(self):
        """One component for the content, not two: a change sits in the diff before a commit and in
        the blobs after it, and the pair of them moves across that boundary even when nothing changed."""
        parts = check_all.tree_parts()
        self.assertEqual(sorted(parts), ["records", "worktree"])
        self.assertNotIn("head", parts,
                         "the key is keyed to HEAD again, so a record-only commit re-runs the sweep")

    def test_a_record_only_change_leaves_the_key_alone(self):
        """The property: a stamp is an output, and an output does not decide what gets measured."""
        build = os.path.join(ROOT, "docs", "build.json")
        with open(build, "rb") as fh:
            original = fh.read()
        before = check_all.tree_key()
        text = original.decode()
        marker = '"generated": "'
        index = text.find(marker)
        self.assertNotEqual(index, -1, "docs/build.json no longer carries a generated stamp")
        start = index + len(marker)
        try:
            with open(build, "w", encoding="utf-8") as fh:
                fh.write(text[:start] + "2001-01-01T00:00:00Z" + text[start + 20:])
            after = check_all.tree_key()
        finally:
            with open(build, "wb") as fh:
                fh.write(original)
        self.assertEqual(before, after, "a stamp moved the key")
        self.assertEqual(check_all.tree_key(), before, "the record was not restored")

    def test_a_code_change_moves_the_key(self):
        page = os.path.join(ROOT, "docs", "robots.txt")
        with open(page, "rb") as fh:
            original = fh.read()
        before = check_all.tree_key()
        try:
            with open(page, "ab") as fh:
                fh.write(b"\n")
            after = check_all.tree_key()
        finally:
            with open(page, "wb") as fh:
                fh.write(original)
        self.assertNotEqual(before, after, "editing a page did not move the key")


if __name__ == "__main__":
    unittest.main()
