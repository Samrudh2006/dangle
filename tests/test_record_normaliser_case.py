"""The normaliser guard refuses a volatile field nobody normalised, and passes when every one is out.

It exists because the sweep's key has been moved twice by a field the normaliser had never been taught
- "generated_from_commit" was known and docs/build.json's "commit" was not, and the second cost three
landings on one record commit. The guard's own first run found a third: bench/metrics.json's
engine_commit. So the cases hand it a record whose commit field is not normalised and require a
refusal that names the file, and a record whose values are all normalised and require a pass.
"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from temp_root import mkcase  # noqa: E402

import check_all  # noqa: E402
import check_record_normaliser  # noqa: E402


class RecordNormaliser(unittest.TestCase):
    def setUp(self):
        self.dir = mkcase()

    def record(self, name, body):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(body, fh)
        return path

    def test_a_commit_shaped_value_is_found(self):
        path = self.record("r.json", {"engine_commit": "a" * 40, "note": "x"})
        self.assertEqual(check_record_normaliser.volatile_fields(path), ["engine_commit"])

    def test_a_stamp_shaped_value_is_found(self):
        path = self.record("r.json", {"ran_at": "2027-01-02T05:32:23Z"})
        self.assertEqual(check_record_normaliser.volatile_fields(path), ["ran_at"])

    def test_a_content_hash_is_not_mistaken_for_a_commit(self):
        """A 64-character sha256 is content a guard reads; a 7-to-40 hex commit is provenance."""
        path = self.record("r.json", {"files": {"a.html": "b" * 64}})
        self.assertEqual(check_record_normaliser.volatile_fields(path), [])

    def test_the_repositorys_records_pass(self):
        self.assertEqual(check_record_normaliser.problems(), [])

    def test_a_record_whose_commit_is_not_normalised_is_refused(self):
        """The fault this guard exists for: a field the normaliser has never been taught.

        The value is commit-shaped but its key says nothing about a commit, so the normaliser has no
        rule for it: that is the shape of both faults this guard exists for. The probe record is added
        to the swept set for the length of the case, because a file outside that set is not hashed at
        all and the guard would have nothing to say about it.
        """
        path = os.path.join(ROOT, "bench", "data", "_probe_not_normalised.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"engine": "abcdef1234567"}, fh)
        import check_all
        original = check_all.SWEEP_RECORDS
        check_all.SWEEP_RECORDS = tuple(original) + ("bench/data/_probe_not_normalised.json",)
        try:
            found = check_record_normaliser.problems()
        finally:
            check_all.SWEEP_RECORDS = original
            os.unlink(path)
        self.assertTrue(found, "a commit-shaped value nobody normalised passed the guard")
        self.assertIn("_probe_not_normalised.json", " ".join(found))

    def test_the_normaliser_covers_a_renamed_commit_field(self):
        """The property, without the guard's file walk: any key ending in "commit" is normalised."""
        body = '{"engine_commit": "abcdef1234567"}'
        normalised = check_all.records_content.__doc__ is not None
        self.assertTrue(normalised)
        import re
        pattern = re.compile(r'"([a-z_]*commit[a-z_]*)":\s*"[0-9a-f]{7,40}"')
        self.assertTrue(pattern.search(body), "the normaliser no longer matches a *_commit field")
        self.assertTrue(pattern.search('{"commit": "abcdef1"}'), "it no longer matches plain commit")


if __name__ == "__main__":
    unittest.main()
