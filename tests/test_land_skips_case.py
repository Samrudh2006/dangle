"""An excuse is only safe if the place it points at is set up to answer the question.

land_skip.json lets a landing go through when a guard cannot decide on this box, so the reason in it
is load-bearing: it names where the question is answered instead. check_land_skips.py checks that the
name is true. These cases make it fail: a declaration about a guard that is not in the gate, a reason
that says it cannot decide here and stops, a reason that names CI where no workflow runs the gate, and
a reason that says it needs a token where no workflow hands one over. The workflows are built in a
temp directory rather than read from the repository, so a case can break one thing at a time and the
last case reads the file and workflows this repository actually ships.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_land_skips  # noqa: E402

TOKEN_REASON = ("it asks the GitHub API whether the scheduled nightly fired, and that needs a token this "
                "box does not have. CI runs it on a runner that has one.")
PLAIN_REASON = ("the case that proves this guard fails runs in another lane, and the workflow for that "
                "lane is where the question is answered.")


def workflow(hands_token=True, runs_the_gate=True, token_elsewhere=False) -> str:
    """A workflow shaped like the one this repository ships: one step runs the gate."""
    body = "jobs:\n  guards:\n    steps:\n      - name: checkout\n        uses: actions/checkout@v4\n"
    if token_elsewhere:
        # A token handed to some other step is not handed to the gate: a different process.
        body += "      - name: something else\n        env:\n          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}\n        run: echo hi\n"
    body += "      - name: every guard\n"
    if runs_the_gate:
        body += "        run: python scripts/check_all.py\n"
    if hands_token:
        body += "        env:\n          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}\n"
    return body


def build(skip_doc, **workflow_kwargs):
    """A skip file and a workflows directory, both in temp, with one thing changed."""
    home = mkcase()
    skip = os.path.join(home, "land_skip.json")
    with open(skip, "w", encoding="utf-8") as fh:
        if isinstance(skip_doc, str):
            fh.write(skip_doc)
        else:
            json.dump(skip_doc, fh)
    flows = os.path.join(home, "workflows")
    os.makedirs(flows)
    with open(os.path.join(flows, "ci.yml"), "w", encoding="utf-8") as fh:
        fh.write(workflow(**workflow_kwargs))
    return skip, flows


def run(guard, skip_file, workflows):
    """Run the guard the case is about.

    The guard is passed in rather than reached through the module name so that every case names it.
    Measured 2027-01-01: the census finds a guard's cases by looking for its name inside the test
    method, and a case that went through a bare helper named nothing, so nine cases with six refusals
    in them counted as one acceptance case.
    """
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = guard.main(["--skip-file", skip_file, "--workflows", workflows])
    return code, out.getvalue()


class Excuses(unittest.TestCase):
    def test_a_declaration_answered_by_a_workflow_with_the_token_is_accepted(self):
        skip, flows = build({"check_nightly_freshness.py": TOKEN_REASON})
        code, printed = run(check_land_skips, skip, flows)
        self.assertEqual(code, 0, printed)

    def test_no_declarations_is_accepted(self):
        home = mkcase()
        code, printed = run(check_land_skips, os.path.join(home, "absent.json"), os.path.join(home, "nope"))
        self.assertEqual(code, 0, printed)
        self.assertIn("no guard is excused", printed)

    def test_a_declaration_about_a_guard_that_is_not_in_the_gate_is_refused(self):
        skip, flows = build({"check_that_never_existed.py": TOKEN_REASON})
        code, printed = run(check_land_skips, skip, flows)
        self.assertNotEqual(code, 0, "a stale declaration was accepted: %s" % printed)
        self.assertIn("STALE", printed)

    def test_a_reason_that_does_not_say_where_the_question_is_answered_is_refused(self):
        skip, flows = build({"check_nightly_freshness.py": "it cannot run on this box, so it is skipped"})
        code, printed = run(check_land_skips, skip, flows)
        self.assertNotEqual(code, 0, "an excuse with no destination was accepted: %s" % printed)
        self.assertIn("UNANSWERED", printed)

    def test_a_reason_naming_ci_where_no_workflow_runs_the_gate_is_refused(self):
        skip, flows = build({"check_nightly_freshness.py": PLAIN_REASON}, runs_the_gate=False)
        code, printed = run(check_land_skips, skip, flows)
        self.assertNotEqual(code, 0, "CI was named and no workflow runs the gate: %s" % printed)
        self.assertIn("NO GATE", printed)

    def test_a_reason_that_needs_a_token_where_no_workflow_hands_one_is_refused(self):
        """A permission granted is not a credential delivered: the step has to receive it."""
        skip, flows = build({"check_nightly_freshness.py": TOKEN_REASON}, hands_token=False)
        code, printed = run(check_land_skips, skip, flows)
        self.assertNotEqual(code, 0, "a token was claimed and never handed over: %s" % printed)
        self.assertIn("NO TOKEN", printed)

    def test_a_token_handed_to_another_step_is_not_handed_to_the_gate(self):
        """The first version of this guard read the file and was satisfied by exactly this."""
        skip, flows = build({"check_nightly_freshness.py": TOKEN_REASON},
                            hands_token=False, token_elsewhere=True)
        code, printed = run(check_land_skips, skip, flows)
        self.assertNotEqual(code, 0, "a token in another step was accepted as delivered: %s" % printed)
        self.assertIn("NO TOKEN", printed)

    def test_a_file_that_is_not_an_object_is_refused(self):
        skip, flows = build(["check_nightly_freshness.py"])
        code, printed = run(check_land_skips, skip, flows)
        self.assertNotEqual(code, 0, "a list was accepted as a declaration file: %s" % printed)
        self.assertIn("must be an object", printed)

    def test_the_shipped_file_is_answered_by_the_shipped_workflows(self):
        """The declaration this repository ships, against the workflows it ships: this is the claim."""
        code, printed = run(check_land_skips, check_land_skips.SKIP_FILE, check_land_skips.WORKFLOWS)
        self.assertEqual(code, 0, printed)
        self.assertIn("excused from the local gate", printed)


if __name__ == "__main__":
    unittest.main()
