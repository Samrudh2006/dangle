import os
import re
import subprocess
import sys
import tempfile
import unittest


class PageNumberTests(unittest.TestCase):
    def setUp(self):
        self.root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.page_path = os.path.join(self.root, "docs", "index.html")
        self.page = open(self.page_path, encoding="utf-8").read()

    def guard(self, page=None):
        cmd = [sys.executable, os.path.join(self.root, "scripts", "check_page.py")]
        if page:
            cmd += ["--page", page]
        return subprocess.run(cmd, cwd=self.root, capture_output=True, text=True)

    def broken_page(self, broken):
        """Run the guard against a copy of the page, so a real page is never edited."""
        self.assertNotEqual(broken, self.page, "the break changed nothing: the check is untested")
        handle = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
        with handle:
            handle.write(broken)
        try:
            return self.guard(handle.name)
        finally:
            os.unlink(handle.name)

    def assert_fails(self, broken, expected):
        result = self.broken_page(broken)
        self.assertNotEqual(result.returncode, 0, "a broken page passed: " + expected)
        self.assertIn(expected, result.stdout + result.stderr)

    def row(self, tool):
        for match in re.finditer(r"<tr>.*?</tr>", self.page, flags=re.S):
            if ">" + tool in match.group(0):
                return match.group(0)
        self.fail("no table row for " + tool)

    def test_the_page_numbers_match_the_committed_benchmark(self):
        result = self.guard()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_the_guard_fails_when_a_rows_false_positive_count_moves(self):
        """2 -> 3 in the subzy row; "2" still appears inside that row's 25.8% and 16.8."""
        row = self.row("subzy")
        self.assertIn(">2<", row)
        self.assert_fails(self.page.replace(row, row.replace(">2<", ">3<", 1), 1), "subzy row")

    def test_the_guard_fails_when_a_rows_rate_moves(self):
        row = self.row("nuclei")
        self.assertIn("12.1%", row)
        self.assert_fails(self.page.replace(row, row.replace("12.1%", "12.2%", 1), 1), "nuclei row")

    def test_the_guard_fails_when_a_confidence_interval_moves(self):
        row = self.row("subzy")
        self.assertIn("16.8&ndash;", row)
        self.assert_fails(self.page.replace(row, row.replace("16.8&ndash;", "16.9&ndash;", 1), 1), "subzy row")

    def test_the_guard_fails_on_a_number_no_committed_file_produces(self):
        # A number no record can hold, so the canary cannot collide with a real figure:
# 412 was accepted because bench/metrics.json happens to contain it, which made
        # this test pass for the wrong reason on 2026-12-28.
        self.assert_fails(self.page.replace("Two numbers, kept apart",
                                            "Two numbers, kept apart 918273", 1), "918273")


if __name__ == "__main__":
    unittest.main()
