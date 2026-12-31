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

import json
import os
import subprocess
import time

# Files this pipeline generates. Excluded from the input scan, because their modification time is a
# consequence of the build rather than an input to it - including them would make every build's
# stamp depend on the previous build, which is the same defect wearing a smaller number.
GENERATED = {"bench/metrics.json", "results/figures.json"}


def stamp(root: str, paths, allow_epoch: bool = True) -> dict:
    """The time a generated file should carry, and which rule produced it.

    Three rules, in order, and the answer always says which one it used. A bare timestamp does not
    tell a reader whether it is the capture time, the commit time, or an artefact of the checkout.

      1. SOURCE_DATE_EPOCH when it is set and a number - the convention reproducible-build tooling
         reads. A malformed value is printed and refused rather than silently ignored, because a
         build that looks pinned and is not is worse than one that says so.
      2. The commit time of the newest input, `git log -1 --format=%ct -- <path>`, maximum over the
         inputs. Stable in every clone of the same commit, still derived, and it is when the inputs
         actually came into being.
      3. The newest modification time among the inputs, only when there is no usable git history.

    Rule 3 is why this changed on 2026-12-31: a checkout with pinned mtimes (this sandbox sets them
    to 2022-01-01) made the files reproducible and wrong, publishing a 2022 stamp over December 2026
    data. Reproducible and false is worse than either alone.
    """
    inputs = [rel for rel in paths if rel not in GENERATED]
    newest_commit = 0
    for rel in inputs:
        result = subprocess.run(["git", "-C", root, "log", "-1", "--format=%ct", "--", rel],
                                capture_output=True, text=True)
        value = result.stdout.strip()
        if result.returncode == 0 and value.isdigit():
            newest_commit = max(newest_commit, int(value))

    epoch = os.environ.get("SOURCE_DATE_EPOCH", "").strip() if allow_epoch else ""
    if epoch:
        try:
            pinned = int(epoch)
        except ValueError:
            print("note: SOURCE_DATE_EPOCH=%r is not a number, so the stamp comes from the inputs"
                  % epoch)
            pinned = None
        if pinned is not None:
            # Honoured only when it is not older than the inputs themselves. This box sets
            # SOURCE_DATE_EPOCH to 2022-01-01, and honouring it blindly published a 2022 stamp over
            # December 2026 data: reproducible, and false. A pinned epoch that predates every input
            # is a property of the checkout, not a fact about the data, so it is reported and the
            # inputs decide.
            if newest_commit and pinned < newest_commit:
                # A pin earlier than the repository's own first commit is an environment leak, not a
                # build epoch: this sandbox exports SOURCE_DATE_EPOCH=1641013200, 2022-01-01, four
                # years before this repository existed, and honouring it baked a 2022 stamp into a
                # committed artefact. A deliberate epoch from a packager still wins; one that
                # predates the repository is nobody's intent, so it is named and refused.
                first = subprocess.run(["git", "-C", root, "log", "--reverse", "--format=%ct"],
                                       capture_output=True, text=True).stdout.split()
                first = first[0] if first else ""
                print("note: SOURCE_DATE_EPOCH=%s predates the newest input (%s)%s, so the stamp "
                      "comes from the input's commit time"
                      % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(pinned)),
                         time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(newest_commit)),
                         " and the repository's first commit (%s)"
                         % time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(first)))
                         if first.isdigit() else ""))
            else:
                return {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(pinned)),
                        "source": "SOURCE_DATE_EPOCH"}

    if newest_commit:
        return {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(newest_commit)),
                "source": "newest input's commit time"}

    newest_mtime = 0.0
    for rel in inputs:
        try:
            newest_mtime = max(newest_mtime, os.path.getmtime(os.path.join(root, rel)))
        except OSError:
            continue
    if newest_mtime:
        return {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(newest_mtime)),
                "source": "newest input's file time (no git history for the inputs)"}
    return {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "source": "the clock (no inputs could be read)"}


# Keys an input file may use to record when its numbers were captured. A measurement artefact's
# stamp is the measurement's own time, inherited from its input: a build variable dates a build, and
# it cannot know when a measurement was taken, so it must not overwrite this.
RECORDED_TIME_KEYS = ("ran_at", "captured_at", "measured_at", "generated_at", "measured_on")


def measurement_stamp(root: str, paths) -> dict:
    """The time a measurement artefact should carry: the measurement's own, from its input.

    Never SOURCE_DATE_EPOCH. That variable dates a build; a figures file dates a capture, and dating
    December 2026 figures as 2022 would be the fault this whole file exists to remove, wearing a
    reproducibility badge. Falls back to the newest input's commit time when no input records a time
    of its own, and says which rule it used either way.
    """
    newest = ("", "")
    for rel in paths:
        if rel in GENERATED:
            continue
        try:
            with open(os.path.join(root, rel), encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        stack = [doc]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                for key in RECORDED_TIME_KEYS:
                    value = node.get(key)
                    if isinstance(value, str) and len(value) >= 10 and value[:2] == "20":
                        if value > newest[0]:
                            newest = (value, "%s in %s" % (key, rel))
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
    if newest[0]:
        # The value is published as the record states it: a date stays a date, a timestamp gets the
        # Z it was recorded with. Appending a Z to "2026-12-27" would invent a time of day.
        raw = newest[0]
        if len(raw) == 10:
            stamp_value = raw
        elif raw.endswith("Z"):
            stamp_value = raw
        else:
            stamp_value = raw[:19] + "Z"
        return {"time": stamp_value, "source": "the measurement's own time (%s)" % newest[1]}
    derived = stamp(root, paths, allow_epoch=False)
    return {"time": derived["time"],
            "source": "no input records a measurement time, so " + derived["source"]}


def source_time(root: str, paths) -> str:
    """Just the timestamp, for callers that only need the value."""
    return stamp(root, paths)["time"]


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
