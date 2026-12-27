"""certspotter is read to the last page, not the first.

One page is 100 issuances and it under-reports badly: huntington.com returned 314
names from one page and 648 from six. These pin the loop without touching the
network.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import enumerate as enum_mod  # noqa: E402


def page(names, last_id, size=100):
    """A page of `size` issuances: the loop only continues on a full page."""
    rows = [{"id": "%s-%d" % (last_id, i), "dns_names": ["filler%d.%s" % (i, names[0])]}
            for i in range(size - len(names))]
    rows += [{"id": "%s-%s" % (last_id, i), "dns_names": [n]} for i, n in enumerate(names)]
    rows[-1]["id"] = last_id
    return rows


class CertspotterPagesTest(unittest.TestCase):
    def setUp(self):
        self._get = enum_mod._get
        self.calls = []

    def tearDown(self):
        enum_mod._get = self._get

    def test_it_follows_pages_until_one_is_short(self):
        # The second page is short, which is the signal to stop.
        pages = [page(["a.example.com"], "id1"), page(["b.example.com"], "id2", size=50)]
        def fake(url, timeout):
            self.calls.append(url)
            return (pages[len(self.calls) - 1] if len(self.calls) <= len(pages) else [], 200, None)
        enum_mod._get = fake
        result = enum_mod.from_certspotter("example.com", 10.0)
        self.assertEqual(result["pages"], 2)
        self.assertIn("a.example.com", result["names"])
        self.assertIn("b.example.com", result["names"])

    def test_a_first_page_failure_is_reported_as_before(self):
        enum_mod._get = lambda url, timeout: (None, 429, "http_429")
        result = enum_mod.from_certspotter("example.com", 10.0)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "http_429")
        self.assertEqual(result["names"], [])

    def test_a_later_page_failure_keeps_what_it_has(self):
        first = page(["a.example.com"], "id1")
        calls = {"n": 0}
        def fake(url, timeout):
            calls["n"] += 1
            return (first, 200, None) if calls["n"] == 1 else (None, 502, "http_502")
        enum_mod._get = fake
        result = enum_mod.from_certspotter("example.com", 10.0)
        self.assertTrue(result["ok"])
        self.assertIn("a.example.com", result["names"])


if __name__ == "__main__":
    unittest.main()
