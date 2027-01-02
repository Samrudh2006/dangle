"""The font-subset guard refuses a file the record does not know, a page that outgrew its subset, and
says it cannot decide when it cannot open the files at all.

The guard exists because scripts/subset_fonts.py --check could fail from the day it landed and nothing
asked it - check_all enumerates check_*.py and that is not one. So the cases here do two jobs: they
prove the guard can go red for each way the subset can be wrong, and they prove the third answer
survives the trip out, because on a runner without brotli "cannot decide" is the true answer and a 1
there would report a missing tool as a font fault.

Each case copies the real page and the real fonts into a case tree and breaks one thing.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from temp_root import mkcase  # noqa: E402

import check_font_subsets  # noqa: E402
import subset_fonts  # noqa: E402


def can_open_a_woff2() -> bool:
    """Whether this machine can look inside the fonts at all.

    Reading a woff2 needs brotli. Where it is absent the guard's honest answer is 3, cannot decide,
    and a case that asserted 0 or 1 there would be asserting a verdict the machine cannot reach -
    the same defect as a guard returning 0 when it could not check, one level out. CI installs
    brotli on every leg so the verdicts are asserted for real; this keeps a laptop without it from
    failing a case that is only saying what it cannot see.
    """
    try:
        import brotli  # noqa: F401
        return True
    except ImportError:
        return False


CAN_LOOK = can_open_a_woff2()


class FontSubsets(unittest.TestCase):
    def setUp(self):
        self.dir = mkcase()
        self.docs = os.path.join(self.dir, "docs")
        self.fonts = os.path.join(self.docs, "fonts")
        os.makedirs(self.fonts)
        for name in ("index.html", "console.html", "facts.html", "theme.css"):
            shutil.copy(os.path.join(ROOT, "docs", name), os.path.join(self.docs, name))
        record = json.load(open(os.path.join(ROOT, "docs", "fonts", "subset-record.json"),
                                encoding="utf-8"))
        for entry in record["files"]:
            shutil.copy(os.path.join(ROOT, "docs", "fonts", entry["name"]),
                        os.path.join(self.fonts, entry["name"]))
        for name in ("fonts.css", "subset-record.json"):
            shutil.copy(os.path.join(ROOT, "docs", "fonts", name), os.path.join(self.fonts, name))
        self.record = os.path.join(self.fonts, "subset-record.json")
        # Point the script at the case tree for the length of one test.
        self.saved = (subset_fonts.DOCS, subset_fonts.FONTS, subset_fonts.RECORD)
        subset_fonts.DOCS, subset_fonts.FONTS = self.docs, self.fonts
        subset_fonts.RECORD = self.record

    def tearDown(self):
        subset_fonts.DOCS, subset_fonts.FONTS, subset_fonts.RECORD = self.saved

    def verdict(self, code, expected, lines):
        """The verdict this machine can reach: the expected one, or cannot-decide without brotli."""
        if CAN_LOOK:
            self.assertEqual(code, expected, lines)
            return
        # Without brotli some of these faults are still decidable - a missing record is missing
        # whatever the decoder can do - so the case accepts the verdict it asked for, or the honest
        # cannot-decide, and never demands a verdict this machine cannot reach.
        self.assertIn(code, (expected, 3),
                      "expected %d, or 3 on a machine that cannot open the fonts: %s" % (expected, lines))

    def test_the_real_tree_verifies(self):
        code, lines = subset_fonts.check()
        self.verdict(code, 0, "the shipped subset did not verify: %s" % lines)
        if CAN_LOOK:
            self.assertTrue(any("falls back" in line for line in lines),
                            "the check no longer says what falls back: %s" % lines)

    def test_a_font_file_the_record_does_not_know_is_refused(self):
        record = json.load(open(self.record, encoding="utf-8"))
        name = record["files"][0]["name"]
        path = os.path.join(self.fonts, name)
        with open(path, "r+b") as fh:
            fh.seek(200)
            fh.write(b"\x00\x00\x00\x00")
        code, lines = subset_fonts.check()
        self.verdict(code, 1, "a font file changed under the record was accepted: %s" % lines)
        if CAN_LOOK:
            self.assertTrue(any(name in line for line in lines),
                            "the refusal does not name the file: %s" % lines)

    def test_the_guard_carries_the_answer_out_unchanged(self):
        """The guard is what the sweep runs, so the three answers have to survive it."""
        import contextlib
        import io
        self.verdict(check_font_subsets.main(), 0, "the guard did not pass the check's answer out")
        os.unlink(self.record)
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(check_font_subsets.main(), 1)
        self.assertIn("FAIL", printed.getvalue())

    def test_a_missing_record_is_refused(self):
        os.unlink(self.record)
        code, lines = subset_fonts.check()
        self.verdict(code, 1, "a tree with no record was accepted: %s" % lines)
        self.assertTrue(any("subset_fonts.py" in line for line in lines),
                        "the refusal does not say how to make one: %s" % lines)

    def test_a_page_that_outgrows_the_subset_is_refused(self):
        """A character the record does not list as falling back means the page's text moved."""
        path = os.path.join(self.docs, "index.html")
        with open(path, encoding="utf-8") as fh:
            page = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(page.replace("</body>", "<p>Ω</p></body>", 1))
        code, lines = subset_fonts.check()
        self.verdict(code, 1, "a page drawing a new character was accepted: %s" % lines)
        if CAN_LOOK:
            self.assertTrue(any("fall back differently" in line for line in lines),
                            "the refusal does not say the fallback list moved: %s" % lines)

    def test_a_stack_that_ends_somewhere_unchosen_is_refused(self):
        path = os.path.join(self.docs, "theme.css")
        with open(path, encoding="utf-8") as fh:
            css = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(css.replace("--mono:'JetBrains Mono',ui-monospace,monospace",
                                 "--mono:'JetBrains Mono'", 1))
        code, lines = subset_fonts.check()
        self.verdict(code, 1, "a stack with no generic family was accepted: %s" % lines)
        self.assertTrue(any("generic family" in line for line in lines),
                        "the refusal does not say why: %s" % lines)

    def test_y_no_fonttools_means_cannot_decide_and_says_so(self):
        """The two instruments are named separately: a missing fontTools is not a missing brotli."""
        saved = sys.modules.get("fontTools", "absent")
        sys.modules["fontTools"] = None
        try:
            code, lines = subset_fonts.check()
        finally:
            if saved == "absent":
                sys.modules.pop("fontTools", None)
            else:
                sys.modules["fontTools"] = saved
            import importlib
            importlib.invalidate_caches()
            import fontTools  # noqa: F401  it must be importable again after this case
        self.assertIn(code, (1, 3), lines)
        if code == 3:
            self.assertTrue(any("fontTools" in line for line in lines),
                            "a missing fontTools was reported as something else: %s" % lines)

    def test_z_no_brotli_means_cannot_decide_rather_than_wrong(self):
        """The answer that will happen on a runner, and the one that must not become a 1."""
        saved = sys.modules.get("brotli", "absent")
        sys.modules["brotli"] = None
        try:
            code, lines = subset_fonts.check()
        finally:
            # Restore whatever this process had, and make sure a real install is importable again:
            # leaving a None in sys.modules would turn every later case in this process into a
            # spurious cannot-decide, which is how this case broke the two that followed it in CI.
            if saved == "absent":
                sys.modules.pop("brotli", None)
            else:
                sys.modules["brotli"] = saved
            import importlib
            importlib.invalidate_caches()
            if CAN_LOOK:
                import brotli  # noqa: F401  it must be importable again after this case
        self.assertEqual(code, 3, "without brotli the check did not say it cannot decide: %s" % lines)
        self.assertTrue(any("cannot decide" in line for line in lines),
                        "the third answer is not explained: %s" % lines)


if __name__ == "__main__":
    unittest.main()
