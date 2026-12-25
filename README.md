<p align="center"><img src="docs/banner.png" alt="dangle - two observations, or it is not a finding" width="100%"></p>

# dangle

**A subdomain takeover checker that shows why it decided.**

Site and browser demo: **https://samrudh2006.github.io/dangle/** · measured tables: [facts.html](facts.html)

[![ci](https://github.com/Samrudh2006/dangle/actions/workflows/ci.yml/badge.svg)](https://github.com/Samrudh2006/dangle/actions/workflows/ci.yml) [![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) [![python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)

```
git clone https://github.com/Samrudh2006/dangle && cd dangle
python3 -m dangle check blog.example.com
```

Not on PyPI yet, so the clone line is the one that works.

That is the whole setup: Python 3.9 or newer, no dependencies, no API key, no config file. It runs the same way in Windows cmd or PowerShell, on Kali or any Linux, and in Termux. CI runs the install and the CLI on ubuntu 22.04, windows-latest and macos-latest on Python 3.9 and 3.12, plus a Termux userland job that does `pkg install python` and `pip install .` inside `termux/termux-docker`; every one of those jobs has to pass before a change lands.

```
dangle check blog.example.com api.example.com   # check explicit hostnames
dangle explain blog.example.com                 # one host, full evidence, JSON
dangle fingerprints --verify                    # re-probe every provider, report drift
dangle scan example.com --format json --out report.json
```

## What makes it different

**A finding needs two independent observations.** The host is a CNAME into a provider that hands out names, *and* the provider's own response says the resource is not there. Nothing else is reported as a finding; it is a candidate with its evidence attached, an unverifiable host behind a WAF, or a dead record nobody can claim.

**Every verdict carries its evidence.** The report holds the CNAME chain hop by hop with the resolver that answered, the HTTP status and body hash, the fingerprint that matched and the exact string in the response, and the reason the provider's name is claimable.

**The fingerprint list is verified, not trusted.** 66 provider entries, every one written from a response dangle captured itself. `dangle fingerprints --verify` re-probes each provider with a random unregistered label and reports drift; CI runs it nightly, so a provider that changes its error page turns the build red instead of quietly breaking scans.

## Measured

Two numbers, kept separate: how much it finds, and how much noise it makes. Both come from `bench/results.json`; the method is in `bench/` and the ground truth is committed.

| What | Tool | Result | Rate | 95% CI | Note |
| --- | --- | --- | --- | --- | --- |
| detection | dangle | 37 of 66 | 56.1% | 44.1%-67.4% | confirmed dangling; a further 13 reported as candidates needing a human |
| detection | subzy | 17 of 66 | 25.8% | 16.8%-37.4% | reports VULNERABLE |
| detection | subjack | 11 of 66 | 16.7% | 9.6%-27.4% | run with -a |
| detection | nuclei | 8 of 66 | 12.1% | 6.3%-22.1% | http/takeovers templates, v3.11.1 |
| false positives | dangle | 0 of 388 | 0.0% | 0.0%-1.0% | every finding verified by hand and listed in bench/data/ground_truth.json |
| false positives | subzy | 2 of 388 | 0.5% | 0.1%-1.9% | hosts: connecteddeposits.huntington.com, devconnectedeposits.huntington.com |
| false positives | subjack | 0 of 388 | 0.0% | 0.0%-1.0% | run with -a |
| false positives | nuclei | 0 of 388 | 0.0% | 0.0%-1.0% | http/takeovers templates |

Read the two rows together with the corpus in mind: on this field corpus dangle had no candidates at all, so its zero there says the corpus holds no dangling records, not that dangle is precise. Its precision claim is the 37 confirmed findings on the labelled set, where every one was verified and all 66 are genuinely unclaimed by construction.

The field corpus is 388 real hosts from the 25 corpus domains that completed before the free certificate-transparency source started answering HTTP 429; the sweep records that per domain in `bench/data/sweep-state.json` and the CLI prints it as an incomplete host list rather than as zero subdomains.

Detection is measured on 66 labelled positives: one random unregistered label per provider, each a real dangling target, so every one of them is a takeover opportunity that exists right now. False positives are measured on 388 real subdomains of real companies, none of which is a dangling record, so every report there is a false positive.

Fingerprint liveness on the same day: **66 of 66** entries matched the provider's live response, 0 drifted.

## The false positives this is built to avoid

From the measured run, all checkable in `bench/data/`:

- **A live bank portal reported as a takeover.** subzy reported `connecteddeposits.huntington.com` as a Cargo Collective takeover. It is a working Huntington payments login (HTTP 200, 55 KB) whose HTML happens to contain the string `404 Not Found`, which is the whole of Cargo's fingerprint.
- **An Azure gateway error reported as a takeover.** `devconnectedeposits.huntington.com` returns a 179-byte Azure Application Gateway 404. Same string, same verdict.
- **Providers that answer every name.** Five providers (cloudfront, short.io, worksites, zoho, simplebooklet) resolve any label you ask for. A tool that reads NXDOMAIN as 'claimable' reports them as free; dangle found this in its own first verification run and marks them unverifiable.

## Safety

Read-only and passive: certificate transparency for names, DNS for records, a single GET to a candidate host. No brute force, no writes, no claim attempts, no exploitation. `--no-http` keeps it to DNS only.

## Docs

- Measured facts, method and limits: `facts.html` on the site, `bench/results.json` in the repo
- Why each design choice: `DECISIONS.md`
- Fingerprint database: `dangle/fingerprints.json`
- Licence: MIT

## Rebuild it

Everything the tables rest on is committed:

```bash
python3 bench/corpus.py        # writes bench/data/corpus.json
python3 bench/sweep.py         # checks every host with dangle, writes bench/data/sweep.jsonl
python3 bench/score.py         # scores sensitivity and quietness against bench/data/ground_truth.json
python3 bench/render_docs.py   # regenerates this README, facts.html and the site tables from bench/results.json
```

`bench/data/` holds the corpus, the ground truth and every baseline tool's raw output (subzy, subjack, nuclei), so the table can be re-derived offline. Only the sweep needs the network, and its result is committed, so re-running it is a choice rather than a requirement.



## Before you commit

Every commit in this repository must be authored and committed by
Venkata Satya Samrudh Dwivedula <samrudhdwivedula12@gmail.com>, with no agent, bot or
tool name in either field. A fresh clone resolves whatever identity the environment
gives it, so set it once per clone:

    git config user.name "Venkata Satya Samrudh Dwivedula"
    git config user.email "samrudhdwivedula12@gmail.com"

`scripts/check_commit_identity.py` reads the last fifty commits, the identity the next
commit would use, and the pre-commit hook, and fails on anything that is not his. CI
runs it on every push.
