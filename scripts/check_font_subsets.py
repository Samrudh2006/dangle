#!/usr/bin/env python3
"""The subset fonts on disk are the ones the record describes, and the page can still draw its text.

scripts/subset_fonts.py --check has been able to answer this since the subset landed, and nothing
asked it: check_all enumerates check_*.py, and that file is not one. A check that no pipeline invokes
is a note, not a guard - it exists, it can fail, and nobody finds out. This is the pipeline asking.

Its three answers are carried through unchanged rather than folded into pass or fail:
0 the files are the recorded ones and every character the page draws has a glyph,
1 they are not, with the file or the character named,
3 cannot decide, which is what a runner without brotli must say. Reading a woff2 needs brotli, and a
runner that lacks it has not found the fonts wrong - it has failed to look. Returning 1 there would
turn a missing tool into a font fault, and that is the case that actually happens on a runner.

    python3 scripts/check_font_subsets.py
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import subset_fonts  # noqa: E402


def main() -> int:
    code, lines = subset_fonts.check()
    mark = "ok" if code == 0 else ("?" if code == 3 else "FAIL")
    for line in lines:
        print("  %s %s" % (mark, line))
    return code


if __name__ == "__main__":
    sys.exit(main())
