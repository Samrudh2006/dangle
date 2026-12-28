"""The measured channel: what it decides, and what it refuses to decide.

Every test here is offline. The provider is a fake that answers from a table, so
a decision is pinned to the shape of the answer rather than to the internet.
"""
import unittest
from unittest import mock

from dangle import discover, engine

ZONE = "provider.example"
TARGET = "app-1.ingress." + ZONE
HOST = "blog.acme.test"
UNOWNED = "404 Not Found. This site does not exist. Request id: {id}"
CONTROL = "Welcome to a real customer site. All systems normal."


def answer(addresses=("203.0.113.7",)):
    return {"answered": True, "status": "NOERROR",
            "records": [{"data": a} for a in addresses]}


class Provider:
    """A fake provider: unregistered names get one page, allocated names another."""

    def __init__(self, unowned_status=404, unowned=UNOWNED, control=CONTROL,
                 host=None, host_status=404, noise="r1"):
        self.unowned_status = unowned_status
        self.unowned = unowned
        self.control = control
        self.host = host
        self.host_status = host_status
        self.noise = noise
        self.seen = []
        self.calls = 0

    def resolve(self, name, timeout):
        # A provider whose hostnames are two levels deep: a random name in the
        # ingress level does not resolve, which is the case the walk exists for.
        if name.endswith(".ingress." + ZONE):
            return {"answered": True, "status": "NXDOMAIN", "records": []}
        return answer()

    def fetch(self, name, timeout):
        self.seen.append(name)
        self.calls += 1
        if name == HOST:
            body = self.host if self.host is not None else self.unowned.replace("{id}", "id-%d" % self.calls)
            status = self.host_status
        elif name.split(".")[0].startswith(discover.LABEL_PREFIX):
            body = self.unowned.replace("{id}", "id-%d" % self.calls)
            status = self.unowned_status
        elif self.control is None:
            body = self.unowned.replace("{id}", "id-%d" % self.calls)
            status = self.unowned_status
        else:
            body, status = self.control, 200
        return {"status": status, "body": body, "body_bytes": len(body),
                "body_sha256": "0" * 64, "error": None}


def measure(provider, controls=("real." + ZONE,)):
    return discover.measure(HOST, TARGET, fetch=provider.fetch, resolve=provider.resolve,
                            controls=controls)


class Clean(unittest.TestCase):
    """The zone profile is cached per process, which is what makes a scan cheap.

    Each test therefore starts from an empty cache: a cached profile would carry
    one test's provider into the next one and the decision would look right for
    the wrong reason.
    """

    def setUp(self):
        discover._CACHE.clear()
        discover._CT_REFUSED.update({"certspotter": None, "crt.sh": None})


class NoiseTests(Clean):
    def test_two_unregistered_pages_differing_by_one_token_are_the_same_page(self):
        first = "Not Found Request id: aaa".split(" ")
        second = "Not Found Request id: bbb".split(" ")
        result = discover.learn_noise(first, second)
        self.assertTrue(result["stable"])
        self.assertEqual(result["noise"], [4])

    def test_a_different_token_count_is_not_the_same_page(self):
        result = discover.learn_noise("one two".split(" "), "one two three".split(" "))
        self.assertFalse(result["stable"])
        self.assertEqual(result["reason"], "token_count_differs")

    def test_a_host_matching_only_where_the_provider_varies_is_a_match(self):
        first = "Not Found Request id: aaa".split(" ")
        noise = discover.learn_noise(first, "Not Found Request id: bbb".split(" "))["noise"]
        self.assertTrue(discover.compare_to_template("Not Found Request id: ccc".split(" "), first, noise)["match"])
        self.assertFalse(discover.compare_to_template("Not Found Other page id: ccc".split(" "), first, noise)["match"])

    def test_the_host_name_inside_the_page_does_not_make_it_a_different_page(self):
        first = discover._words("No site at app-1.ingress.provider.example", [TARGET])
        second = discover._words("No site at blog.acme.test", [HOST])
        self.assertEqual(first, second)


class DecisionTests(Clean):
    def test_the_unregistered_page_being_the_hosts_page_is_a_finding(self):
        result = measure(Provider())
        self.assertEqual(result["decision"], discover.MATCH)
        self.assertEqual(result["zone"], ZONE)

    def test_a_host_serving_something_else_is_not_a_finding(self):
        result = measure(Provider(host="<html>a real customer application</html>"))
        self.assertEqual(result["decision"], discover.DIFFERENT)

    def test_a_provider_that_answers_200_for_a_name_nobody_registered_is_refused(self):
        result = measure(Provider(unowned_status=200))
        self.assertEqual(result["decision"], discover.NOT_AN_ERROR_PAGE)

    def test_a_provider_failing_with_500_is_not_a_missing_resource(self):
        # Measured 2026-12-28: a Fastly-fronted host read dangling on one run and claimed on
        # the next because the zone answered 500 for every name in between.
        result = measure(Provider(unowned_status=500))
        self.assertEqual(result["decision"], discover.SERVER_ERROR)
        self.assertIn("failing", result["reason"])

    def test_an_unstable_unregistered_page_is_refused(self):
        provider = Provider()
        original = provider.fetch

        def fetch(name, timeout):
            page = original(name, timeout)
            if name.split(".")[0].startswith(discover.LABEL_PREFIX):
                page["body"] = page["body"] + (" extra" * len(provider.seen))
            return page

        result = discover.measure(HOST, TARGET, fetch=fetch, resolve=provider.resolve,
                                  controls=("real." + ZONE,))
        self.assertEqual(result["decision"], discover.UNSTABLE)

    def test_allocated_names_that_are_themselves_abandoned_do_not_refuse_a_finding(self):
        # Measured, not assumed: on real providers the names passive DNS lists in
        # a zone are mostly abandoned, so an allocated name matching the
        # unregistered page says that name is dead, not that the provider answers
        # every name alike. bench/data/control-experiment.json is the run that
        # withdrew the veto after it refused github.io, vercel.app and web.app.
        provider = Provider(control=None)
        result = measure(provider, controls=("real." + ZONE, "other." + ZONE))
        self.assertEqual(result["decision"], discover.MATCH)
        self.assertEqual(result["control"]["ct_matched"], 2)
        self.assertFalse(result["control"]["refused"])

    def test_one_abandoned_allocated_name_does_not_stop_the_measurement(self):
        provider = Provider(control=None)
        result = measure(provider, controls=("real." + ZONE,))
        self.assertEqual(result["decision"], discover.MATCH)

    def test_the_zone_is_found_by_walking_up_a_two_level_provider_hostname(self):
        resolve = mock.Mock(side_effect=[{"answered": True, "status": "NOERROR", "records": []},
                                         answer()])
        found = discover.find_zone(TARGET, resolve=resolve, timeout=1)
        self.assertEqual(found["zone"], ZONE)
        self.assertEqual(len(found["attempts"]), 2)

    def test_a_target_that_is_itself_the_providers_zone_is_asked(self):
        # simplebooklet.com, bitbucket.io: two labels, so the walk had nothing to drop
        # and asked nothing, and the host was called undecidable without a question.
        found = discover.find_zone("provider.example", resolve=lambda n, t: answer(), timeout=1)
        self.assertEqual(found["zone"], "provider.example")
        self.assertEqual(found["attempts"][0]["chosen_by"], "the_target_is_the_zone")

    def test_a_target_with_nothing_to_drop_that_does_not_answer_stays_undecidable(self):
        found = discover.find_zone("provider.example",
                                   resolve=lambda n, t: {"answered": True, "status": "NXDOMAIN", "records": []},
                                   timeout=1)
        self.assertIsNone(found["zone"])

    def test_a_zone_that_answers_with_no_address_says_the_name_is_absent(self):
        result = discover.measure(HOST, TARGET, fetch=Provider().fetch,
                                  resolve=lambda n, t: {"answered": True, "status": "NOERROR", "records": []})
        self.assertEqual(result["decision"], discover.NO_PAGE)
        self.assertIn("no address", result["zone_answer"])

    def test_a_zone_that_answers_nxdomain_is_refusing(self):
        result = discover.measure(HOST, TARGET, fetch=Provider().fetch,
                                  resolve=lambda n, t: {"answered": True, "status": "NXDOMAIN", "records": []})
        self.assertIn("NXDOMAIN", result["zone_answer"])

    def test_no_answering_zone_means_nothing_is_measured(self):
        result = discover.measure(HOST, TARGET, fetch=Provider().fetch,
                                  resolve=lambda n, t: {"answered": True, "status": "NXDOMAIN", "records": []})
        self.assertEqual(result["decision"], discover.NO_PAGE)


def chain():
    return {"name": HOST, "target": TARGET, "target_status": "NOERROR", "addresses": ["203.0.113.7"],
            "answered": True,
            "hops": [{"name": HOST, "status": "CNAME", "target": TARGET, "resolver": "test"},
                     {"name": TARGET, "status": "NOERROR", "addresses": ["203.0.113.7"], "resolver": "test"}]}


class ReportTests(Clean):
    def test_a_measured_finding_shows_its_working_in_the_text_report(self):
        from dangle import report
        provider = Provider()
        with mock.patch.object(engine.dns, "cname_chain", return_value=chain()), \
                mock.patch.object(discover, "measure", return_value=measure(provider)):
            record = engine.check_host(HOST, {"schema": 1, "entries": []}, discover=True)
        text = report.render_text(report.to_document([record], {}))
        self.assertIn("measured   zone " + ZONE, text)
        self.assertIn("unregistered", text)
        self.assertIn("template     stable", text)
        self.assertIn("because", text)


class EngineChannelTests(Clean):
    def setUp(self):
        super().setUp()
        self.empty = {"schema": 1, "entries": []}
        self.chain_patch = mock.patch.object(engine.dns, "cname_chain", return_value=chain())
        self.chain_patch.start()
        self.addCleanup(self.chain_patch.stop)

    def test_the_measured_channel_confirms_what_the_table_cannot(self):
        provider = Provider()
        with mock.patch.object(discover, "measure", return_value={
                "decision": discover.MATCH, "zone": ZONE, "target": TARGET,
                "reason": "the host gets the unregistered-name page"}):
            record = engine.check_host(HOST, self.empty, discover=True)
        self.assertEqual(record["verdict"], engine.FINDING)
        self.assertEqual(record["decided_by"], "differential")
        self.assertEqual(record["evidence"]["table_answer"]["verdict"], engine.NOT_A_CANDIDATE)

    def test_the_measured_channel_cannot_overrule_a_confirmed_finding(self):
        provider = Provider()
        fpdb = {"schema": 1, "entries": [{
            "id": "fake", "service": "Fake", "suffixes": ["provider.example"], "suffix_contains": [],
            "class": "confirming", "claimable": True, "claim_note": "", "reference": "",
            "match": {"status": [404], "body_all": ["This site does not exist"]}}]}
        with mock.patch.object(discover, "measure") as called, \
                mock.patch.object(engine.http, "fetch_site", return_value={
                    "chosen": {"status": 404, "body": "This site does not exist", "body_sha256": "0" * 64,
                               "body_bytes": 25, "final_url": "https://" + HOST + "/", "error": None,
                               "error_class": None}, "attempts": [], "tls_error": None}):
            record = engine.check_host(HOST, fpdb, discover=True)
        self.assertEqual(record["verdict"], engine.FINDING)
        self.assertEqual(record["decided_by"], "fingerprint")
        self.assertFalse(called.called)

    def test_a_refusal_leaves_the_table_answer_in_place(self):
        with mock.patch.object(discover, "measure", return_value={
                "decision": discover.WILDCARD, "zone": ZONE, "target": TARGET, "reason": "x"}):
            record = engine.check_host(HOST, self.empty, discover=True)
        self.assertEqual(record["verdict"], engine.NOT_A_CANDIDATE)
        self.assertEqual(record["decided_by"], "fingerprint")
        self.assertIn("discovery", record["evidence"])


if __name__ == "__main__":
    unittest.main()
