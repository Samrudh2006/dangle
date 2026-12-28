"""`python3 -m dangle` runs the same entry point as the installed command.

The README's first line is `python3 -m dangle check ...` from a fresh clone, and
without this module that line failed with "No module named dangle.__main__". The CI
step runs the installed command, so it never exercised the way the README tells a
stranger to start.
"""
import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
