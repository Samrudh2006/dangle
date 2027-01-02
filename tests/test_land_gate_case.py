"""A landing gate that pushes when it could not measure is not a gate.

scripts/land.py used to print "landing anyway, and CI decides" when the sweep exited 3 and then push.
3 is the fleet's cannot-decide: nothing failed, and one guard was never asked its question. On
2027-01-01 that is exactly what happened - check_nightly_freshness.py ran without a GitHub token,
the sweep said 3, and the landing went out with the caveat in a sentence.

A cannot-decide is now a refusal unless the guard that could not decide is declared by name in
land_skip.json with the reason it cannot decide here and the place the question is answered instead.
These cases are the gate's decision, not its prose: the guard that could not decide is unexcused and
the landing stops, a declaration excuses only the guard it names, a declaration for a name that is
not a guard in the gate is a problem rather than a pass, and a reason too thin to check is a problem
too - a skip with no reason is an excuse. The last case reads the file this repository actually
ships, so the declaration cannot go stale without failing here.
"""
from __future__ import annotations

import json
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import land  # noqa: E402

REASON = ("needs a GITHUB_TOKEN this box does not have; CI runs it on a runner that has one, and the "
          "scheduled nightly run is where the question is answered")


def skip_file(doc) -> str:
    path = os.path.join(mkcase(), "land_skip.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh) if not isinstance(doc, str) else fh.write(doc)
    return path


class Undecided(unittest.TestCase):
    def test_a_guard_that_could_not_decide_and_is_not_declared_refuses_the_landing(self):
        unexcused = land.undecided_verdict(["check_nightly_freshness.py"], {})
        self.assertEqual(unexcused, ["check_nightly_freshness.py"])

    def test_a_declared_guard_does_not_stop_the_landing(self):
        unexcused = land.undecided_verdict(["check_nightly_freshness.py"],
                                           {"check_nightly_freshness.py": REASON})
        self.assertEqual(unexcused, [])

    def test_a_declaration_for_one_guard_does_not_excuse_another(self):
        unexcused = land.undecided_verdict(["check_nightly_freshness.py", "check_live.py"],
                                           {"check_nightly_freshness.py": REASON})
        self.assertEqual(unexcused, ["check_live.py"])


class Declarations(unittest.TestCase):
    def test_a_missing_file_declares_nothing_and_is_not_itself_a_problem(self):
        declared, problems = land.land_skips(os.path.join(mkcase(), "absent.json"))
        self.assertEqual((declared, problems), ({}, []))

    def test_a_file_name_is_the_same_guard_as_its_path_from_the_root(self):
        """The sweep writes paths; a declaration is written by a person, who writes the file name."""
        gate = {"scripts/check_nightly_freshness.py"}
        declared, _ = land.land_skips(skip_file({"check_nightly_freshness.py": REASON}))
        self.assertEqual(land.skip_problems(declared, gate), [])
        self.assertEqual(land.undecided_verdict([land.canon("scripts/check_nightly_freshness.py", gate)],
                                                {land.canon(n, gate): r for n, r in declared.items()}), [])

    def test_a_name_that_is_not_a_guard_in_the_gate_is_a_problem(self):
        declared, _ = land.land_skips(skip_file({"check_that_never_existed.py": REASON}))
        problems = land.skip_problems(declared, {"check_nightly_freshness.py"})
        self.assertTrue(problems, "a stale declaration was accepted")
        self.assertIn("not a guard in the gate", problems[0])

    def test_a_reason_too_thin_to_check_is_a_problem(self):
        declared, _ = land.land_skips(skip_file({"check_nightly_freshness.py": "flaky"}))
        problems = land.skip_problems(declared, {"check_nightly_freshness.py"})
        self.assertTrue(problems, "a one-word reason was accepted as a declaration")
        self.assertIn("no reason in it", problems[0])

    def test_a_file_that_is_not_an_object_of_names_and_reasons_is_a_problem(self):
        _, problems = land.land_skips(skip_file(["check_nightly_freshness.py"]))
        self.assertTrue(problems, "a list was accepted as a declaration file")
        self.assertIn("must be an object", problems[0])

    def test_a_reason_that_is_not_a_string_is_a_problem(self):
        _, problems = land.land_skips(skip_file({"check_nightly_freshness.py": 7}))
        self.assertTrue(problems, "a number was accepted as a reason")
        self.assertIn("not a reason", problems[0])

    def test_the_shipped_file_declares_guards_that_exist_with_reasons(self):
        """The declaration this repository ships has to name real guards, or it excuses nothing."""
        import check_all
        declared, problems = land.land_skips(land.SKIP_FILE)
        self.assertEqual(problems, [])
        self.assertTrue(declared, "land_skip.json ships no declaration at all")
        gate = {os.path.relpath(path, ROOT).replace(os.sep, "/") for path, _ in check_all.guards()}
        self.assertEqual(land.skip_problems(declared, gate), [])
        # Not "it names this guard": which guard cannot decide depends on the box. What has to hold is
        # that every name in the shipped file is a guard in the gate and carries a checkable reason,
        # which is what skip_problems above just measured.


if __name__ == "__main__":
    unittest.main()
