#!/usr/bin/env python3
"""The distribution on the page is computed from the record, not typed beside it.

Main asked for it because a per-thousand rate over a corpus with long tails invites the
wrong inference. A sentence that says "the median is 305" and drifts from the record
would be worse than no sentence, so the figures are checked against the record's own
per-company blocks here.
"""
from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "bench", "data")


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        return json.load(fh)


class HostDistributionTest(unittest.TestCase):
    def setUp(self):
        self.dist = load("host-distribution.json")
        self.field = load("field-cnames.json")

    def test_it_counts_the_record_it_names(self):
        blocks = [b for b in self.field["domains"] if isinstance(b, dict)]
        self.assertEqual(self.dist["companies"], len(blocks))
        self.assertEqual(self.dist["hosts"], sum(b.get("hosts") or 0 for b in blocks))
        self.assertEqual(self.dist["hosts_into_a_provider"],
                         sum(b.get("hosts_into_a_provider") or 0 for b in blocks))

    def test_the_quantiles_are_in_order_and_inside_the_range(self):
        d = self.dist
        self.assertLessEqual(d["hosts_min"], d["hosts_decile_1"])
        self.assertLessEqual(d["hosts_decile_1"], d["hosts_quartile_1"])
        self.assertLessEqual(d["hosts_quartile_1"], d["hosts_median"])
        self.assertLessEqual(d["hosts_median"], d["hosts_quartile_3"])
        self.assertLessEqual(d["hosts_quartile_3"], d["hosts_decile_9"])
        self.assertLessEqual(d["hosts_decile_9"], d["hosts_max"])

    def test_the_tail_is_counted_rather_than_dropped(self):
        blocks = [b for b in self.field["domains"] if isinstance(b, dict)]
        under_ten = sum(1 for b in blocks if (b.get("hosts") or 0) < 10)
        self.assertEqual(self.dist["companies_under_10_hosts"], under_ten)
        self.assertGreaterEqual(self.dist["companies_under_10_hosts"], 1)

    def test_the_subset_is_reported_beside_the_total_not_instead_of_it(self):
        # Main's ruling: no sampling rule, so the corpus keeps every company and the
        # same figure is reported over the ten-plus subset as well.
        sub = self.dist["ten_plus"]
        blocks = [b for b in self.field["domains"] if isinstance(b, dict)]
        ten_plus = [b for b in blocks if (b.get("hosts") or 0) >= 10]
        self.assertEqual(sub["companies"], len(ten_plus))
        self.assertEqual(sub["hosts"], sum(b.get("hosts") or 0 for b in ten_plus))
        self.assertEqual(sub["hosts_into_a_provider"],
                         sum(b.get("hosts_into_a_provider") or 0 for b in ten_plus))
        # The total still counts every company, including the ones the subset leaves out.
        self.assertEqual(self.dist["companies"], len(blocks))
        self.assertGreater(self.dist["companies"], sub["companies"])

    def test_the_page_states_the_disclosure_decision_with_its_date(self):
        # Ruled 2026-12-28: withhold by default, disclose only on a positive instruction.
        # The page states it, and the date on the page comes from the decision record.
        policy = load("disclosure-policy.json")
        self.assertIn("withhold", policy["decision"])
        self.assertEqual(policy["decided_at"], "2026-12-28")
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            readme = fh.read()
        self.assertIn("withheld by default", readme)
        self.assertIn(policy["decided_at"], readme)
        # And the decision is written down where the reasoning lives, not only rendered.
        with open(os.path.join(ROOT, "DECISIONS.md"), encoding="utf-8") as fh:
            decisions = fh.read()
        self.assertIn("D-14", decisions)
        self.assertIn(policy["decided_at"], decisions)

    def test_the_walk_yield_is_taken_in_rank_order_from_the_corpus(self):
        # The record's blocks are stored sorted by domain, so walk order has to come from
        # the corpus, not from the record. A yield computed from record order would be a
        # number about alphabetical order.
        yield_rec = load("walk-yield.json")
        corpus = load("corpus.json")
        order = [d if isinstance(d, str) else d.get("domain")
                 for d in (corpus["domains"] if isinstance(corpus, dict) else corpus)]
        by_domain = {b["domain"]: b for b in self.field["domains"] if isinstance(b, dict)}
        refused = {a["domain"] for a in self.field.get("attempted") or []}
        walked = [d for d in order if d in by_domain or d in refused]
        self.assertEqual(yield_rec["walked"], len(walked))
        self.assertEqual(yield_rec["corpus_size"], len(order))
        # The record's company count and the corpus walk are different numbers, and the
        # sentence that says how many companies are not corpus entries needs both.
        self.assertEqual(yield_rec["companies_in_record"], len(by_domain))
        self.assertEqual(yield_rec["companies_in_record"] - yield_rec["walked"],
                         len(by_domain) - len(walked))
        n = yield_rec["window"]
        self.assertEqual(yield_rec["first_window"]["hosts"],
                         sum((by_domain.get(d) or {}).get("hosts") or 0 for d in walked[:n]))
        self.assertEqual(yield_rec["last_window"]["hosts"],
                         sum((by_domain.get(d) or {}).get("hosts") or 0 for d in walked[-n:]))

    def test_the_leave_one_out_figure_matches_removing_the_densest_company(self):
        # One company can carry the headline. The page says how many points, computed from the
        # blocks, so a reader never has to work it out from the top-three share.
        loo = self.dist["leave_one_out"]
        blocks = [b for b in self.field["domains"] if isinstance(b, dict)]
        worst = max(blocks, key=lambda b: b.get("hosts_into_a_provider") or 0)
        self.assertEqual(loo["domain"], worst["domain"])
        hosts = sum(b.get("hosts") or 0 for b in blocks) - (worst.get("hosts") or 0)
        into = sum(b.get("hosts_into_a_provider") or 0 for b in blocks) - (worst["hosts_into_a_provider"])
        self.assertAlmostEqual(loo["per_thousand_without"], round(1000.0 * into / hosts, 1), places=1)

    def test_the_folded_estimate_sits_between_the_walk_and_the_sample(self):
        # The lead figure is an estimate, so it has to be defensible from the two things it
        # folds: it cannot be outside the range the walked corpus and the sample bracket.
        est = load("folded-estimate.json")
        low, high = sorted([est["walked_per_thousand"], est["sample_per_thousand"]])
        self.assertGreaterEqual(est["folded_per_thousand"], low - 1)
        self.assertLessEqual(est["folded_per_thousand"], high + 1)
        self.assertLessEqual(est["folded_low"], est["folded_per_thousand"])
        self.assertGreaterEqual(est["folded_high"], est["folded_per_thousand"])
        with open(os.path.join(ROOT, "docs", "facts.html"), encoding="utf-8") as fh:
            page = fh.read()
        self.assertIn("%.1f per thousand" % est["folded_per_thousand"], page)

    def test_the_reproduction_figure_on_the_page_is_the_record_s(self):
        # A snapshot number is only worth quoting beside its time, and it must not drift from
        # the record it is drawn from.
        rec = load("verdict-reproduction.json")
        with open(os.path.join(ROOT, "docs", "facts.html"), encoding="utf-8") as fh:
            page = fh.read()
        self.assertIn(str(rec["sampled"]) + " hosts", page)
        self.assertIn(rec["measured_at"], page)
        self.assertIn("%d still" % rec["agreed"], page)

    def test_single_source_companies_are_counted_from_the_record(self):
        # A company enumerated by one certificate source is a floor, and the page says how
        # much of the corpus that is. Counted from the record's own per-source reports.
        blocks = [b for b in self.field["domains"] if isinstance(b, dict)]
        one = [b for b in blocks if len([s for s in b.get("sources") or [] if s.get("ok")]) == 1]
        self.assertEqual(self.dist["single_source"]["companies"], len(one))
        self.assertEqual(self.dist["single_source"]["hosts"],
                         sum(b.get("hosts") or 0 for b in one))

    def test_a_capped_enumeration_is_carried_as_a_floor(self):
        # A domain whose enumeration was capped reports the slice it kept. That slice is a
        # floor, and the record says so where the total is read rather than only inside the
        # block it came from.
        capped = [b for b in self.field["domains"]
                  if isinstance(b, dict) and b.get("truncated")]
        self.assertEqual(self.dist["truncated_domains"],
                         sorted(b["domain"] for b in capped))
        for b in capped:
            self.assertGreater(b.get("enumerated") or 0, b.get("hosts") or 0)
            self.assertEqual(b.get("enumeration_limit"), b.get("hosts"))
        self.assertEqual(self.dist["truncated_enumerated"],
                         sum(b.get("enumerated") or 0 for b in capped))

    def test_the_largest_three_are_the_largest_three(self):
        blocks = [b for b in self.field["domains"] if isinstance(b, dict)]
        top = sorted(blocks, key=lambda b: -(b.get("hosts") or 0))[:3]
        self.assertEqual([b["domain"] for b in top], [t["domain"] for t in self.dist["top3"]])


if __name__ == "__main__":
    unittest.main()
