"""Verdict logic. Every test pins one decision the engine is allowed to make."""
import os
import unittest
from unittest import mock

from dangle import engine


def chain(hops, target_status="NOERROR", answered=True):
    return {"name": hops[0]["name"], "hops": hops, "target": hops[-1].get("target") or hops[-1]["name"],
            # The chain carries the final hop's addresses, which is what the engine reads to
            # tell "resolves to something" from "answers with no address at all".
            "target_status": target_status,
            "addresses": hops[-1].get("addresses") or [], "answered": answered}


def cname(name, target):
    return {"name": name, "status": "CNAME", "target": target, "resolver": "test"}


def terminal(name, status="NOERROR"):
    return {"name": name, "status": status, "addresses": ["203.0.113.7"], "resolver": "test"}


class FakeHttp:
    def __init__(self, status=None, body="", error=None, tls_error=None):
        self.payload = {"attempts": [{"url": "https://x/", "status": status, "error": error}],
                        "chosen": {"url": "https://x/", "status": status, "final_url": "https://x/",
                                   "headers": {}, "body": body, "body_sha256": "0" * 64,
                                   "body_bytes": len(body), "elapsed_ms": 1, "error": error,
                                   "error_class": "tls" if tls_error else None},
                        "tls_error": tls_error}

    def __call__(self, host, timeout=10.0):
        return self.payload


class NoAddressIsDeadTest(unittest.TestCase):
    def setUp(self):
        self.fpdb = engine.load_fingerprints()

    def test_a_target_that_answers_with_no_address_is_a_dead_cname(self):
        # CloudFront answers NOERROR with an empty answer for a deleted distribution, and
        # five real company hosts read "unverifiable" for that until 2026-12-28.
        hops = [cname("api.docs.example.com", "d18ab3jea8g7s5.cloudfront.net"),
                {"name": "d18ab3jea8g7s5.cloudfront.net", "status": "NOERROR", "addresses": []}]
        fake = chain(hops)
        # A negative now needs a second attempt that agrees (D-29); this test is about what the
        # engine does with an empty answer once it is confirmed.
        with mock.patch.object(engine.dns, "cname_chain", return_value=fake), \
                mock.patch.object(engine, "_second_attempt",
                                  return_value={"stands": True, "status": "NOERROR"}):
            record = engine.check_host("api.docs.example.com", self.fpdb, timeout=1.0, do_http=False)
        self.assertEqual(record["verdict"], engine.DEAD)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.fpdb = engine.load_fingerprints()

    def run_host(self, hops, target_status="NOERROR", http=None, do_http=True, confirm=None):
        # A negative answer decides a verdict only when a second attempt agrees (D-29). These tests
        # are about the verdict logic given a confirmed answer, so the second attempt stands here.
        with mock.patch.object(engine.dns, "cname_chain", return_value=chain(hops, target_status)), \
                mock.patch.object(engine, "_second_attempt",
                                  return_value={"stands": True, "status": "NXDOMAIN"}):
            with mock.patch.object(engine.http, "fetch_site", FakeHttp(**http) if http else FakeHttp()):
                return engine.check_host(hops[0]["name"], self.fpdb, do_http=do_http, confirm=confirm)

    def test_no_cname_is_never_a_candidate(self):
        record = self.run_host([terminal("www.example.com")])
        self.assertEqual(record["verdict"], engine.NOT_A_CANDIDATE)

    def test_cname_into_a_provider_with_its_unclaimed_page_is_a_finding(self):
        record = self.run_host([cname("blog.example.com", "someone.github.io"), terminal("someone.github.io")],
                               http={"status": 404, "body": "<h1>There isn't a GitHub Pages site here.</h1>"})
        self.assertEqual(record["verdict"], engine.FINDING)
        self.assertEqual(record["provider"]["id"], "github-pages")
        self.assertIn("matched_fingerprint", record["evidence"])

    def test_s3_bucket_finding_names_the_bucket_error(self):
        record = self.run_host([cname("files.example.com", "acme-assets.s3.amazonaws.com"),
                                terminal("acme-assets.s3.amazonaws.com")],
                               http={"status": 404, "body": "<Error><Code>NoSuchBucket</Code></Error>"})
        self.assertEqual(record["verdict"], engine.FINDING)
        self.assertEqual(record["provider"]["id"], "aws-s3")

    def test_the_s3_canonical_endpoint_is_still_s3(self):
        # The record of the console run caught this: S3 moved its canonical hostname
        # to s3-w.us-east-1.amazonaws.com / s3-1-w.amazonaws.com, the table still
        # matched only "s3.amazonaws.com", and a real dangling bucket came back
        # not_a_candidate. The target names below are the ones DNS returned on
        # 2026-12-28, not the ones the table was written against.
        for target in ("acme-assets.s3-w.us-east-1.amazonaws.com",
                       "acme-assets.s3-r-w.us-east-1.amazonaws.com",
                       "s3-1-w.amazonaws.com"):
            record = self.run_host([cname("files.example.com", target), terminal(target)],
                                   http={"status": 404, "body": "<Error><Code>NoSuchBucket</Code></Error>"})
            self.assertEqual(record["provider"]["id"], "aws-s3", target)

    def test_a_live_site_behind_the_provider_is_claimed_not_a_finding(self):
        record = self.run_host([cname("docs.example.com", "acme.github.io"), terminal("acme.github.io")],
                               http={"status": 200, "body": "<html>our real documentation</html>"})
        self.assertEqual(record["verdict"], engine.CLAIMED)

    def test_a_changed_provider_page_is_a_candidate_not_a_finding(self):
        record = self.run_host([cname("docs.example.com", "acme.github.io"), terminal("acme.github.io")],
                               http={"status": 404, "body": "<html>we redesigned our error page</html>"})
        self.assertEqual(record["verdict"], engine.CANDIDATE)
        self.assertIn("fingerprint may be stale", record["reason"])

    def test_generic_not_found_page_is_only_a_candidate(self):
        record = self.run_host([cname("blog.example.com", "acme.readme.io"), terminal("acme.readme.io")],
                               http={"status": 404, "body": "Not Found"})
        self.assertEqual(record["verdict"], engine.CANDIDATE)

    def test_a_waf_challenge_is_unverifiable(self):
        record = self.run_host([cname("help.example.com", "acme.zendesk.com"), terminal("acme.zendesk.com")],
                               http={"status": 403, "body": "<title>Just a moment...</title>"})
        self.assertEqual(record["verdict"], engine.UNVERIFIABLE)

    def test_a_missing_cname_target_at_a_claimable_provider_is_not_a_finding(self):
        # It was one until D-12: what is measured is that the name does not exist, and
        # that names nobody registered in the zone do not either. What is not measured
        # is that a deleted resource's name returns to that state at this provider, which
        # is the step a finding needs. The project's own two-resolver verification
        # refused to confirm exactly this shape, so the tool no longer asserts it.
        record = self.run_host([cname("app.example.com", "acme-app.azurewebsites.net"),
                                terminal("acme-app.azurewebsites.net", "NXDOMAIN")], target_status="NXDOMAIN")
        self.assertEqual(record["verdict"], engine.UNVERIFIABLE)
        self.assertIn("one observation and not a finding", record["reason"])

    def test_an_empty_answer_at_a_claimable_provider_is_still_a_finding(self):
        # The other half of D-12: NoError with no address is a state the project measured
        # at these providers, so it stays a finding when the second opinion confirms it.
        record = self.run_host([cname("app.example.com", "acme-app.azurewebsites.net"),
                                {"name": "acme-app.azurewebsites.net", "status": "NOERROR",
                                 "addresses": [], "resolver": "test"}], target_status="NOERROR",
                               confirm=lambda *a, **k: {"verdict": "confirmed", "why": "both agreed"})
        self.assertEqual(record["verdict"], engine.FINDING)
        self.assertEqual(record["reason"], "cname_target_missing_and_name_is_claimable")
        self.assertEqual(record["evidence"]["second_opinion"]["verdict"], "confirmed")

    def test_an_empty_answer_a_second_resolver_contradicts_is_not_a_finding(self):
        record = self.run_host([cname("app.example.com", "acme-app.azurewebsites.net"),
                                {"name": "acme-app.azurewebsites.net", "status": "NOERROR",
                                 "addresses": [], "resolver": "test"}], target_status="NOERROR",
                               confirm=lambda *a, **k: {"verdict": "not_confirmed",
                                                        "why": "google did not confirm it"})
        self.assertEqual(record["verdict"], engine.UNVERIFIABLE)
        self.assertIn("one observation and not a finding", record["reason"])

    def test_an_empty_answer_only_one_resolver_could_see_is_not_a_finding(self):
        # A browser can reach one DoH resolver, so the console lands here: the question
        # was never put twice, and the verdict says so instead of claiming a finding.
        record = self.run_host([cname("app.example.com", "acme-app.azurewebsites.net"),
                                {"name": "acme-app.azurewebsites.net", "status": "NOERROR",
                                 "addresses": [], "resolver": "test"}], target_status="NOERROR",
                               confirm=lambda *a, **k: {"verdict": "single_source",
                                                        "why": "only 1 resolver answered, so the question was never put twice"})
        self.assertEqual(record["verdict"], engine.UNVERIFIABLE)
        self.assertIn("never put twice", record["reason"])

    def test_a_missing_cname_target_at_cloudfront_is_not_claimable(self):
        record = self.run_host([cname("cdn.example.com", "d111111abcdef8.cloudfront.net"),
                                terminal("d111111abcdef8.cloudfront.net", "NXDOMAIN")], target_status="NXDOMAIN")
        self.assertEqual(record["verdict"], engine.DEAD)

    def test_resolver_failure_is_unknown_not_missing(self):
        record = self.run_host([terminal("www.example.com")], target_status="UNANSWERED")
        with mock.patch.object(engine.dns, "cname_chain",
                               return_value={"answered": False, "hops": [], "target": "", "target_status": "UNANSWERED"}):
            record = engine.check_host("www.example.com", self.fpdb)
        self.assertEqual(record["verdict"], engine.UNRESOLVED)
        self.assertIn("unknown, not missing", record["evidence"]["note"])

    def test_dns_only_mode_never_calls_http(self):
        with mock.patch.object(engine.http, "fetch_site", side_effect=AssertionError("http must not be called")):
            record = self.run_host([cname("blog.example.com", "acme.github.io"), terminal("acme.github.io")],
                                   do_http=False)
        self.assertEqual(record["verdict"], engine.CANDIDATE)
        self.assertEqual(record["reason"], "dns_only_run")

    def test_a_wildcard_provider_is_unverifiable(self):
        record = self.run_host([cname("cdn.example.com", "abc.cloudfront.net"), terminal("abc.cloudfront.net")],
                               http={"status": 403, "body": "The request could not be satisfied"})
        self.assertEqual(record["verdict"], engine.UNVERIFIABLE)

    def test_summary_counts_every_verdict(self):
        results = [{"verdict": engine.FINDING}, {"verdict": engine.FINDING}, {"verdict": engine.CLAIMED},
                   {"verdict": engine.UNVERIFIABLE}, {"verdict": engine.NOT_A_CANDIDATE}]
        s = engine.summarise(results)
        self.assertEqual(s["findings"], 2)
        self.assertEqual(s["hosts_checked"], 5)
        self.assertEqual(s["claimed"] + s["not_a_candidate"], 2)

    def test_scan_survives_one_host_raising(self):
        def boom(host, *a, **kw):
            raise RuntimeError("boom")
        with mock.patch.object(engine, "check_host", side_effect=boom):
            results = engine.scan(["a.example.com", "b.example.com"], self.fpdb, concurrency=2)
        self.assertEqual(len(results), 2)
        self.assertTrue(all(r["verdict"] == engine.UNRESOLVED for r in results))
        self.assertIn("boom", results[0]["reason"])


if __name__ == "__main__":
    unittest.main()


class PageNumberTests(unittest.TestCase):
    """The page's figures must be the ones the committed benchmark produces."""

    def test_the_page_numbers_match_the_benchmark(self):
        import subprocess
        import sys
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        result = subprocess.run([sys.executable, os.path.join(root, "scripts", "check_page.py")],
                                cwd=root, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
