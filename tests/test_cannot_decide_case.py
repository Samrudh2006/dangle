"""A guard that could not look must say so with its exit code, not only in a sentence.

Three guards answered "I could not measure" with exit 0 and a skip line. Exit 0 is what the sweep reads
as green, so on a box without the browser client - or without a repository to read - those guards
reported a pass they had not earned. This holds each of them to the state it was written for: run the
guard where its instrument is missing and require exit 3, the fleet's cannot-decide, and a line naming
what was absent.

The absence is made rather than waited for: a stub module on PYTHONPATH raises ModuleNotFoundError for
`websocket`, which is exactly what the import would raise on a box that has no websocket-client, and
the readme guard is pointed at a directory with no README. A case that needs a machine without a
dependency is a case that never runs.
"""
from __future__ import annotations

import os
import subprocess
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")


def run_guard(name, *args, path_prefix=None):
    env = dict(os.environ)
    if path_prefix:
        env["PYTHONPATH"] = path_prefix + (os.pathsep + env["PYTHONPATH"]
                                           if env.get("PYTHONPATH") else "")
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, name)] + list(args),
                          capture_output=True, text=True, timeout=120, env=env)


class CannotDecide(unittest.TestCase):
    def setUp(self):
        self.stub = mkcase()
        with open(os.path.join(self.stub, "websocket.py"), "w", encoding="utf-8") as fh:
            fh.write('raise ModuleNotFoundError("No module named %s", name="websocket")\n' % "'websocket'")

    def test_the_layout_guard_cannot_decide_without_its_browser_client(self):
        done = run_guard("check_grid_display.py", path_prefix=self.stub)
        self.assertEqual(done.returncode, 3,
                         "exit %d with a skip line is a pass the guard did not earn: %s"
                         % (done.returncode, (done.stdout + done.stderr).strip()[-200:]))
        self.assertIn("websocket", done.stdout, "the line does not name what was absent")

    def test_the_hover_guard_cannot_decide_without_its_browser_client(self):
        done = run_guard("check_hover_change.py", path_prefix=self.stub)
        self.assertEqual(done.returncode, 3,
                         "exit %d with a skip line is a pass the guard did not earn: %s"
                         % (done.returncode, (done.stdout + done.stderr).strip()[-200:]))
        self.assertIn("websocket", done.stdout, "the line does not name what was absent")

    def test_the_readme_guard_cannot_decide_without_a_repository(self):
        empty = mkcase()
        done = run_guard("check_readme_row_numbers.py", "--repo", empty)
        self.assertEqual(done.returncode, 3,
                         "a missing README left exit %d and a traceback, which reads as a verdict: %s"
                         % (done.returncode, (done.stdout + done.stderr).strip()[-200:]))
        self.assertIn("nothing was measured", done.stdout)


if __name__ == "__main__":
    unittest.main()
