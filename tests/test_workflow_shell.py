"""The workflow shell guard must refuse what sh cannot run, and what it runs wrongly.

check_workflow_shell.py exists because YAML accepts a run block that sh cannot execute, and because a
heredoc whose terminator is indented ends at the end of the block: bash runs the body as commands. These
cases plant both faults against the real bash on the box, which is the shell the guard uses.

What these prove: a syntax error is refused and the refusal carries the exit code and the bash that
produced it; an indented heredoc terminator is refused even though bash exits 0 on it; a heredoc with no
terminator at all is refused; a block whose end is swallowed is refused even when the reading of the
script cannot see which heredoc did it; a `<<` inside a quoted string is not mistaken for one; a block
that is fine is accepted; and a program that is not a shell is refused as undecidable rather than being
blamed on the block. What they do not prove: that every run block in the workflows is read - that is the
parser's own business, and it is exercised by the guard running over the real files in the sweep.

The first version of this file keyed the heredoc case to bash's warning text and assumed `bash` on PATH
was a shell. It was red on windows-latest (where the first bash on PATH is the WSL launcher, which exits
non-zero on every input) and red on macOS (bash 3.2, which exits 0 on the indented terminator and does not
print the wording the case matched). Both are why the guard now resolves and probes its shell, reads the
terminator out of the script, and proves a swallowed end by appending a syntax error rather than by
matching prose.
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
        # The refusal has to say what happened and by whom. An empty reason after the colon is what
        # four legs were red with on 2026-12-31, and it told nobody anything.
        self.assertIn("exit", found[0])
        self.assertIn("bash", found[0].lower())

    def test_an_indented_heredoc_terminator_is_refused(self):
        # bash exits 0 on this: on 5.1 it warns, on the 3.2 macOS ships it does not. The guard reads
        # the terminator from the script, so the refusal does not depend on either.
        script = "cat <<EOF\nhello\n  EOF\necho after\n"
        found = check_workflow_shell.check(script)
        self.assertTrue(any("heredoc" in line for line in found), found)
        self.assertIn("EOF", found[0])

    def test_a_heredoc_with_no_terminator_is_refused(self):
        found = check_workflow_shell.check("cat <<EOF\nhello\n")
        self.assertTrue(any("no terminator" in line for line in found), found)

    def test_a_swallowed_end_is_refused_when_the_reading_misses_it(self):
        # Two heredocs on one line: the reading follows the first terminator and never sees that the
        # second body has no end. bash still swallows the rest of the block, and the appended syntax
        # error proves it - which is the half of the check that does not depend on the reading.
        script = "cat <<A <<B\none\nA\ntwo\n"
        self.assertEqual(check_workflow_shell.heredoc_problems(script), [])
        found = check_workflow_shell.check(script)
        self.assertTrue(any("swallow" in line for line in found), found)

    def test_a_heredoc_opener_inside_quotes_is_not_refused(self):
        # A refusal that is not true is worse than a pass: a string that mentions `<<` is not a heredoc.
        self.assertEqual(check_workflow_shell.check("echo \"see <<EOF inside a string\"\necho done\n"), [])

    def test_a_well_formed_block_is_accepted(self):
        self.assertEqual(check_workflow_shell.check("echo hello\nfor i in 1 2 3; do echo $i; done\n"), [])

    def test_the_guard_says_which_bash_it_used(self):
        path, version = check_workflow_shell.resolve_bash()
        # Printed, not only asserted: a CI leg that is red on one platform should name the shell it ran
        # there, and the runner's step line names the shell GitHub chose, not the one this guard resolved.
        print("bash resolved here: %s (%s)" % (path, version))
        self.assertTrue(os.path.exists(path), path)
        self.assertTrue(version.strip(), "the guard did not record a version for the shell it used")
        self.assertIn("bash", version.lower())

    def test_a_program_that_is_not_a_shell_is_not_blamed_on_the_block(self):
        # A guard that asked an unidentified program to parse a block would report that program's
        # fault as the block's. It has to say it cannot decide instead.
        with self.assertRaises(check_workflow_shell.Undecidable):
            check_workflow_shell.check("echo hello\n", bash=sys.executable)

    def test_the_real_workflows_are_read(self):
        blocks = check_workflow_shell.run_blocks(os.path.join(ROOT, ".github", "workflows", "ci.yml"))
        self.assertTrue(blocks, "the parser found no run blocks in the repository's own workflow")


if __name__ == "__main__":
    unittest.main()
