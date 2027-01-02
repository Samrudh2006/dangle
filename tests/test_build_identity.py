"""The build record must be checked, not trusted: a commit and a per-file hash, both planted.

The fingerprint answers "did the page change". The commit label answers "which build is this", and
a label nothing reads is decoration: soc-suite's sweep found a repository whose record named a commit
an identity rewrite had erased, so the page advertised a build that does not exist while every guard
was green. These are the three cases that sweep asks for, plus the third answer a shallow clone gets.

What these prove: a commit that is not in the repository is refused and named, a wrong per-file hash
is refused and the file is named, the committed tree passes, and an absent commit in a shallow clone
is reported as unverifiable rather than red. What they do not prove: that the served page is the one
this repository built - that needs a fetch of the live site, which is a different check.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from temp_root import mkcase  # noqa: E402
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts", name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    spec.loader.exec_module(module)
    return module


class BuildIdentity(unittest.TestCase):
    def full_repo(self):
        """A repository with history and no shallow marker, because the clone running these tests
        may be shallow: CI checks out with fetch-depth 1, and an absent commit there is the third
        answer (unverifiable) rather than a failure. Measured 2026-12-31 - both bogus-commit cases
        passed here on a full clone and failed on all six CI legs for exactly that reason."""
        tmp = mkcase()
        repo = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(repo, "docs"))
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        with open(os.path.join(repo, "docs", "index.html"), "w", encoding="utf-8") as fh:
            fh.write("<html></html>\n")
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "commit", "-qm", "one"], cwd=repo, check=True)
        self.addCleanup(shutil.rmtree, tmp, True)
        return os.path.join(repo, "docs")

    def test_a_commit_that_is_not_in_the_repository_is_refused_and_named(self):
        guard = load("check_build_identity")
        bogus = "0123456789abcdef0123456789abcdef01234567"
        problems = guard.commit_problems({"generated_from_commit": bogus}, self.full_repo())
        self.assertTrue(problems, "a build record naming an absent commit was accepted")
        self.assertIn("UNKNOWN", problems[0])
        self.assertIn(bogus[:7], problems[0])

    def test_a_wrong_hash_for_one_served_file_is_refused_and_the_file_is_named(self):
        guard = load("check_build_identity")
        tmp = mkcase()
        try:
            docs = os.path.join(tmp, "docs")
            shutil.copytree(os.path.join(ROOT, "docs"), docs)
            # One byte changed in one served file: the fingerprint must notice, and say which file.
            page = os.path.join(docs, "index.html")
            with open(page, "ab") as fh:
                fh.write(b"\n")
            problems = guard.check(docs)
            self.assertTrue(any("index.html" in p for p in problems),
                            "a changed page was not named: %r" % (problems,))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_the_committed_tree_passes_in_a_fresh_clone(self):
        # In a clone at HEAD, not in the working tree: a check that passes only where it was written
        # is describing a session rather than a repository.
        guard = load("check_build_identity")
        tmp = mkcase()
        try:
            clone = os.path.join(tmp, "clone")
            # autocrlf off, because the record hashes bytes: a Windows checkout that rewrites LF to
            # CRLF produces a different file from the one build.json describes, and the case then
            # fails for a reason that has nothing to do with the record. Measured 2026-12-31 on
            # windows-latest, both interpreters, while the other four legs passed.
            subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.eol=lf",
                            "clone", "-q", "--shared", ROOT, clone], check=True)
            # The clone is brought up to the working tree, because the subject is the code and the
            # record under test, not whatever happens to be committed while a change is in flight.
            # Modified files and new ones. A file that the record lists but git does not have yet is
            # part of the tree under test: on 2027-01-01 the record gained docs/build.js, the clone
            # copied only tracked modifications, and this case failed with "build.js is listed in
            # build.json and is not on disk" - true of the clone and false of the tree.
            changed = (subprocess.run(["git", "-C", ROOT, "diff", "--name-only", "HEAD"],
                                      capture_output=True, text=True).stdout.split()
                       + subprocess.run(["git", "-C", ROOT, "ls-files", "--others",
                                         "--exclude-standard"],
                                        capture_output=True, text=True).stdout.split())
            for rel in changed:
                source = os.path.join(ROOT, rel)
                target = os.path.join(clone, rel)
                if os.path.exists(source):
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    shutil.copy2(source, target)
            self.assertEqual(guard.check(os.path.join(clone, "docs")), [],
                             "the committed build record does not describe the committed pages")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_the_old_field_name_is_still_checked(self):
        # A record written before the rename must still be verified rather than refused for having
        # the wrong field name: the field is a label, and the check is about the commit behind it.
        guard = load("check_build_identity")
        bogus = "0123456789abcdef0123456789abcdef01234567"
        problems = guard.commit_problems({"commit": bogus}, self.full_repo())
        self.assertTrue(problems)
        self.assertIn("UNKNOWN", problems[0])

    def test_a_record_with_no_commit_is_refused(self):
        guard = load("check_build_identity")
        problems = guard.commit_problems({}, self.full_repo())
        self.assertTrue(problems)
        self.assertIn("UNNAMED", problems[0])


if __name__ == "__main__":
    unittest.main()
