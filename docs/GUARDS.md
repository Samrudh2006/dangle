> Fleet-wide rules - the ones that are about how a guard, a landing or an edit goes wrong in any repository - live in the canonical set at https://github.com/Samrudh2006/soc-suite/blob/main/docs/FLEET-NOTES.md. This file carries only the rules specific to this project.

# How the guards behave

Every `scripts/check_*.py` in this repository is run by `scripts/check_all.py`, which enumerates them
by glob rather than by a list: a guard is run the day it is added, and the only exclusion is
`check_all.py` itself, which is named in the code. `python3 scripts/check_all.py --self-test` proves
the page guards fail on a broken number.

## Exit codes

| code | meaning |
| --- | --- |
| 0 | verified: the question was asked and the answer is good |
| 1 | the thing is wrong, and the guard can name what |
| 2 | usage error: bad flag or path. `argparse` returns this and nothing else does |
| 3 | cannot decide: no credential, no network, an absent object, a missing fixture |

A guard that cannot ask its question says so and returns 3. `check_nightly_freshness.py` is the
example: without a token or a saved runs response it can measure how old the record is but not
whether the scheduled run fired, so it prints `unverified:` and exits 3 rather than printing `ok` for
half a question. The sweep bins 3 (and the older 77, which means the same thing here) as unexercised:
those guards are printed with their reason, kept out of the count the green claim rests on, and
counted as attempted for the floor, because the floor is about enumeration and not about verdicts.

An aggregate inherits the codes it aggregates. `check_all.py` prints how many guards passed, failed and
could not decide, and returns 1 when anything failed, 3 when nothing failed but something could not be
asked, and 0 only when every guard decided and agreed. A known fault outranks an unknown one, so a run
with both says 1. `land.py` accepts 3 and says so, because a gate that is red for a known reason on
every push is a gate people learn to ignore; CI is where a guard without its instrument finds one.

A bin is where a guard stops running without stopping existing, and the unexercised ceiling is the
same principle one level up. One guard that cannot decide is a refusal at the gate: the sweep returns 3
and `land.py` refuses unless that guard is declared in `land_skip.json`. Three at once is a failure
before the gate is reached, because the ceiling is one - measured 2027-01-01 by making the browser
client absent, when three guards lost their instrument at the same moment, the ceiling tripped, and the
landing refused with "3 guard(s) unexercised, over the ceiling of 1". Both are refusals; only the first
is the exit-3 branch. And a declaration cannot be quietly removed to reach that branch: a case in the
suite holds the nightly guard's declaration in place, so emptying `land_skip.json` fails the suite
before the sweep can return 3.

Two codes belong to the sweep itself and mean nothing outside it: 75 ("this batch ended, run the same
command again") and 76 ("another run holds the gate lock").

## What a check may write

A check must not mutate its subject. `check_landing_numbers.py`'s self-test used to write a broken
copy of `bench/data/discover-cost.json` into the real path and restore it in a `finally`; a `finally`
covers a normal exit and an exception, and does not cover a kill, so a killed run could leave the tree
corrupted for the next run to measure. It now passes the broken record in-process through an
`OVERRIDES` map the record reader consults first. Where the subject is a tree rather than data, the
equivalent is a scratch copy - the cases in `tests/` do that, never editing the tracked file.

`check_all.py` writes `bench/results/runner.json`, and that is not the same thing: it is a report
about the run, not a check mutating its subject. The distinction is whether the file is the thing
being checked. The sweep fails when it has to rewrite that record, so the record is committed with
the change that moved it.

## What the census counts

`check_self_tests.py` sorts every guard in the gate into four buckets - proved able to fail by a
self-test that ran, proved by a unit test that ran, exempt with its evidence checked, and no case at
all - and refuses when the buckets do not add to the gate. `NO_CASE_MAX` is the honest number of
guards nobody has ever watched fail; it falls when a case lands and rises only with an argument.

## A long test night that dies with "Too many links"

A test run that fails with `cannot create directory '/tmp/...': Too many links`, or any `mkdtemp`
error in that shape, is /tmp exhaustion and not the change under test: enough directories were
created and never removed that the next command cannot start at all. The suite avoids it by making
one temporary root per run (`tests/temp_root.py`, `_RUN_ROOT`) and one numbered directory per case
under it, removed once when the process exits - so a case that calls `tempfile.mkdtemp()` directly
is the thing to fix, not the machine. Measured on 2 Jan: a 625-test run leaves three entries in
/tmp, all from the browser and a `delete=False` temp file, and none from the cases.

## What this file is for

The rules the gate holds, written down where a reader of the repository can find them, and where a
guard's own docstring is not the only place a decision lives.

FLEET-GATE-REFERENCE: docs/check-all-timings.md - the fleet reference for what a gate costs, what a green is worth, and the three outcomes (red, cannot-decide, green). Canonical copy: https://github.com/Samrudh2006/soc-suite/blob/main/docs/check-all-timings.md. This repository carries a pointer, not a copy.

## Where the landing preamble skip lives

scripts/land.py's `preamble_decision` skips the generator chain and the sweep when a sweep record is
complete for the exact tree being landed, and prints which of the three outcomes each guard got
("N decided, M undecided, K failed at <key>"). It landed in cadab0a with four cases in
tests/test_land_reuse_sweep_case.py. Before it, a landing whose gate was already green still spent
about a hundred seconds regenerating records and re-checking the sweep, which is why six land calls
on 2 Jan were killed between the last guard and the commit; the first landing after it committed in
33 seconds.

## What the page-weight budget measures, and what it does not

check_page_weight.py holds docs/index.html to 40,500 bytes. That budget is 7% of what a reader
actually downloads. Measured 2027-01-02, at 40,782 bytes of HTML, from the browser's own resource
timings on the built page:

  png   343,873   (60%)   the section screenshots
  fonts 134,640   (23%)
  html   40,782   (7%)
  js     28,072
  css    20,899
  svg     5,640
  json    1,446
  total 575,352 bytes over 15 requests

And the load time that buys, measured with Chrome's network emulation rather than localhost:
375 and 325 ms unthrottled, 6,601 and 6,634 ms at Regular 3G, 11,918 and 11,919 ms at Slow 3G.

So the budget is a discipline on the page's own markup, not a load-time constraint: it stops the HTML
growing sideways, and the reader's wait is set by the screenshots and the fonts. Any raise should be
argued against these numbers - what the extra bytes buy, and what they cost on a slow phone - rather
than against the headroom.

## A --check nothing invokes is a note, not a guard

`scripts/subset_fonts.py --check` answers whether the three woff2 files on disk are the ones the
record describes, whether the page can still draw its text, and what falls back. It could fail from
the day it landed and nothing asked it: this runner enumerates `check_*.py`, and that file is not one.

A note that cannot fail is decoration. A check that can fail and is never invoked is the same failure
one level out, because the work is done, the answer exists, and no pipeline ever sees it. That is
harder to notice than either: it looks like coverage.

`scripts/check_font_subsets.py` is the pipeline asking. It carries the script's three answers through
unchanged, and the third is the one that actually happens: reading a woff2 needs brotli, and a runner
without it has not found the fonts wrong, it has failed to look. Returning 1 there would turn a
missing tool into a font fault, so the guard returns 3, the sweep bins it as unexercised with its
reason, and `tests/test_font_subsets_case.py` proves all three directions - a font file whose bytes
the record does not know, a page that starts drawing a character outside the record's fallback list,
and no brotli at all.

The question to ask of any `--check` is not whether it works. It is who calls it.
