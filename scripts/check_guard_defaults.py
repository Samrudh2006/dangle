#!/usr/bin/env python3
"""No guard binds a path as a default argument, because that makes the guard untestable.

A default is evaluated once, when the function is defined. `def check(directory=TESTS)` therefore
cannot be pointed at a tree a case has built: the only directory it can ever read is the one that
existed at import time, so its case can only assert that the repository passes. That is an untestable
guard rather than an untested one, and the shared-gate lane found it in check_test_temp_root on
2027-01-02 - the guard bound tests/ at import and could not be asked about anything else.

The fix is mechanical and this guard holds it: default to None and resolve the module constant inside
the call, so a case can pass a directory of its own.

    python3 scripts/check_guard_defaults.py
"""
from __future__ import annotations

import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")

# Functions that may keep a path default, each with the reason it is safe. Empty is the goal: an entry
# here is a guard nobody can point at a tree, and it should be a decision rather than an oversight.
EXEMPT = {}


def path_defaults(path: str) -> list:
    """(function, argument, line) for every default that is a module-level name, in one file."""
    try:
        source = open(path, encoding="utf-8").read()
        tree = ast.parse(source)
    except (OSError, SyntaxError):
        return []
    # Only constants that are paths: a sentinel like WORKTREE = "WORKTREE" binds nothing and can be
    # pointed anywhere, so flagging it would be the guard inventing a fault.
    module_names = set()
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        value = node.value
        is_path = ((isinstance(value, ast.Constant) and isinstance(value.value, str)
                    and (value.value.startswith("/") or os.sep in value.value))
                   or (isinstance(value, ast.Call)
                       and getattr(value.func, "attr", "") in ("join", "dirname", "abspath")))
        if not is_path:
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                module_names.add(target.id)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        args = node.args.args[len(node.args.args) - len(node.args.defaults):]
        for arg, default in zip(args, node.args.defaults):
            if isinstance(default, ast.Name) and default.id in module_names:
                found.append((node.name, arg.arg, default.id, node.lineno))
    return found


def problems(directory: str = None) -> list:
    """Every guard function that binds a module-level name as a default, as sentences."""
    directory = directory or SCRIPTS
    out = []
    for name in sorted(os.listdir(directory)):
        if not name.startswith("check_") or not name.endswith(".py"):
            continue
        for function, argument, constant, line in path_defaults(os.path.join(directory, name)):
            if (name, function, argument) in EXEMPT:
                continue
            out.append("%s:%d %s(%s=%s) binds a path at definition time, so a case cannot point it "
                       "at a tree it built: default to None and resolve %s inside the call"
                       % (name, line, function, argument, constant, constant))
    return out


def main() -> int:
    found = problems()
    for line in found:
        print("  FAIL " + line)
    if found:
        return 1
    print("  ok: no guard binds a path as a default argument; every one can be pointed at a tree a "
          "case built")
    return 0


if __name__ == "__main__":
    sys.exit(main())
