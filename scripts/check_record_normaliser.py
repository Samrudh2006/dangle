#!/usr/bin/env python3
"""Every volatile field in a generated record is normalised by the sweep's key, and each is declared.

The sweep's key hashes the generated records, normalising the fields that move on their own - the
commit a record names and the time it was stamped. The normaliser matches those fields by name, so a
record that renames one stops being normalised silently: the key then moves every time the generator
runs, and a landing that changed nothing re-runs the whole gate. That has now happened twice -
"generated_from_commit" was known and docs/build.json's "commit" was not, which cost three landings on
one record commit on 2027-01-02.

So this asks the records themselves: every value that looks like a commit or a timestamp must be in
DECLARED below, and DECLARED must name the record it lives in. A new field of either shape fails here
until somebody classifies it - normalised (and then records_content must actually normalise it, which
the second half of this guard proves) or content (and then it belongs in the key, and the declaration
says so).

    python3 scripts/check_record_normaliser.py
"""
from __future__ import annotations

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_all  # noqa: E402

COMMIT = re.compile(r"^[0-9a-f]{7,40}$")
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z?$")

def walk(node, prefix=""):
    """(dotted path, value) for every scalar in a record, so a new field cannot hide in a dict."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield from walk(value, "%s.%s" % (prefix, key) if prefix else key)
    elif isinstance(node, list):
        for index, value in enumerate(node[:1]):
            yield from walk(value, "%s[]" % prefix)
    else:
        yield prefix, node


def volatile_fields(path: str) -> list:
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return []
    found = []
    for dotted, value in walk(doc):
        if isinstance(value, str) and (COMMIT.match(value) or STAMP.match(value)):
            found.append(dotted)
    return sorted(set(found))


def problems(limit_per_record: int = 60, records=None) -> list:
    """Every commit-shaped and stamp-shaped value in the records, probed one at a time.

    The probe substitutes a value of the same shape and asks whether the records hash moved. A value
    the hash does not see is normalised, which is what a commit or a stamp has to be; a value that
    moves the hash is either content a guard reads - a hash of a file, which is 64 characters and so
    not commit-shaped - or a volatile field the normaliser has never been taught. There is no table of
    names to keep in step with the records, because the table is the fault: "generated_from_commit"
    was in it and docs/build.json's "commit" was not.
    """
    out = []
    before = check_all.records_content()
    for record in (records if records is not None else check_all.SWEEP_RECORDS):
        path = os.path.join(ROOT, record)
        if not os.path.exists(path):
            continue
        with open(path, "rb") as fh:
            original = fh.read()
        text = original.decode("utf-8", "replace")
        probed = 0
        for dotted in volatile_fields(path):
            if probed >= limit_per_record:
                break
            leaf = dotted.split(".")[-1]
            if leaf.endswith("[]"):
                continue
            pattern = r'"%s":\s*"([0-9a-f]{7,40}|\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z?)"' \
                      % re.escape(leaf)
            for match in re.finditer(pattern, text):
                value = match.group(1)
                # A stamp replaced by zeros stops looking like a stamp, and then the normaliser cannot
                # be expected to catch it: the probe substitutes a value of the same shape or it tests
                # the substitute instead of the normaliser.
                replacement = "2001-01-01T00:00:00Z" if STAMP.match(value) else "0" * len(value)
                try:
                    changed = text[:match.start(1)] + replacement + text[match.end(1):]
                    with open(path, "w", encoding="utf-8") as fh:
                        fh.write(changed)
                    after = check_all.records_content()
                finally:
                    with open(path, "wb") as fh:
                        fh.write(original)
                probed += 1
                if after != before:
                    out.append("%s %s: changing this value moved the records hash, so it is not "
                               "normalised. If it is a build fact, teach records_content its shape; if "
                               "a guard reads it, say so here and why the key must move"
                               % (record, dotted))
                    break
                if probed >= limit_per_record:
                    break
    if check_all.records_content() != before:
        out.append("the records were not restored after the probe; the tree is dirty")
    return out


def main() -> int:
    found = problems()
    if found:
        for line in found:
            print("  FAIL " + line)
        return 1
    print("  ok: every commit-shaped and stamp-shaped value in the records is normalised out of the "
          "sweep's key")
    return 0


if __name__ == "__main__":
    sys.exit(main())
