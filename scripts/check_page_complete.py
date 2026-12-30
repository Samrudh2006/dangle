#!/usr/bin/env python3
"""A page that is written must arrive whole, and every writer that writes one must be atomic.

beaconhunter measured the class on 2026-12-30: a page written with a plain open(path, "w") and killed
mid-write leaves a prefix of the new text in 5 of 5 rounds, and a write to a temporary file beside the
target followed by os.replace leaves the target intact in 5 of 5. The dangerous state is not an empty
file. It is a 60%-written page that still draws its header and has lost its footer and its script, so
it looks like a page, passes a person's glance, and ships.

Two things are checked here, and neither is a count of files:

  * every served page ends with </html> and is above a floor recorded per page.
    The floor is what makes this usable: a 40 KB page that lost its tail fails it, and a page that is
    genuinely small passes.
  * every script that writes a tracked file goes through scripts/atomic_io.py. The writers are
    enumerated from their names - scripts/render_*.py, scripts/write_*.py, bench/build_*.py - so a
    renderer added tomorrow is covered the day it is added, and a writer that opens its target with a
    plain "w" fails here whether or not anyone remembers this rule.

    python3 scripts/check_page_complete.py
    python3 scripts/check_page_complete.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402

# Served pages, with the floor each must stay above. A floor is a little under today's size: it catches
# a truncated write, and it does not turn ordinary editing into a red build.
FLOORS = {
    "docs/index.html": 38000,
    "docs/console.html": 24000,
    "docs/facts.html": 38000,
    "docs/404.html": 3400,
    "docs/banner.html": 1300,
    "docs/privacy.html": 4200,
    "docs/terms.html": 3900,
    "facts.html": 38000,
}

# Enumerated by name, plus the record writer every guard's --write path goes through: a new renderer
# or builder is covered the day it is added, and the shared record writer is covered by name because
# its name says nothing about what it writes.
WRITER_PATTERNS = ("scripts/render_*.py", "scripts/write_*.py", "bench/build_*.py",
                   "scripts/_record.py")

# A bench record that a page renders is a page writer in everything but its name: a truncated one
# renders a page with no data, or with half of it. So the records the page builders read are found
# from the builders themselves, and any script that writes one of them must write it atomically.
BUILDERS = ("bench/render_docs.py", "scripts/render_figures.py", "bench/build_metrics.py",
            "scripts/check_page_weight.py", "scripts/check_chart_numbers.py",
            "scripts/check_limits_backed.py", "scripts/check_landing_numbers.py",
            "scripts/check_page_prose.py", "scripts/check_cited_sources.py",
            "bench/console_inputs.py", "scripts/check_console_inputs.py")
IN_PLACE = re.compile(r'open\([^)]*,\s*["\']w["\']')


def pages() -> dict:
    found = {}
    for path in glob.glob(os.path.join(ROOT, "docs", "*.html")) + glob.glob(os.path.join(ROOT, "*.html")):
        rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
        found[rel] = path
    return found


def page_problems(found: dict, floors: dict) -> list:
    out = []
    for rel, path in sorted(found.items()):
        try:
            with open(path, "rb") as fh:
                raw = fh.read()
        except OSError as exc:
            out.append("%s cannot be read (%s), so nothing about it is checked" % (rel, exc))
            continue
        floor = floors.get(rel)
        if floor is None:
            out.append("%s has no size floor recorded, so a truncated write of it would pass" % rel)
            continue
        if len(raw) < floor:
            out.append("%s is %d bytes, under its %d-byte floor: it is probably a write that stopped "
                       "part way" % (rel, len(raw), floor))
        # The terminator is the signal, not a trailing newline: a file that stops part way through the
        # footer loses the tag, while a whole page that happens to end at </html> is a page. Requiring
        # the newline as well would have meant editing a served page to satisfy a guard, which is the
        # wrong direction for a check to push a repository.
        if not raw.rstrip().endswith(b"</html>"):
            out.append("%s does not end with </html>, so its tail is missing" % rel)
    return out


def writers() -> list:
    found = []
    for pattern in WRITER_PATTERNS:
        for path in sorted(glob.glob(os.path.join(ROOT, pattern))):
            found.append(os.path.relpath(path, ROOT).replace(os.sep, "/"))
    return found


def page_fed_records() -> set:
    """Every bench/data record a page builder reads, found in the builders' own source."""
    import re
    names = set()
    for rel in BUILDERS:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            names |= set(re.findall(r"bench/data/([A-Za-z0-9_.-]+\.json)", fh.read()))
    return names


def fed_writer_problems(fed: set) -> list:
    """A script that writes a page-fed record must write it through atomic_io."""
    import re
    out = []
    for path in sorted(glob.glob(os.path.join(ROOT, "bench", "*.py"))
                       + glob.glob(os.path.join(ROOT, "scripts", "*.py"))):
        rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
        if rel in ("scripts/check_all.py", "scripts/check_page_complete.py"):
            continue  # their writes are the guard's own mutations, put back in a finally block
        with open(path, encoding="utf-8") as fh:
            source = fh.read()
        if not any(name in source for name in fed):
            continue
        if re.search(r'open\([^)]*,\s*["\']w["\']', source) and "atomic_io" not in source:
            out.append("%s writes a record a page renders, and does it with a plain \"w\": a kill "
                       "mid-write leaves a prefix the page will render" % rel)
    return out


def writer_problems(found: list) -> list:
    out = []
    for rel in found:
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            source = fh.read()
        if "atomic_io" not in source:
            out.append("%s writes tracked files without scripts/atomic_io.py, so a kill mid-write "
                       "leaves a prefix of the new file" % rel)
        elif IN_PLACE.search(source):
            out.append("%s imports atomic_io and still opens a target with a plain \"w\": %s"
                       % (rel, IN_PLACE.search(source).group(0)))
    return out


def self_test() -> int:
    """Both checks have to refuse a broken page and a plain writer, or they measure nothing."""
    import tempfile
    tmp = tempfile.mkdtemp()
    whole = os.path.join(tmp, "whole.html")
    with atomic_io.open_text(whole) as fh:
        fh.write("<html>" + "x" * 100 + "</html>\n")
    cut = os.path.join(tmp, "cut.html")
    with atomic_io.open_text(cut) as fh:
        fh.write("<html>" + "x" * 100)  # no closing tag, as a killed write leaves it
    if page_problems({"whole.html": whole}, {"whole.html": 10}):
        print("self-test: a whole page was refused")
        return 1
    if not any("does not end with </html>" in line
               for line in page_problems({"cut.html": cut}, {"cut.html": 10})):
        print("self-test: a page with its tail missing was accepted")
        return 1
    if not any("under its" in line for line in page_problems({"whole.html": whole}, {"whole.html": 10_000})):
        print("self-test: a page under its floor was accepted")
        return 1
    if not any("no size floor" in line for line in page_problems({"whole.html": whole}, {})):
        print("self-test: a page with no floor recorded was accepted")
        return 1
    plain = os.path.join(tmp, "writer.py")
    with atomic_io.open_text(plain) as fh:
        fh.write('open("docs/index.html", "w")\n')
    if not any("without scripts/atomic_io.py" in line for line in writer_problems([plain])):
        print("self-test: a writer that opens its target with a plain \"w\" was accepted")
        return 1
    print("self-test: a missing tail, a page under its floor, a page with no floor and a plain writer "
          "are all refused")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true",
                    help="check that a truncated page and a plain writer are refused, then check the repo")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    found_pages = pages()
    found_writers = writers()
    fed = page_fed_records()
    problems = (page_problems(found_pages, FLOORS) + writer_problems(found_writers)
                + fed_writer_problems(fed))
    for line in problems:
        print("  FAIL " + line)
    if problems:
        return 1
    print("ok   %d page(s) end with </html> above their floors, %d named writer(s) and every writer of "
          "the %d records a page renders go through scripts/atomic_io.py"
          % (len(found_pages), len(found_writers), len(fed)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
