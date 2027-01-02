"""One temporary root per run, one directory per case under it.

Why this exists: a night of tests that calls tempfile.mkdtemp() once per case leaves thousands of
directories behind, and the box eventually answers the next mkdir with `cannot create directory
'/tmp/...': Too many links`. Nothing in the change under test caused that, and the failure reads
exactly like a broken change. One root per run, one numbered directory per case under it, removed
once when the process exits, keeps a long run flat however many cases it makes.

    from temp_root import mkcase
    tmp = mkcase()
"""
from __future__ import annotations

import atexit
import itertools
import os
import shutil
import tempfile

_RUN_ROOT = tempfile.mkdtemp(prefix="dangle-tests-")
atexit.register(shutil.rmtree, _RUN_ROOT, True)

_CASES = itertools.count(1)


def mkcase() -> str:
    """Return a fresh, empty directory belonging to one case, under this run's root."""
    path = os.path.join(_RUN_ROOT, "case-%04d" % next(_CASES))
    os.makedirs(path)
    return path


def run_root() -> str:
    """The one root this run's case directories live under."""
    return _RUN_ROOT
