"""--quiet silences the report, not the reason an input was dropped.

The tool promises that what was dropped from an input is said rather than assumed. Under --quiet a
script got exit 2 and "no valid hostnames given" and nothing else: told that something was wrong
without being told what. Measured 2026-12-29 with `dangle check --quiet nonsense`.
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class QuietDiagnosticsTest(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "dangle"] + list(args), cwd=ROOT,
                              capture_output=True, text=True, timeout=60)

    def test_a_dropped_input_still_says_why_under_quiet(self):
        out = self.run_cli("check", "--quiet", "nonsense")
        self.assertEqual(out.returncode, 2)
        self.assertIn("skipping 'nonsense'", out.stderr)
        self.assertIn("needs a dot", out.stderr)


if __name__ == "__main__":
    unittest.main()
