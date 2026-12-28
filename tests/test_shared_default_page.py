"""A page two names share is not a missing resource.

The rule was added after a confirmed false positive: connect.docs.salesforce.com CNAMEs to
tokyo-6026.herokussl.com, and that zone answers unregistered names, its apex, www and an
allocated name with the same 19-byte "404 page not found". The provider's fingerprint says
its unclaimed page contains "No such app"; the differential never asked. These tests pin the
three answers the rule can give, including the one that must never fire: an uncaptured page
is not evidence against a finding.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import engine  # noqa: E402

PROVIDER = {"id": "heroku", "match": {"status": [404], "body_all": ["No such app"]}}


def measured(head):
    return {"unregistered": [{"name": "x.herokussl.com", "status": 404, "head": head}]}


class SharedDefaultPageTest(unittest.TestCase):
    def test_a_page_without_the_marker_is_flagged(self):
        self.assertEqual(engine._marker_missing(PROVIDER, measured("404 page not found\n")),
                         "No such app")

    def test_a_page_with_the_marker_is_left_alone(self):
        self.assertIsNone(engine._marker_missing(PROVIDER, measured("<h1>No such app</h1>")))

    def test_an_uncaptured_page_is_never_evidence(self):
        self.assertIsNone(engine._marker_missing(PROVIDER, measured(None)))
        self.assertIsNone(engine._marker_missing(PROVIDER, {"unregistered": []}))

    def test_a_provider_without_a_marker_is_unaffected(self):
        self.assertIsNone(engine._marker_missing({"id": "x", "match": {}}, measured("anything")))

    def test_the_markers_are_read_from_the_table_when_the_provider_dict_lacks_them(self):
        fpdb = {"entries": [{"id": "heroku", "match": {"body_all": ["No such app"]}}]}
        self.assertEqual(engine._marker_missing({"id": "heroku"}, measured("404 page not found"),
                                                fpdb), "No such app")

    def test_no_provider_means_no_opinion(self):
        self.assertIsNone(engine._marker_missing(None, measured("404 page not found")))


if __name__ == "__main__":
    unittest.main()
