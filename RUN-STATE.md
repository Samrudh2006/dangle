# State at end of run 1 (2026-12-24 ~12:50 IST)

This file is a snapshot of the first day's work, kept as a record of where the
project started. It is not the current state, and the numbers below are the ones
that were true on that date: tests, commits, corpus coverage and the to-do list
have all moved since.

The current state is generated, not written by hand:

- `bench/metrics.json` holds every figure the page prints, each with the record it
  came from, and `scripts/check_all.py` fails if the page and the records disagree.
- `facts.html` is the readable version of those figures, rendered by
  `bench/render_docs.py` from the records rather than typed.
- `DECISIONS.md` holds the choices and what was rejected, with the measurement
  behind each one.

## What was true on 2026-12-24

- Package `dangle`: dns.py (DoH, cached), http.py, engine.py (verdicts + evidence),
  enumerate.py (certspotter + crt.sh), report.py (text/json/csv), cli.py, verify.py.
- `dangle/fingerprints.json` written from dangle's own probe of each provider
  (bench/probe_providers.py, bench/data/probe-20261224.json).
- `dangle fingerprints --verify`: every entry matched on that date, none drifted.
- Corpus: `bench/data/corpus.json`, 200 Tranco domains, rule in bench/corpus.py.
- `bench/sweep.py` resumable; the sweep had started and was not finished.

## What was on the list that day

1. Finish the corpus sweep.
2. Review candidates by hand into a ground-truth file.
3. Run the third-party baselines (subzy, subjack, nuclei) for comparison.
4. A scoring script: confusion matrix, precision, false-positive rate with an interval.
5. README, facts page, decisions, and the published site.
6. Publish the repository and the package.

Where each of those stands now is a question for the generated record above, not
for this file: several of them are done, some changed shape, and one was dropped
with its reason in `DECISIONS.md`.
