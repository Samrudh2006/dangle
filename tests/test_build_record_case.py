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



HARNESS = r"""
const fs = require("fs");
const scriptPath = process.argv[2], mode = process.argv[3], recordPath = process.argv[4];
const src = fs.readFileSync(scriptPath, "utf8");
const el = { textContent: "SENTINEL-NOT-WRITTEN" };
const document = { getElementById: function (id) { return id === "build-line" ? el : null; } };
const record = mode === "ok" ? JSON.parse(fs.readFileSync(recordPath, "utf8")) : null;
const fetch = function () {
  if (mode === "ok") return Promise.resolve({ ok: true, json: function () { return Promise.resolve(record); } });
  return Promise.reject(new Error("the record was blocked for this case"));
};
new Function("document", "fetch", src)(document, fetch);
setTimeout(function () { console.log(JSON.stringify({ line: el.textContent })); }, 150);
"""


class BuildLineFallback(unittest.TestCase):
    """What the page says when the record cannot be read.

    Measured on the live page 2027-01-01: with the served build.js reloaded and fetch rejecting, the
    element went from "build edae18f generated 2027-01-01T04:43:41Z, 6 files hashed" to "build record
    unavailable", the sha was gone from the page text and no line matched the build-line shape. That
    was a one-off in a browser; this is the same question asked every run, against the same script the
    page loads.

    The sentence is not the whole claim. "build  generated , 0 files hashed" would be a stamp a reader
    skims as a build, so the case asserts the absence of the shape as well as the presence of the
    words, and the control case below shows the harness really drives the script - a fallback that
    passed because the script never ran would be the instrument agreeing with itself.
    """

    def setUp(self):
        with open(RECORD, encoding="utf-8") as fh:
            self.record = json.load(fh)

    def run_script(self, mode):
        import shutil, subprocess, tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not on this box; CI runs it on the runner")
        with tempfile.TemporaryDirectory() as tmp:
            harness = os.path.join(tmp, "harness.js")
            with open(harness, "w", encoding="utf-8") as fh:
                fh.write(HARNESS)
            done = subprocess.run([node, harness, SCRIPT, mode, RECORD],
                                  capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, "the harness did not run: %s" % done.stderr)
        return json.loads(done.stdout.strip().splitlines()[-1])["line"]

    def test_a_record_that_cannot_be_read_says_so_and_renders_no_build_line(self):
        line = self.run_script("fail")
        self.assertEqual(line, "build record unavailable",
                         "a failed fetch rendered %r instead of saying the record is unavailable" % line)
        short = self.record["commit"][:7]
        self.assertNotIn(short, line, "the fallback line carries a sha it did not read")
        self.assertIsNone(re.search(r"build \S+ generated \S+, \d+ files hashed", line),
                          "the fallback reads as a build line: %r" % line)
        self.assertNotIn("files hashed", line, "a half-filled stamp is worse than saying nothing")

    def test_the_harness_drives_the_script_so_the_fallback_case_means_something(self):
        line = self.run_script("ok")
        self.assertTrue(line.startswith("build " + self.record["commit"][:7]),
                        "with a good record the line was %r - the harness is not running the script"
                        % line)
        self.assertIn(" files hashed", line)


if __name__ == "__main__":
    unittest.main()
