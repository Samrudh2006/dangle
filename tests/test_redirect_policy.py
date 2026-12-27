"""The redirect policy: what a host under test is allowed to point this tool at.

The host supplies the URL, so a 302 from it must not reach anything the tool can
reach and the person cannot. These pin the four decisions the policy makes, including
the one a name check would get wrong: a public name that resolves to the metadata
address.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import http  # noqa: E402


class RedirectPolicyTest(unittest.TestCase):
    def setUp(self):
        self._resolve = http.resolve_addresses

    def tearDown(self):
        http.resolve_addresses = self._resolve

    def test_a_same_host_hop_to_a_public_address_is_allowed(self):
        http.resolve_addresses = lambda host: (["93.184.216.34"], None)
        allowed, reason = http.redirect_allowed("example.com", "https://example.com/next")
        self.assertTrue(allowed, reason)

    def test_a_hop_to_another_host_is_refused(self):
        http.resolve_addresses = lambda host: (["93.184.216.34"], None)
        allowed, reason = http.redirect_allowed("example.com", "https://elsewhere.example/next")
        self.assertFalse(allowed)
        self.assertIn("host changed", reason)

    def test_a_public_name_resolving_to_the_metadata_address_is_refused(self):
        # The name check passes this; only the address check catches it.
        http.resolve_addresses = lambda host: (["169.254.169.254"], None)
        allowed, reason = http.redirect_allowed("example.com", "https://example.com/next")
        self.assertFalse(allowed)
        self.assertIn("metadata address", reason)

    def test_loopback_and_private_addresses_are_refused(self):
        for address, why in (("127.0.0.1", "loopback"), ("10.1.2.3", "private"),
                             ("100.64.0.7", "carrier-grade"), ("169.254.1.1", "link-local")):
            http.resolve_addresses = lambda host, a=address: ([a], None)
            allowed, reason = http.redirect_allowed("example.com", "https://example.com/next")
            self.assertFalse(allowed, address)
            self.assertIn(why, reason, address)

    def test_a_non_http_scheme_is_refused(self):
        allowed, reason = http.redirect_allowed("example.com", "file:///etc/passwd")
        self.assertFalse(allowed)
        self.assertIn("scheme", reason)

    def test_a_resolution_failure_is_refused_rather_than_followed(self):
        http.resolve_addresses = lambda host: ([], "resolution failed: test")
        allowed, reason = http.redirect_allowed("example.com", "https://example.com/next")
        self.assertFalse(allowed)
        self.assertIn("resolution failed", reason)


if __name__ == "__main__":
    unittest.main()
