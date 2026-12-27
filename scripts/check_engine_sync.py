#!/usr/bin/env python3
"""The page's engine has to be the package, byte for byte.

A page that loads its code from a CDN at run time can serve a newer sentence over
an older engine and no local run will notice. This guard is the other half of
scripts/sync_engine.py: it fails when a shipped module differs from the package,
when one is missing, or when docs/engine holds something the package does not.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> int:
    result = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "sync_engine.py"), "--check"],
                            capture_output=True, text=True)
    out = (result.stdout or "").strip()
    if result.returncode != 0:
        for line in out.splitlines():
            print("FAIL " + line.replace("FAIL ", ""))
        return 1
    # The page's own list has to name exactly the shipped set: a module added to the
    # package but not to FILES is a page that silently runs without it.
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    from sync_engine import shipped_files
    with open(os.path.join(ROOT, "docs", "console.html"), encoding="utf-8") as fh:
        page = fh.read()
    match = re.search(r"var FILES = \[(.*?)\];", page, re.S)
    if not match:
        print("FAIL docs/console.html has no FILES list")
        return 1
    listed = sorted(re.findall(r'"([^"]+)"', match.group(1)))
    shipped = shipped_files()
    if listed != shipped:
        missing = [n for n in shipped if n not in listed]
        extra = [n for n in listed if n not in shipped]
        if missing:
            print("FAIL the console does not load %s" % ", ".join(missing))
        if extra:
            print("FAIL the console loads %s, which is not in the package" % ", ".join(extra))
        return 1
    if 'var BASE = "./engine/"' not in page:
        print("FAIL the console does not load its engine from ./engine/")
        return 1
    print((out.splitlines()[-1] if out else "engine in sync") +
          "; the console loads all %d from ./engine/" % len(shipped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
