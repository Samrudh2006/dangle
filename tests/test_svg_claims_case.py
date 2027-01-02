"""A number drawn in an SVG has to be a number its repository states, and the guard has to say so.

check_svg_claims.py exists because an SVG is read by neither the page guards nor the image guards: numbers
inside its text nodes belonged to nobody, and chainfish's header drew "210 of 29" above "CASE PACKS VERIFY"
for a whole session without a red run.

Each case builds its own repository with one commit, because the guard reads figures and drawings through
git at HEAD: a case pointed at this repository would pass or fail on whatever the last landing drew, which
is the fault the guard exists for.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_svg_claims  # noqa: E402

SVG = ('<svg xmlns="http://www.w3.org/2000/svg"><g><text>HOSTS CHECKED</text>'
       '<text>%s</text></g></svg>\n')


def build(drawn, figure=388, claim=None):
    """A repository whose figures.json says 388 and whose drawing says whatever is passed."""
    root = mkcase()
    os.makedirs(os.path.join(root, "results"))
    os.makedirs(os.path.join(root, "docs"))
    with open(os.path.join(root, "results", "figures.json"), "w", encoding="utf-8", newline="") as fh:
        json.dump({"figures": [{"name": "hosts_checked", "value": figure}]}, fh)
    with open(os.path.join(root, "docs", "header.svg"), "w", encoding="utf-8", newline="") as fh:
        fh.write(SVG % drawn)
    claims = {"docs/header.svg": [{"figure": "hosts_checked", "label": "HOSTS CHECKED"}]}
    if claim is not None:
        claims = claim
    with open(os.path.join(root, "docs", "svg-claims.json"), "w", encoding="utf-8", newline="") as fh:
        json.dump(claims, fh)
    for args in (("init", "-q"), ("config", "user.name", "A"), ("config", "user.email", "a@example.invalid"),
                 ("add", "-A"), ("commit", "-qm", "one")):
        subprocess.run(["git"] + list(args), cwd=root, capture_output=True, text=True, check=False)
    return root


class SvgClaims(unittest.TestCase):
    def test_a_stale_number_is_refused(self):
        # The wording is the guard's business; the refusal, the drawing it names and the number it saw are
        # the contract. A case keyed to the word STALE would pass on a guard that had stopped seeing this.
        problems, _examined, _x, _y = check_svg_claims.check(build(389), False)
        self.assertTrue(problems, "a drawing that says 389 where the figure says 388 was accepted")
        self.assertTrue(any("docs/header.svg" in line and "389" in line for line in problems),
                        "the refusal does not name the drawing and the number it drew: %s" % problems)

    def test_the_number_the_figure_states_is_accepted(self):
        problems, _examined, _x, _y = check_svg_claims.check(build(388), False)
        self.assertEqual(problems, [])

    def test_a_number_no_figure_owns_is_refused_under_strict(self):
        problems, _examined, _x, _y = check_svg_claims.check(build(388, claim={}), True)
        self.assertTrue(any("docs/header.svg" in line for line in problems),
                        "a drawing with no claim on it was accepted under --strict-unowned: %s" % problems)

    def test_a_claim_naming_a_figure_that_does_not_exist_is_refused(self):
        claim = {"docs/header.svg": [{"figure": "not_a_figure", "label": "HOSTS CHECKED"}]}
        problems, _examined, _x, _y = check_svg_claims.check(build(388, claim=claim), False)
        self.assertTrue(any("not_a_figure" in line for line in problems), problems)


if __name__ == "__main__":
    unittest.main()
