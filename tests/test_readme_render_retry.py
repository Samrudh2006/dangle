#!/usr/bin/env python3
"""A CDN having a moment is not a broken README.

On 2026-12-28 the guards job in CI went red because raw.githubusercontent answered 503
once for a README image, while every other guard on the same commit passed. The fix is a
retry, and the fix is only safe if a real 404 still fails: these tests hold both ends.
"""
from __future__ import annotations

import importlib.util
import os
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = importlib.util.spec_from_file_location("check_readme_render",
                                              os.path.join(ROOT, "scripts", "check_readme_render.py"))
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)


class FakeResponse:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class RetryTest(unittest.TestCase):
    def setUp(self):
        self.slept = []
        self._sleep = guard.time.sleep
        guard.time.sleep = lambda s: self.slept.append(s)

    def tearDown(self):
        guard.time.sleep = self._sleep
        guard.urllib.request.urlopen = self._urlopen

    def patch(self, codes):
        self._urlopen = guard.urllib.request.urlopen
        seen = {"n": 0}

        def fake(req, timeout=None):
            code = codes[min(seen["n"], len(codes) - 1)]
            seen["n"] += 1
            if code >= 400:
                raise urllib.error.HTTPError(req.full_url, code, "x", {}, None)
            return FakeResponse(code)

        guard.urllib.request.urlopen = fake

    def test_a_503_that_clears_is_not_a_problem(self):
        self.patch([503, 200])
        net = guard.Net(offline=False)
        self.assertEqual(net.status("https://example.test/img.svg"), 200)
        self.assertFalse(net.unstable)

    def test_a_503_that_never_clears_is_unverified_not_broken(self):
        self.patch([503])
        net = guard.Net(offline=False)
        self.assertIsNone(net.status("https://example.test/img.svg"))
        self.assertTrue(net.unstable)
        self.assertEqual(net.skipped, 1)
        self.assertEqual(len(self.slept), guard.RETRIES)

    def test_a_404_still_fails(self):
        self.patch([404])
        net = guard.Net(offline=False)
        self.assertEqual(net.status("https://example.test/img.svg"), 404)
        self.assertEqual(self.slept, [])

    def test_the_answer_is_cached(self):
        self.patch([200])
        net = guard.Net(offline=False)
        self.assertEqual(net.status("https://example.test/img.svg"), 200)
        self.assertEqual(net.status("https://example.test/img.svg"), 200)


if __name__ == "__main__":
    unittest.main()
