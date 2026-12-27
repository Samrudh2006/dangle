"""The workflow shell guard must fail on the case it was written for.

On 2026-12-28 a CI step was written with a nested heredoc whose terminator was
indented. sh ends such a heredoc at the end of the file and runs the body as
commands; bash reports a warning and exits 0. A guard that only reads the exit
code would pass that block, so the test pins both halves: the warning is a
failure, and a clean block is not.

Linux only. The guard shells out to bash; macOS ships bash 3.2 and the Windows
runners do not put bash on the subprocess PATH, so on those legs a red test would
be measuring the platform rather than the guard. The guards job runs check_all on
ubuntu, which is where the guard itself is exercised.
"""
import importlib.util
import os
import shutil
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = importlib.util.spec_from_file_location(
    "check_workflow_shell", os.path.join(ROOT, "scripts", "check_workflow_shell.py"))
GUARD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GUARD)

LINUX_WITH_BASH = sys.platform.startswith("linux") and bool(shutil.which("bash"))


@unittest.skipUnless(LINUX_WITH_BASH, "the workflow shell guard runs on linux, where the guards job runs it")
class WorkflowShellTest(unittest.TestCase):
    def test_an_indented_heredoc_terminator_is_a_failure(self):
        problems = GUARD.check("python - <<'EOF'\nimport json\n          EOF\n")
        self.assertTrue(problems)
        self.assertIn("heredoc terminator", problems[0])

    def test_a_clean_block_passes(self):
        self.assertEqual(GUARD.check("echo hi\ndangle --version\n"), [])

    def test_a_syntax_error_is_a_failure(self):
        problems = GUARD.check("if [ 1 = 1 ]; then\n")
        self.assertTrue(problems)
        self.assertIn("bash -n failed", problems[0])

    def test_every_block_in_this_repository_passes(self):
        for job, step, script in GUARD.run_blocks(os.path.join(ROOT, ".github", "workflows", "ci.yml")):
            self.assertEqual(GUARD.check(script), [], "%s / %s" % (job, step))


if __name__ == "__main__":
    unittest.main()
