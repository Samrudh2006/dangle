"""The build record and the line the page renders from it, in the fleet's one spelling.

soc-suite's sweep found six key names in use for the same fact across sixteen pages, so a reader asking
"which build is this" got an answer from some pages and nothing from others. The standard is `commit`,
`generated`, `files` - one spelling, read by one reader check.

These cases hold the record to it: the three keys present and of the right shape, no second spelling of
the short sha, the page carrying the line's element and the script that fills it, and the script
rendering the sentence the standard names. The rendered text itself is checked by
tools/build_reader_check.js in CI, which is the only way to see what a browser shows; this file checks
that the record and the page are shaped so that check can pass.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

RECORD = os.path.join(ROOT, "docs", "build.json")
PAGE = os.path.join(ROOT, "docs", "index.html")
SCRIPT = os.path.join(ROOT, "docs", "build.js")


class BuildRecord(unittest.TestCase):
    def setUp(self):
        with open(RECORD, encoding="utf-8") as fh:
            self.record = json.load(fh)

    def test_the_three_standard_keys_are_there_and_shaped(self):
        self.assertRegex(self.record.get("commit", ""), r"^[0-9a-f]{40}$",
                         "commit is not a full 40-hex sha")
        generated = self.record.get("generated", "")
        self.assertRegex(generated, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$",
                         "generated is not a UTC ISO-8601 timestamp")
        datetime.datetime.strptime(generated, "%Y-%m-%dT%H:%M:%SZ")
        files = self.record.get("files")
        self.assertIsInstance(files, dict, "files is not an object of path -> sha256")
        self.assertTrue(files, "files is empty")
        for name, digest in files.items():
            self.assertRegex(digest, r"^[0-9a-f]{64}$", "%s is not a sha256" % name)

    def test_the_short_sha_is_not_stored_a_second_time(self):
        self.assertNotIn("short", self.record, "the short sha is derived from commit, not stored")
        self.assertNotIn("generated_from_commit", self.record,
                         "the fleet spelling is commit, and a second spelling is what the sweep found")

    def test_the_page_carries_the_line_and_the_script_that_fills_it(self):
        with open(PAGE, encoding="utf-8") as fh:
            page = fh.read()
        self.assertIn('id="build-line"', page, "the page has no element for the build line")
        self.assertIn('src="build.js"', page, "the page does not load the script that fills it")

    def test_the_script_renders_the_sentence_the_standard_names(self):
        with open(SCRIPT, encoding="utf-8") as fh:
            script = fh.read()
        for piece in ("build ", " generated ", " files hashed", "commit.slice(0, 7)"):
            self.assertIn(piece, script, "the rendered line is missing %r" % piece)
        self.assertIn("build record unavailable", script,
                      "a failed fetch must say so rather than render a half-filled line")

    def test_a_record_with_the_older_key_is_still_checked(self):
        """A record written before the rename is checked, not refused for the field name."""
        import check_build_identity
        old = {"commit": self.record["commit"], "generated": self.record["generated"],
               "pages": self.record["files"]}
        self.assertEqual(check_build_identity.commit_problems(old, os.path.join(ROOT, "docs")), [])


if __name__ == "__main__":
    unittest.main()
