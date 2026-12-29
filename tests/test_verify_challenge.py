"""An answer the edge gave is not the provider's answer, and must not read as drift.

The nightly failed four nights running on providers whose fingerprint was measured against the
origin and whose reply from a datacenter address was a Cloudflare challenge. The tool called that
drift, which is a claim about the provider; it is a fact about the prober. These tests hold the
classification, both halves of it: a challenge page and a block status are not-probed-from-here,
and a page that really changed is still drift.
"""
from __future__ import annotations

import unittest
from unittest import mock

from dangle import verify


def page(status, body):
    return {"chosen": {"url": "https://x.example/", "status": status, "body": body,
                       "body_sha256": "0" * 64, "error": None}}


ENTRY = {"id": "t", "service": "T", "suffixes": ["t.example"], "class": "error_page",
         "match": {"status": [403], "body_all": ["No such app"]}}


class ChallengeIsNotDrift(unittest.TestCase):
    def test_a_cloudflare_challenge_is_not_probed_from_here(self):
        body = "<html><title>Just a moment...</title><body>Checking your browser</body></html>"
        with mock.patch.object(verify.http, "fetch_site", return_value=page(403, body)):
            result = verify.verify_entry(dict(ENTRY))
        self.assertEqual(result["result"], "not_probed_from_here")
        self.assertIn("challenge", result["detail"]["why"])
        self.assertIn("Just a moment", result["detail"]["why"])

    def test_a_block_status_where_a_page_is_recorded_is_not_probed_from_here(self):
        with mock.patch.object(verify.http, "fetch_site", return_value=page(403, "Forbidden")):
            result = verify.verify_entry(dict(ENTRY, match={"status": [404], "body_all": []}))
        self.assertEqual(result["result"], "not_probed_from_here")
        self.assertIn("refusal", result["detail"]["why"])

    def test_a_real_change_is_still_drift(self):
        with mock.patch.object(verify.http, "fetch_site", return_value=page(200, "the app is gone")):
            result = verify.verify_entry(dict(ENTRY))
        self.assertEqual(result["result"], "drift")

    def test_the_recorded_page_still_matches(self):
        with mock.patch.object(verify.http, "fetch_site", return_value=page(403, "No such app here")):
            result = verify.verify_entry(dict(ENTRY))
        self.assertEqual(result["result"], "match")

    def test_the_summary_counts_it_apart_from_drift(self):
        results = [{"result": "match"}, {"result": "drift"}, {"result": "not_probed_from_here"},
                   {"result": "unreachable"}, {"result": "unprobeable"}]
        summary = {
            "entries": len(results),
            "matched": sum(1 for r in results if r["result"] == "match"),
            "drifted": sum(1 for r in results if r["result"] == "drift"),
            "unreachable": sum(1 for r in results if r["result"] == "unreachable"),
            "unprobeable": sum(1 for r in results if r["result"] == "unprobeable"),
            "not_probed_from_here": sum(1 for r in results if r["result"] == "not_probed_from_here"),
        }
        doc = {"summary": dict(summary, mismatched=summary["drifted"] + summary["unreachable"])}
        self.assertEqual(verify.exit_code(doc), 1)
        doc["summary"]["drifted"] = 0
        doc["summary"]["unreachable"] = 0
        doc["summary"]["mismatched"] = 0
        self.assertEqual(verify.exit_code(doc), 0,
                         "a run whose only oddity is an edge answer must not fail the build")


if __name__ == "__main__":
    unittest.main()


BLOCKED = {"id": "agilecrm", "service": "Agile CRM", "suffixes": ["agilecrm.com"], "class": "blocked",
           "match": {"status": [403], "body_all": ["Just a moment..."]}}


class ABlockedEntryChangingHowItSaysNo(unittest.TestCase):
    """A provider that redirects instead of challenging has not drifted.

    The engine's rule for a blocked provider is unverifiable whatever comes back, so the response
    cannot mislead a scan. On 2026-12-29 the nightly went red on three of them answering 302 from a
    GitHub runner where they answer 403 from a laptop - a refusal in different clothes.
    """

    def result_for(self, status, body="<html>moved</html>"):
        with mock.patch.object(verify.http, "fetch_site", return_value=page(status, body)):
            return verify.verify_entry(dict(BLOCKED))

    def test_the_recorded_refusal_still_matches(self):
        self.assertEqual(self.result_for(403)["result"], "match")

    def test_a_redirect_away_is_a_match_and_says_what_it_saw(self):
        result = self.result_for(302)
        self.assertEqual(result["result"], "match")
        self.assertIn("302", result["detail"]["why"])
        self.assertIn("no claimable page", result["detail"]["why"])

    def test_a_page_where_a_block_was_recorded_is_drift(self):
        self.assertEqual(self.result_for(200, "<html>Welcome to the site</html>")["result"], "drift")

    def test_a_server_error_is_drift_because_the_entry_no_longer_describes_it(self):
        self.assertEqual(self.result_for(500)["result"], "drift")
