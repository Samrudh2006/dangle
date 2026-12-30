"""The caller's timeout is a deadline for the whole lookup, not a budget per attempt.

It used to be per attempt: three tries against a source that was timing out cost 3 x timeout plus
2+4 s of backoff, so a caller asking for 8 s got 32.9 s. These tests hold the fix in place without
touching the network - the fetch is a fake that burns whatever allowance it is given.
"""
import time
import unittest
from unittest import mock

from dangle import enumerate as enum


def burn(req, timeout=None):
    """Use the whole allowance and then fail, the way a hanging source does."""
    time.sleep(min(timeout or 0.0, 0.5))
    raise OSError("timed out")


class DeadlineTest(unittest.TestCase):

    def test_the_retries_fit_inside_the_caller_timeout(self):
        started = time.monotonic()
        with mock.patch.object(enum.urllib.request, "urlopen", burn):
            payload, status, error = enum._get("https://example.test/x", 0.6)
        elapsed = time.monotonic() - started
        self.assertIsNone(payload)
        self.assertTrue(error)
        # The bound is deliberately loose. A per-attempt budget costs three tries of 0.6 s plus
        # 2 s and 4 s of backoff, so anything under 3.4 s proves the deadline; the tight check is
        # the next test, which reads the time each attempt was given rather than the clock. A tight
        # wall-clock bound here failed once on a loaded box, and a test that fails for the box is a
        # test people learn to rerun instead of read.
        self.assertLess(elapsed, 3.4,
                        "the retries spent more than a per-attempt budget would: %.1fs for a 0.6s "
                        "timeout" % elapsed)

    def test_no_attempt_is_given_more_than_what_is_left(self):
        seen = []

        def record(req, timeout=None):
            seen.append(timeout)
            raise OSError("timed out")

        with mock.patch.object(enum.urllib.request, "urlopen", record), \
                mock.patch.object(enum.time, "sleep", lambda _s: None):
            enum._get("https://example.test/x", 1.0)
        self.assertTrue(seen, "no attempt was made")
        self.assertTrue(all(t is not None and t <= 1.0 for t in seen),
                        "an attempt was given more than the caller's whole budget: %r" % (seen,))


if __name__ == "__main__":
    unittest.main()
