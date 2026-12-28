"""The parity guard has to fail in both directions, or it is decoration.

Proved here against fixture workflows, not against the repository's own, so the test says "this
guard catches a new check" and "this guard catches a stale declaration" rather than "the repository
happens to be consistent today".
"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(ROOT, "scripts", "check_ci_parity.py")


def run(workflow_text):
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "ci.yml"), "w", encoding="utf-8") as fh:
            fh.write(workflow_text)
        return subprocess.run([sys.executable, GUARD, "--workflows", tmp], cwd=ROOT,
                              capture_output=True, text=True, timeout=120)


class CIParity(unittest.TestCase):
    def assertRed(self, out):
        # A crash also exits 1 with nothing on stdout, and a test that only reads stdout cannot
        # tell the two apart. That is how this guard first went red on Windows.
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertNotIn("Traceback", out.stderr, out.stderr)

    def test_an_undeclared_check_is_red(self):
        out = run("jobs:\n  a:\n    steps:\n      - run: python3 scripts/check_all.py\n"
                  "      - run: python3 scripts/check_brand_new.py\n")
        self.assertRed(out)
        self.assertIn("check_brand_new.py", out.stdout)
        self.assertIn("does not", out.stdout)

    def test_a_declaration_ci_no_longer_runs_is_red(self):
        # The repository declares three live re-probes. A workflow that runs only the runner must
        # not pass on those declarations, or a dropped CI job would look like full coverage.
        out = run("jobs:\n  a:\n    steps:\n      - run: python3 scripts/check_all.py\n")
        self.assertRed(out)
        self.assertIn("declared as a CI-only check, and CI does not run it", out.stdout)

    def test_a_non_check_command_is_not_counted(self):
        out = run("jobs:\n  a:\n    steps:\n      - run: python3 scripts/check_all.py\n"
                  "      - run: python3 -m pip install -e .\n")
        self.assertNotIn("pip install", out.stdout)


if __name__ == "__main__":
    unittest.main()
