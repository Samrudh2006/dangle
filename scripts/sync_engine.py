#!/usr/bin/env python3
"""Ship the engine next to the page, and prove the page runs the code in the repository.

The console used to load its modules from raw.githubusercontent.com at run time.
That makes the page and the code it executes two deploys with a CDN cache between
them: a visitor can run an older engine under a newer headline, and nothing in a
local run or a guard notices, because both halves are individually correct.

So the package is copied next to the page and the page loads "./engine/". This
script does the copying and, with --check, compares every shipped module with the
package byte for byte and fails on any difference - a changed module that was not
re-shipped is a red build rather than a page running yesterday's code.

    python3 scripts/sync_engine.py            # copy the package into docs/engine/
    python3 scripts/sync_engine.py --check    # fail if docs/engine/ is not the package
"""
from __future__ import annotations

import argparse
import filecmp
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "dangle")
DEST = os.path.join(ROOT, "docs", "engine")


def shipped_files() -> list:
    """Every module the page needs, from the package itself rather than a list."""
    names = []
    for name in sorted(os.listdir(SRC)):
        if name.endswith(".py") or name == "fingerprints.json":
            names.append(name)
    return names


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail when docs/engine is not the package")
    args = ap.parse_args(argv)
    names = shipped_files()
    if not names:
        print("FAIL the package has no files to ship")
        return 1
    if args.check:
        problems = []
        if not os.path.isdir(DEST):
            problems.append("docs/engine/ does not exist; run python3 scripts/sync_engine.py")
        else:
            present = set(os.listdir(DEST))
            for name in names:
                target = os.path.join(DEST, name)
                if not os.path.exists(target):
                    problems.append("docs/engine/%s is missing; the page would fail to load it" % name)
                elif not filecmp.cmp(os.path.join(SRC, name), target, shallow=False):
                    problems.append("docs/engine/%s differs from dangle/%s; the page would run older code"
                                    % (name, name))
            for extra in sorted(present - set(names)):
                if extra == "__pycache__":
                    continue
                problems.append("docs/engine/%s is shipped but is not in the package" % extra)
        if problems:
            for problem in problems:
                print("FAIL " + problem)
            print("run python3 scripts/sync_engine.py and commit the result")
            return 1
        print("%d modules shipped beside the page, every one identical to the package" % len(names))
        return 0
    os.makedirs(DEST, exist_ok=True)
    for name in names:
        shutil.copyfile(os.path.join(SRC, name), os.path.join(DEST, name))
    for extra in sorted(set(os.listdir(DEST)) - set(names)):
        if extra == "__pycache__":
            continue
        os.remove(os.path.join(DEST, extra))
    print("copied %d files into docs/engine/" % len(names))
    return 0


if __name__ == "__main__":
    sys.exit(main())
