"""A served page that matches nothing this repository ever committed has to be refused.

check_live.py asks one question: is the site serving what the repository holds? Its only case ran it
against the live site, which proves the guard accepts a healthy deployment and says nothing about
whether it can refuse a wrong one. These cases answer the guard's own question with an instrument that
is not the network: fetch is replaced, so the served bytes are known and the rest of the decision - the
comparison against the committed file, HEAD, the previous build and the older builds - is the real code.

Three cases, because the guard has three answers and they are not the same thing:
  bytes that match nothing this repository ever held are a problem;
  bytes that cannot be fetched at all are unverified, not a problem - the guard could not ask;
  the committed page itself is what a matching deployment looks like.
"""
from __future__ import annotations

import os
import sys
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_live  # noqa: E402

FIRST = check_live.PAGES[0]
COMMITTED = open(os.path.join(ROOT, FIRST[1]), encoding="utf-8").read()


def served(text=None, exc=None):
    """A fetch that answers with these bytes, or refuses the way an unreachable host does."""
    def fetch(url, timeout=20.0):
        if exc is not None:
            raise exc
        return text
    return fetch


class Live(unittest.TestCase):
    def test_a_page_that_matches_nothing_committed_is_refused(self):
        with mock.patch.object(check_live, "fetch", served("<html>a build nobody committed</html>")):
            problems, unverified = check_live.compare()
        self.assertTrue(problems, "a page matching nothing in this repository was accepted")
        self.assertTrue(any("differs from" in p for p in problems), problems)

    def test_a_page_that_could_not_be_fetched_is_unverified_not_a_problem(self):
        """The guard could not ask the question: that is not the same as a wrong answer."""
        with mock.patch.object(check_live, "fetch",
                               served(exc=urllib.error.URLError("no route to host"))):
            problems, unverified = check_live.compare()
        self.assertEqual(problems, [], "an unreachable site was reported as a wrong page: %s" % problems)
        self.assertTrue(unverified, "an unreachable site was reported as nothing at all")

    def test_the_committed_page_is_what_a_matching_deployment_looks_like(self):
        """Each URL answers with the bytes of the file the guard expects behind it, so the pass is
        the guard's own comparison and not one artefact standing in for all thirteen."""
        by_path = {check_live.BASE + url: (path, binary) for url, path, binary in check_live.targets()}

        def committed(url, timeout=20.0):
            path, binary = by_path[url]
            mode = "rb" if binary else "r"
            with open(os.path.join(ROOT, path), mode, **({} if binary else {"encoding": "utf-8"})) as fh:
                return fh.read()

        with mock.patch.object(check_live, "fetch", committed):
            problems, _unverified = check_live.compare()
        self.assertFalse(any("differs from" in p for p in problems),
                         "the committed page was reported as differing from itself: %s" % problems)


if __name__ == "__main__":
    unittest.main()
