"""One rule for every record this repository rewrites: best evidence per key, never last write.

Five defects in one night, each fixed where it last bit, all the same defect: a record that
holds only the last run is wrong whenever a run is thinner than the one before. A refused
enumeration wrote zeros over a measured run; a scan with nothing to scan wrote over a
precision block; a re-run that found fewer names replaced a fuller block and moved a rate; a
two-candidate scan replaced an eighteen-candidate one. The sites differ, the rule does not.

So the rule lives here:

  merge_by_key(previous, fresh, key, better)  - keep one entry per key, and let `better`
                                                say which of two entries is the evidence

  is_count_only(block)                        - a block that carries counts but no rows is
                                                not mergeable evidence: it cannot be combined
                                                with anything, so a caller must keep the
                                                fuller one rather than let the thinner win

The caller states what "better" means for its own fields, because only the caller knows:
more hosts for an enumeration, a newer verdict for a host that was re-checked. What the
helper refuses to do is decide by arrival order.
"""
from __future__ import annotations


def merge_by_key(previous, fresh, key: str, better=None) -> list:
    """One entry per key from both runs; `better(new, old)` says whether new wins.

    With no `better`, the newer entry wins - which is right only when the newer entry is
    strictly more evidence, so callers with counts and rows should pass one.
    """
    out = {}
    for item in list(previous or []) + list(fresh or []):
        if not isinstance(item, dict):
            continue
        name = item.get(key)
        if not name:
            continue
        old = out.get(name)
        if old is None or better is None or better(item, old):
            out[name] = item
    return [out[name] for name in sorted(out)]


def is_count_only(block) -> bool:
    """True for a block that states numbers without the rows behind them.

    Such a block cannot be merged with a thinner one without inventing evidence, so the
    only honest handling is to keep whichever covered more - which the caller does, because
    only it knows which field carries the coverage.
    """
    if not isinstance(block, dict):
        return False
    return bool(block) and not block.get("rows") and any(
        isinstance(v, (int, float)) for v in block.values())


def fuller_first(previous, fresh, coverage: str = "hosts") -> dict:
    """The block that covered more, for evidence that cannot be merged row by row."""
    if is_count_only(previous) and not is_count_only(fresh):
        return previous if previous.get(coverage, 0) > fresh.get(coverage, 0) else fresh
    return fresh if fresh else previous
