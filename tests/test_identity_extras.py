"""A trailer and a tag tagger carry identities of their own, and the guard has to read both.

check_commit_identity.py read the author and committer of every commit and nothing else, so a commit
carrying `Co-Authored-By: Claude <noreply@anthropic.com>` passed, and so did an annotated tag created by
"Instinct Agent <agent@instinct.com>" - which is what a sandbox whose system gitconfig names a tool produces
for any operation that does not set an identity. Both were found in other repositories on 2026-12-31 by
people reading histories, not by their guards.

Each case builds its own repository with its own history, so the answer never depends on what this
repository's last landing happened to write.
"""
from __future__ import annotations

import os
import subprocess
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_commit_identity  # noqa: E402

HIS = ("Venkata Satya Samrudh Dwivedula", "samrudhdwivedula12@gmail.com")
TOOL = ("Instinct Agent", "agent@instinct.com")


def git(root, *args, ident=HIS):
    return subprocess.run(["git", "-C", root, "-c", "user.name=" + ident[0],
                           "-c", "user.email=" + ident[1]] + list(args),
                          capture_output=True, text=True)


def build(trailer=None, tag=None, tagger=HIS):
    """A repository whose one commit is his, optionally with a trailer and an annotated tag."""
    root = mkcase()
    git(root, "init", "-q")
    with open(os.path.join(root, "f.txt"), "w", encoding="utf-8", newline="") as fh:
        fh.write("x\n")
    git(root, "add", "-A")
    message = "one" + (("\n\n" + trailer) if trailer else "")
    git(root, "commit", "-qm", message)
    if tag:
        git(root, "tag", "-a", tag, "-m", "tagged", ident=tagger)
    return root


class IdentityExtras(unittest.TestCase):
    def test_a_co_author_trailer_is_refused(self):
        root = build(trailer="Co-Authored-By: Claude <noreply@anthropic.com>")
        problems = check_commit_identity.trailer_problems(root)
        self.assertTrue(problems, "a commit carrying a Co-Authored-By trailer was accepted")
        self.assertTrue(any("Co-Authored-By" in line for line in problems), problems)

    def test_a_commit_with_no_trailers_is_accepted(self):
        self.assertEqual(check_commit_identity.trailer_problems(build()), [])

    def test_an_annotated_tag_stamped_by_a_tool_is_refused(self):
        root = build(tag="v0.0.1", tagger=TOOL)
        problems = check_commit_identity.tag_problems(root)
        self.assertTrue(problems, "an annotated tag whose tagger is a tool was accepted")
        self.assertTrue(any("v0.0.1" in line for line in problems), problems)

    def test_an_annotated_tag_stamped_by_him_is_accepted(self):
        self.assertEqual(check_commit_identity.tag_problems(build(tag="v0.0.1")), [])

    def test_a_lightweight_tag_needs_no_tagger(self):
        root = build()
        git(root, "tag", "v0.0.2")          # lightweight: the ref points straight at a commit
        self.assertEqual(check_commit_identity.tag_problems(root), [])


if __name__ == "__main__":
    unittest.main()
