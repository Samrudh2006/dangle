"""The temp-root guard has to refuse the shapes a text match cannot see.

check_test_temp_root.py is the guard on "no test module makes its own temporary directory". It
landed on 2027-01-02 and its census entry read "no case that has ever made it fail", which is the
same decoration one level up: a guard nobody has watched refuse.

The first case breaks the shape the guard was written for - a plain `tempfile.mkdtemp()` in a test
module. The next two break the shapes the first version of the guard, which matched text, could not
see: a bare `mkdtemp()` after `from tempfile import mkdtemp`, and the same call under an alias. Those
are the ones a grep-based sweep undercounted, so they are the ones the case has to plant.

The rest are controls, and they are here for the other direction: the run root's own module is
allowed to make the one directory, a module that declares a run root of its own is allowed, a module
that never touches tempfile is accepted, and a module that does not parse is not counted as an
offender. A guard that failed all of these would be as wrong as one that passed them all.

Every directory comes from tests/temp_root.py's mkcase(): a case that made its own would be the
fault this guard exists to catch.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_test_temp_root  # noqa: E402
import unittest


def module(directory: str, name: str, source: str) -> str:
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(source)
    return path


def run_guard(guard, directory: str):
    """Run the guard's own entry point over `directory`, the way the gate runs it over tests/.

    The module is passed in rather than imported here so that each case names the guard it is a case
    for: the census reads a case by the module it uses, and a case that reached the guard only
    through a helper that imported it would be invisible to it.

    The guard reads its target from a module constant, so the case points that constant at a
    directory it built. Calling `offenders()` alone would skip the exit code and the message, which
    are the parts the gate reads.
    """
    saved = guard.TESTS
    guard.TESTS = directory
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            code = guard.main([])
    finally:
        guard.TESTS = saved
    return code, out.getvalue()


class TheGuardRefuses(unittest.TestCase):
    def test_a_test_module_calling_tempfile_mkdtemp_is_refused(self):
        directory = mkcase()
        module(directory, "test_leaky.py",
               "import tempfile\n\n\ndef test_one():\n"
               "    return tempfile.mkdtemp(prefix='leak-')\n")
        code, printed = run_guard(check_test_temp_root, directory)
        self.assertNotEqual(code, 0, "the guard accepted a test module calling tempfile.mkdtemp")
        self.assertIn("PROBLEM", printed)
        self.assertIn("test_leaky.py:5", printed)

    def test_a_bare_mkdtemp_from_an_import_is_refused(self):
        directory = mkcase()
        module(directory, "test_bare.py",
               "from tempfile import mkdtemp\n\n\ndef test_one():\n"
               "    return mkdtemp(prefix='leak-')\n")
        code, printed = run_guard(check_test_temp_root, directory)
        self.assertNotEqual(code, 0, "the guard accepted a bare mkdtemp() from an import")
        self.assertIn("test_bare.py:5", printed)

    def test_an_aliased_import_is_refused(self):
        directory = mkcase()
        module(directory, "test_aliased.py",
               "from tempfile import mkdtemp as scratch\n\n\ndef test_one():\n"
               "    return scratch(prefix='leak-')\n")
        code, printed = run_guard(check_test_temp_root, directory)
        self.assertNotEqual(code, 0, "the guard accepted mkdtemp under an alias")
        self.assertIn("test_aliased.py:5", printed)

    def test_one_offender_among_clean_modules_is_refused(self):
        directory = mkcase()
        module(directory, "test_clean.py", "import os\n\n\ndef test_one(tmp_path):\n"
                                           "    assert os.path.isdir(tmp_path)\n")
        module(directory, "test_leaky.py",
               "import tempfile\n\n\ndef test_one():\n    return tempfile.mkdtemp()\n")
        code, printed = run_guard(check_test_temp_root, directory)
        self.assertNotEqual(code, 0, "the guard accepted a directory holding one offender")
        self.assertIn("1 test module(s)", printed)


class TheGuardAccepts(unittest.TestCase):
    def test_the_run_root_module_is_allowed(self):
        directory = mkcase()
        module(directory, "temp_root.py",
               "import tempfile\n\n_RUN_ROOT = tempfile.mkdtemp(prefix='run-')\n")
        code, printed = run_guard(check_test_temp_root, directory)
        self.assertEqual(code, 0, "the guard refused the run root's own module: %s" % printed)

    def test_a_module_declaring_its_own_run_root_is_allowed(self):
        directory = mkcase()
        module(directory, "test_declares.py",
               "import tempfile\n\n_RUN_ROOT = tempfile.mkdtemp(prefix='case-')\n")
        code, printed = run_guard(check_test_temp_root, directory)
        self.assertEqual(code, 0, "the guard refused a declared run root: %s" % printed)

    def test_a_module_that_never_touches_tempfile_is_accepted(self):
        directory = mkcase()
        module(directory, "test_clean.py", "def test_one(tmp_path):\n    assert tmp_path\n")
        code, printed = run_guard(check_test_temp_root, directory)
        self.assertEqual(code, 0)
        self.assertIn("ok", printed)

    def test_a_module_that_does_not_parse_is_not_counted(self):
        directory = mkcase()
        module(directory, "test_broken.py", "import tempfile\ndef test_one(:\n    tempfile.mkdtemp()\n")
        code, printed = run_guard(check_test_temp_root, directory)
        self.assertEqual(code, 0, "a module that does not parse was counted as an offender: %s"
                         % printed)


if __name__ == "__main__":
    unittest.main()
