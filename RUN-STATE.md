# State at end of run 1 (2026-12-24 ~12:50 IST)

## Done
- Package `dangle` in this directory: dns.py (DoH, cached), http.py, engine.py (verdicts + evidence),
  enumerate.py (certspotter + crt.sh), report.py (text/json/csv), cli.py, verify.py.
- `dangle/fingerprints.json`: 66 entries, every one written from dangle's own probe of the provider
  (bench/probe_providers.py, bench/data/probe-20261224.json).
- `dangle fingerprints --verify`: 66/66 matched on 2026-12-24, 0 drifted.
- tests/test_engine.py: 14 tests, all passing.
- pyproject.toml, LICENSE, .github/workflows/ci.yml (ubuntu/windows/macos matrix + nightly fingerprint verify).
- Local git commit 7eda0c9.
- Corpus: bench/data/corpus.json, 200 Tranco N4ZGW domains, rule in bench/corpus.py.
- Sweep: bench/sweep.py resumable; 23 of 200 domains processed (bench/data/sweep-state.json).

## Remaining
1. Finish the sweep (~180 domains, ~6.5 s/domain): `python3 bench/sweep.py --budget 85 --concurrency 32`
2. Ground truth: review every candidate by hand into bench/ground_truth.csv (host, our_verdict, truth, note).
3. Baselines: build subzy/subjack with go (go build was slow: run it with a long timeout, not inside a 115 s
   call), run subzy + subjack + nuclei on bench/data/hosts.txt, normalise to the same schema.
4. bench/score.py: confusion matrix, precision, FP rate with Wilson CI, baseline comparison -> bench/results.json
5. README.md (install line + run line at top, measured table citing results.json), facts.html, DECISIONS.md,
   site/index.html + site/facts.html for GitHub Pages.
6. Publish: create repo via his signed-in browser (cloud browser), create ONE fine-grained token
   ("dangle deploy", Contents + Pages write, 90 days) via the browser, save to vault, push, enable Pages,
   then PyPI (trusted publishing via the workflow), directories, awesome-list PRs.
