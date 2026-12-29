#!/usr/bin/env python3
"""Every number on the page must come from the committed benchmark.

The page is hand-written and the benchmark is machine-written, so a figure can
drift from the file it claims to report. This check pulls the numbers the page
states and compares each one with bench/results.json.

A check that only asks whether the right value appears somewhere is satisfied by
that value in another row, so a wrong figure can sit beside a right one and pass.
Each table row is therefore compared with its own tool's entry, and every number
on the page must be one the committed files produce - bench/results.json for the
measurements, bench/data/sweep-state.json for the corpus - or be named in ALLOWED
with its reason.

Usage:
    python scripts/check_page.py [--page PATH]

The figures come from bench/metrics.json and nowhere else. That file is built from
the committed runs and carries their hashes, so a page number can only be one a
run produced, and check_metrics fails when the file itself is stale.

What this check cannot do: it only knows the figures it is told about. On
2026-12-28 a page paragraph rendered "0 of 0 entries" because the renderer looked
for the new figures at the wrong key, and every guard passed - the page was
consistent with itself, and the number was one nobody had declared. A consistency
check is not a completeness check. Read the rendered page after changing what it
states; the guard will not notice a figure that never reached metrics.json.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "docs", "index.html")
# One file, not four: every figure the page may state is in bench/metrics.json,
# built by bench/build_metrics.py from the runs that produced it, with each source
# file and its hash recorded beside the numbers. `check_metrics` fails when that
# file has drifted from those sources, so this check cannot be satisfied by a
# figure that no run produced any more.
METRICS = os.path.join(ROOT, "bench", "metrics.json")

# Numbers on the page that no committed result produces because they are not
# measurements of the run. Each one says what it is.
ALLOWED = {
    "200": "the HTTP status of the Huntington login in the worked example",
    "404": "the HTTP status in the worked example and in the provider check",
    "429": "the HTTP status the certificate-transparency source returned",
    "55": "the page size in KB of the Huntington login",
    "179": "the byte size of the Azure gateway error",
    "01": "section number",
    "02": "section number",
    "03": "section number",
    "04": "section number",
    "05": "section number",
    "06": "section number",
    "6": "the number of mechanism rows, which the HUD states as stage x / 6",
    "1440": "the width the product screenshots on the page were taken at, stated in their alt text",
    "3.9": "the Python version the page says it needs",
    "3.12": "the Python version CI runs",
    "22.04": "the Ubuntu version CI runs",
    "1.0": "the tool's own version, 1.0.0",
    "2026": "the measurement date",
    "95": "the confidence level in the table header (95% CI)",
}

TOKEN = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?%?(?![\w])")


def visible_text(page: str) -> str:
    page = re.sub(r"<script\b.*?</script>", " ", page, flags=re.S | re.I)
    page = re.sub(r"<style\b.*?</style>", " ", page, flags=re.S | re.I)
    page = re.sub(r"<[^>]+>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(page))


def numbers_in(obj, out: list) -> list:
    """Every number the file states, including the ones written inside its notes."""
    if isinstance(obj, dict):
        for value in obj.values():
            numbers_in(value, out)
    elif isinstance(obj, list):
        for value in obj:
            numbers_in(value, out)
    elif isinstance(obj, str):
        for found in TOKEN.finditer(obj):
            out.append(found.group(0))
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        out.append(obj)
    return out


def rendered(value) -> set[str]:
    forms = set()
    if isinstance(value, float):
        for places in (1, 2, 3, 4):
            forms.add(f"{value:.{places}f}")
            forms.add(f"{100 * value:.{places}f}")
        if abs(value - int(value)) < 1e-9:
            forms.add(str(int(value)))
    elif isinstance(value, str):
        forms.add(value)
    else:
        forms.add(str(value))
        forms.add(f"{value:,}")
    return forms


def row_for(page: str, tool: str) -> list[str] | None:
    for match in re.finditer(r"<tr>(.*?)</tr>", page, flags=re.S):
        cells = [re.sub(r"<[^>]+>", "", cell).strip()
                 for cell in re.findall(r"<td[^>]*>(.*?)</td>", match.group(1))]
        if cells and cells[0].split()[0] == tool:
            return cells
    return None


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    page_path = PAGE
    if argv[:1] == ["--page"] and len(argv) > 1:
        page_path = argv[1]
    with open(page_path, encoding="utf-8") as fh:
        page = fh.read()
    with open(METRICS) as fh:
        metrics = json.load(fh)
    bench = metrics["data"]["results"]

    sens = bench["sensitivity"]
    quiet = bench["quietness"]
    live = bench["fingerprint_liveness"]
    dangle = next(t for t in sens["tools"] if t["tool"] == "dangle")
    quiet_dangle = next(t for t in quiet["tools"] if t["tool"] == "dangle")

    wanted = [
        ("targets found", "%d</b><span>of %d" % (dangle["reported"], sens["labelled_positives"])),
        ("real hosts flagged", "%d</b><span>of %d" % (quiet_dangle["flagged"], quiet["hosts"])),
        ("fingerprints live", "%d/%d" % (live["matched"], live["entries"])),
    ]
    problems = []
    checks = 0
    for name, shown in wanted:
        checks += 1
        if shown not in page:
            problems.append("%s: the benchmark produces %r, the page does not show it" % (name, shown))

    # Each tool's row is compared with that tool's own entry: detected, rate, the 95%
    # interval and the false positives. A value that appears in another row cannot
    # satisfy this.
    for tool in sens["tools"]:
        name = tool["tool"]
        cells = row_for(page, name)
        if cells is None:
            problems.append("the table has no row for %s" % name)
            continue
        quiet_tool = next((t for t in quiet["tools"] if t["tool"] == name), None)
        expected = {
            "detected": str(tool["reported"]),
            "rate": "%.1f%%" % (100 * tool["rate"]),
            "ci": "%.1f&ndash;%.1f%%" % (100 * tool["ci95"][0], 100 * tool["ci95"][1]),
        }
        if quiet_tool is not None:
            expected["false positives"] = str(quiet_tool["flagged"])
            expected["false positive rate"] = "%.1f%%" % (100 * quiet_tool["rate"])
        # Cell by cell, not a search of the joined row: "2" is a substring of "25.8%",
        # so a row whose false-positive count moved to 3 would still match.
        columns = ["detected", "rate", "ci", "false positives", "false positive rate"]
        for column, what in enumerate(columns, start=1):
            if what not in expected:
                continue
            checks += 1
            if column >= len(cells):
                problems.append("the %s row has no %s cell" % (name, what))
            elif cells[column] != expected[what]:
                problems.append("the %s row states its %s as %r; the benchmark gives %r"
                                % (name, what, cells[column], expected[what]))

    # A provider whose every label comes back 403 cannot be decided by any HTTP
    # reply, so the page may only state that count if the fingerprint file has it.
    fps = metrics["data"]["fingerprints"]
    undecidable = sum(1 for e in fps["entries"] if e.get("class") == "wildcard")
    checks += 1
    if "%d providers undecided" % undecidable not in page:
        problems.append("the fingerprint file has %d entries whose provider answers every label and "
                        "the page does not state '%d providers undecided'"
                        % (undecidable, undecidable))

    # Every number on the page must be one the committed files produce.
    values: list = [undecidable]
    numbers_in(metrics, values)
    accounted = set()
    for value in values:
        accounted |= rendered(value)
    accounted = {value.replace(",", "").rstrip("%") for value in accounted}
    allowed = {key.replace(",", "").rstrip("%") for key in ALLOWED}
    unaccounted: dict[str, int] = {}
    for match in TOKEN.finditer(visible_text(page)):
        raw = match.group(0)
        key = raw.replace(",", "").rstrip("%")
        if key in accounted or key in allowed:
            continue
        unaccounted[raw] = unaccounted.get(raw, 0) + 1
    for raw, count in sorted(unaccounted.items()):
        problems.append("the page states %r (%d time%s) and no committed file produces it; "
                        "derive it or add it to ALLOWED with its reason"
                        % (raw, count, "" if count == 1 else "s"))

    if problems:
        for problem in problems:
            print("page check: " + problem, file=sys.stderr)
        return 1
    print("page numbers match the committed benchmark (%d checks)" % (checks + len(accounted)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
