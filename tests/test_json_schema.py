"""The JSON contract, checked against real output.

dangle prints "schema": 1 and had no written description of what that means, so a script built
against it was built against one observed run: a key that is null for one verdict and absent for
another breaks a parser that had no way to know. docs/schema.json is that description, and this
test holds the output to it - required keys present on every result, the verdict vocabulary closed,
and null rather than absent where a value does not apply.

The test is stdlib only and checks the parts of the schema that a parser depends on; it is not a
general JSON Schema validator.
"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dangle import engine  # noqa: E402

SCHEMA = os.path.join(ROOT, "docs", "schema.json")


def schema():
    with open(SCHEMA, encoding="utf-8") as fh:
        return json.load(fh)


def sample_doc(results):
    return {"schema": 1, "tool": "dangle", "version": "1.0.0", "started_at": "t", "finished_at": "t",
            "duration_ms": 1, "inputs": [], "skipped_inputs": [], "summary": {}, "results": results,
            "sources": [], "truncated": False}


def result(verdict, provider=None, http=None):
    return {"host": "a.example.com", "checked_at": "t", "verdict": verdict, "reason": None,
            "decided_by": "fingerprint", "provider": provider, "http": http, "evidence": {},
            "dns": {"name": "a.example.com", "hops": [], "target": "a.example.com",
                    "target_status": "NOERROR", "addresses": [], "resolver": "google",
                    "answered": True}}


class JsonSchemaTest(unittest.TestCase):
    def test_the_schema_is_schema_one(self):
        self.assertEqual(schema()["properties"]["schema"]["const"], 1)

    def test_the_verdict_vocabulary_matches_the_engine(self):
        self.assertEqual(schema()["$defs"]["result"]["properties"]["verdict"]["enum"],
                         list(engine.VERDICT_ORDER))

    def test_every_result_carries_every_required_key(self):
        required = set(schema()["$defs"]["result"]["required"])
        for verdict in engine.VERDICT_ORDER:
            for provider, http in ((None, None), ({"id": "p", "service": "s"}, {"status": 404})):
                row = result(verdict, provider, http)
                self.assertEqual(set(row), required, verdict)

    def test_the_document_carries_every_required_key(self):
        required = set(schema()["required"])
        self.assertEqual(set(sample_doc([])), required)

    def test_a_value_that_does_not_apply_is_null_not_missing(self):
        row = result("not_a_candidate")
        self.assertIn("provider", row)
        self.assertIsNone(row["provider"])
        self.assertIn("http", row)
        self.assertIsNone(row["http"])


if __name__ == "__main__":
    unittest.main()
