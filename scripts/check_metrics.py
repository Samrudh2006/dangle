#!/usr/bin/env python3
"""bench/metrics.json has to be what its sources produce, or the page is quoting a ghost.

Every figure on the page is read from bench/metrics.json. That makes this file the
one place a number can go stale: change a run, rebuild nothing, and the page keeps
stating the old figure with nothing to catch it. So the file is checked the same
way the page is: rebuild it in memory from the committed sources and fail on any
difference, including a source file whose hash has moved.
"""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main() -> int:
    result = subprocess.run([sys.executable, os.path.join(ROOT, "bench", "build_metrics.py"), "--check"],
                            capture_output=True, text=True)
    out = (result.stdout or "").strip()
    if result.returncode != 0:
        for line in out.splitlines():
            print("FAIL " + line.replace("FAIL ", ""))
        print("run python3 bench/build_metrics.py and commit the result")
        return 1
    print(out.splitlines()[-1] if out else "metrics match")
    return 0


if __name__ == "__main__":
    sys.exit(main())
