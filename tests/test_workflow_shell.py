"""The workflow shell guard must refuse what sh cannot run, and what it runs wrongly.

check_workflow_shell.py exists because YAML accepts a run block that sh cannot execute, and because a
heredoc whose terminator is indented ends at EOF: bash warns and exits 0, so a `bash -n` exit code alone
passes it. Both faults are planted here against the real bash on the box, which is what the guard uses.

What these prove: a syntax error is refused, an indented heredoc terminator is refused even though bash
exits 0 on it, and a block that is fine is accepted. What they do not prove: that every run block in
the workflows is read - that is the parser's own business, and it is exercised by the guard running
over the real files in the sweep.
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_workflow_shell  # noqa: E402


class WorkflowShell(unittest.TestCase):
    def test_a_syntax_error_is_refused(self):
        found = check_workflow_shell.check("if [ -z \"$X\" ; then echo hi\n")
        self.assertTrue(found, "a block sh cannot parse was accepted")
        self.assertIn("bash -n failed", found[0])

    def test_an_indented_heredoc_terminator_is_refused(self):
        # bash exits 0 on this and prints a warning; a guard that trusted the exit code would pass it.
        script = "cat <<EOF\nhello\n  EOF\necho after\n"
        found = check_workflow_shell.check(script)
        self.assertTrue(any("heredoc" in line for line in found), found)

    def test_a_well_formed_block_is_accepted(self):
        self.assertEqual(check_workflow_shell.check("echo hello\nfor i in 1 2 3; do echo $i; done\n"), [])

    def test_the_real_workflows_are_read(self):
        blocks = check_workflow_shell.run_blocks(os.path.join(ROOT, ".github", "workflows", "ci.yml"))
        self.assertTrue(blocks, "the parser found no run blocks in the repository's own workflow")


if __name__ == "__main__":
    unittest.main()
