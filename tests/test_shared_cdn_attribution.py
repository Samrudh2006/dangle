"""Five providers moved behind a shared CDN, and the table stopped naming them.

bench/fingerprint_drift.py asked DNS on 2026-12-27 for a random name in each provider's
own zone and five chains came back pointing at cloudfront, fastly or an ELB instead of
at the provider's own hostnames: ghost, helpjuice, launchrock, smugmug and anima. The
chain then matched the CDN entry, so a real dangling host for any of those five would
have been reported as a CDN finding - the wrong provider, and the wrong response rules.

The names below are the answers DNS gave that day, kept here so the fix stays fixed
without a network call in the test.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import engine  # noqa: E402

# id -> (probe host, the CNAME target DNS returned on 2026-12-27)
TODAY = {
    "ghost": ("dangle-drift-check.ghost.io", "ghost.map.fastly.net"),
    "helpjuice": ("dangle-drift-check.helpjuice.com", "d279wn0r5doaz5.cloudfront.net"),
    "launchrock": ("dangle-drift-check.launchrock.com",
                   "legacy-apps-production-2089176803.us-east-1.elb.amazonaws.com"),
    "smugmug": ("dangle-drift-check.smugmug.com", "dq33tynpwunh.cloudfront.net"),
    "anima": ("dangle-drift-check.animaapp.io", "d2bpbxj073a3ev.cloudfront.net"),
}


def chain(host, target):
    return {"name": host, "hops": [{"name": host, "target": target}, {"name": target}]}


class SharedCdnAttributionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fpdb = engine.load_fingerprints()

    def test_the_five_providers_name_themselves_not_the_cdn(self):
        for provider, (host, target) in TODAY.items():
            found = engine.match_provider(chain(host, target), self.fpdb)
            self.assertIsNotNone(found, provider)
            self.assertEqual(found["id"], provider,
                             "%s is attributed to %s" % (provider, found["id"]))
            self.assertTrue(found["matched_on"].startswith("source-zone:"), found["matched_on"])
            self.assertEqual(found["shared_cdn_target"], target)

    def test_a_host_on_the_cdn_itself_is_still_a_cdn_host(self):
        found = engine.match_provider(chain("blog.example.com", "d111111abcdef8.cloudfront.net"),
                                      self.fpdb)
        self.assertEqual(found["id"], "cloudfront")
        self.assertEqual(found["matched_on"], "suffix:cloudfront.net")

    def test_a_bucket_still_names_s3(self):
        found = engine.match_provider(chain("blog.example.com", "acme-assets.s3.amazonaws.com"),
                                      self.fpdb)
        self.assertEqual(found["id"], "aws-s3")

    def test_a_chain_through_a_provider_zone_names_the_provider(self):
        # The classic shape: the customer host CNAMEs to the provider, and the
        # provider's own name is a hop rather than the final target.
        found = engine.match_provider(chain("blog.example.com", "x.smugmug.com"), self.fpdb)
        self.assertEqual(found["id"], "smugmug")

    def test_only_the_infrastructure_entries_are_marked_shared(self):
        shared = sorted(e["id"] for e in self.fpdb["entries"] if e.get("shared_cdn"))
        self.assertEqual(shared, ["cloudfront", "elb", "fastly"])


if __name__ == "__main__":
    unittest.main()
