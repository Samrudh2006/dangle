"""One time for a generated file, derived from what it was generated from.

A build stamp that moves on every run makes the file it sits in different every run, and a file
that is different every run cannot be compared, resumed against, or proved to be the file a gate
measured. Measured 2026-12-31: bench/metrics.json carried built_at and results/figures.json carried
measurement_generated, both set to now(), so every regeneration produced a different tree, and a
sweep record could never name the tree it would be committed with. The landing gate refused four
landings in a row over it, each naming two different tree keys.

So the stamp is a fact about the inputs, not about the clock: SOURCE_DATE_EPOCH when it is set (the
convention reproducible-build tooling reads), otherwise the newest modification time among the
inputs the file was built from, excluding the generated files themselves - their mtimes move
precisely because they are regenerated.

What this does not do: make a build reproducible when its inputs are not. Two runs over the same
inputs produce the same stamp, and the same bytes if nothing else in the tool reads the clock.
tests/test_generated_is_reproducible.py asserts exactly that, by hashing two builds.
"""
from __future__ import annotations

import os
import time

# Files this pipeline generates. Excluded from the input scan, because their modification time is a
# consequence of the build rather than an input to it - including them would make every build's
# stamp depend on the previous build, which is the same defect wearing a smaller number.
GENERATED = {"bench/metrics.json", "results/figures.json"}


def source_time(root: str, paths) -> str:
    """The UTC timestamp a generated file should carry, as YYYY-MM-DDTHH:MM:SSZ."""
    epoch = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    if epoch:
        try:
            return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(epoch)))
        except ValueError:
            # Said out loud: a malformed SOURCE_DATE_EPOCH that was silently ignored would leave a
            # build that looks pinned and is not.
            print("note: SOURCE_DATE_EPOCH=%r is not a number, so the stamp comes from the inputs"
                  % epoch)
    newest = 0.0
    for rel in paths:
        if rel in GENERATED:
            continue
        try:
            newest = max(newest, os.path.getmtime(os.path.join(root, rel)))
        except OSError:
            continue
    if newest == 0.0:
        # No inputs to point at. Zero is not a plausible time to publish, so say so rather than
        # write 1970 into a page and let a reader think it means something.
        newest = time.time()
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(newest))


def stable_floats(node, places: int = 6):
    """Every float in this structure, rounded to a fixed number of places.

    `repr` of a float is stable within an interpreter version and not guaranteed across them, and a
    metric that reads 0.9521000000000001 in one build and 0.9521 in another is the same defect as a
    moving timestamp wearing a different coat: the file cannot be compared between runs, so nobody
    can prove the page and the record agree. Rounding at the boundary means the writer decides the
    precision, once, rather than each float's binary expansion deciding it.
    """
    if isinstance(node, float):
        return round(node, places)
    if isinstance(node, dict):
        return {key: stable_floats(value, places) for key, value in node.items()}
    if isinstance(node, list):
        return [stable_floats(value, places) for value in node]
    return node
