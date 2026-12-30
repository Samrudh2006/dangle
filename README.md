<p align="center"><img src="https://raw.githubusercontent.com/Samrudh2006/dangle/main/docs/img/dangle-header.svg" alt="dangle: 66 of 67 provider fingerprints matched, 388 noise hosts checked, 1 confirmed dangling withheld until its owner is told" width="940"></p>

# dangle

**A subdomain takeover checker that shows why it decided.**

Site and browser demo: **https://samrudh2006.github.io/dangle/** · measured tables: [facts.html](facts.html)

[![ci](https://github.com/Samrudh2006/dangle/actions/workflows/ci.yml/badge.svg)](https://github.com/Samrudh2006/dangle/actions/workflows/ci.yml) [![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) [![python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)

```
git clone https://github.com/Samrudh2006/dangle && cd dangle
python3 -m dangle check blog.example.com
```

Not on PyPI yet, so the clone line is the one that works.

That is the whole setup: Python 3.9 or newer, no dependencies, no API key, no config file. It runs the same way in Windows cmd or PowerShell, on Kali or any Linux, and in Termux. CI runs the install and the CLI on ubuntu 22.04, windows-latest and macos-latest on Python 3.9 and 3.12, plus a Termux userland job that does `pkg install python` and `pip install .` inside `termux/termux-docker`. A landing is read against its own run, per job, before it is called done: the CLI step is the one that catches a command that no unit test runs. The Termux container fails on its own now and then - a missing `getprop`, three failed `apt` attempts - and that is read in the log rather than counted as a regression, or as a pass.

```
dangle check blog.example.com api.example.com   # check explicit hostnames
dangle explain blog.example.com                 # one host, full evidence, JSON
dangle check --no-discover blog.example.com     # table only; the measured channel is on by default
dangle check --from-file hosts.txt              # a list you already have
cat hosts.txt | dangle check --from-file -      # or the same list on stdin
dangle check https://blog.example.com/post      # a pasted URL is read as its host
dangle fingerprints --verify                    # re-probe every provider, report drift
dangle scan example.com --format json --out report.json
```

The exit code says what the run established, which is what a CI job needs to know: `0` every host was decided and nothing was found, `1` a finding (or a candidate, with `--fail-on candidate`), `2` the command could not run as given, `3` nothing could be decided - every host went unresolved, so a green result would be a statement about the network rather than about the names.

### Try it now

**<https://samrudh2006.github.io/dangle/>** - the checker runs in the tab on a sample: pick a host, read the two observations it took, and see the verdict it drew from them. No install, no account, no key.

### Screenshots

| The page, with the two-observation rule | How much it finds, and how much noise it makes |
| --- | --- |
| <img src="https://raw.githubusercontent.com/Samrudh2006/dangle/main/docs/img/dg-hero-1440.png" alt="dangle landing page at 1440" width="640"> | <img src="https://raw.githubusercontent.com/Samrudh2006/dangle/main/docs/img/dg-measured-1440.png" alt="The measured table: findings, quiet hosts and the providers it cannot decide" width="640"> |
| What a visitor sees: one observation is a guess, two is a finding, and the page shows both observations rather than only the conclusion. | The measured side: what it found, how many quiet hosts it left alone, and the providers it cannot decide - named rather than guessed. Captured from <https://samrudh2006.github.io/dangle/>, not from a local build. |

### Architecture

```mermaid
flowchart LR
  A[host or a list] --> B[dns.py<br/>CNAME, NS, A records]
  B --> C[fingerprints.json<br/>provider fingerprints]
  C --> D[http.py<br/>the body the provider serves]
  D --> E[engine.py<br/>two observations, or no finding]
  E --> F[report.py<br/>the verdict and its evidence]
  B --> G[enumerate.py<br/>subdomains to check]
```

| Module | What it does | Where |
| --- | --- | --- |
| `enumerate.py` | the subdomains worth checking | `dangle/enumerate.py` |
| `dns.py` | the DNS observations: CNAME, NS, A | `dangle/dns.py` |
| `fingerprints.json` | the provider fingerprints, each written from a response dangle captured | `dangle/fingerprints.json` |
| `http.py` | the body the provider serves, and the status it came with | `dangle/http.py` |
| `engine.py` | the rule that matters: two observations, or it is not a finding | `dangle/engine.py` |
| `verify.py` | re-checks a finding without re-enumerating | `dangle/verify.py` |

## What makes it different

**A finding needs two independent observations.** The host is a CNAME into a provider that hands out names, *and* the provider's own response says the resource is not there. Nothing else is reported as a finding; it is a candidate with its evidence attached, an unverifiable host behind a WAF, or a dead record nobody can claim.

**Every verdict carries its evidence.** The report holds the CNAME chain hop by hop with the resolver that answered, the HTTP status and body hash, the fingerprint that matched and the exact string in the response, and the reason the provider's name is claimable.

**The fingerprint list is verified, not trusted.** 67 provider entries, every one written from a response dangle captured itself. `dangle fingerprints --verify` re-probes each provider with a random unregistered label and reports drift; CI runs it nightly, so a provider that changes its error page turns the build red instead of quietly breaking scans. That re-probe compares the provider's response, which is not the same claim as recognising the hostname its CNAME lands on: on 2026-12-28 an S3 alias began landing on `s3-w.us-east-1.amazonaws.com`, the response still matched, and a dangling bucket was read as not a candidate (commit 6262abe). `bench/fingerprint_drift.py` measures that second claim against DNS: 18 of 66 entries return a chain a table could match, 0 of those land on a provider other than the one the table names, and 0 of those match nothing at all.

**A guard on a number is not a guard on the sentence about the number.** On 2026-12-28 the stat block on the page was compared to the benchmark on every run, and the prose sentence beside it - "66 of 66 matched, 0 drifted" - was compared to nothing, so a red nightly verify left the page claiming green in words while the number changed underneath it. The same shape appeared twice in one night: `docs/schema.json` described a JSON key as a boolean and the tool printed an object, and nothing compared the description with the output. Both now derive from the record they describe (`scripts/check_page_claims.py`, `tests/test_json_schema.py`), and the rule is written down here because the next sentence added to this page will be trusted more than the number beside it.

**An atomic write is not a safe self-test.** On 2026-12-30 the gate's own self-test fell back to breaking the real `docs/index.html` for the length of one run, and to scrambling a real record when no guard took `--page`. Making those writes atomic is the wrong repair: an atomic write closes the window where a kill leaves a prefix, and does nothing about the window where a kill leaves a whole, wrong page that every later run reads with nothing marking it broken. A prefix is self-evidently broken; a complete page carrying a mutation is not, and that is strictly more dangerous. The fallback is gone rather than repaired, and the self-test refuses instead, naming the fix - add `--page` to a page guard. The rule generalises past this repository: a test that mutates a tracked file to prove itself has a broken product as its failure mode.

## Measured, not looked up

`dangle check --discover` answers a host the fingerprint table has no entry for by measuring the provider instead of looking it up: it fetches the page the provider serves for a name nobody has registered in its own zone, twice, learns the part of that page the provider varies per request, and compares the host against it. The same page, from a provider that serves its allocated names something else, is a finding; and the table's own entry is not consulted at all.

That claim is measured with the table switched off - an empty fingerprint database, so nothing can be confirmed from a table:

| Corpus | Hosts | Confirmed by the measured channel alone | Rate |
| --- | --- | --- | --- |
| the 66 labelled positives | 66 | 24 | 36.4% |
| the 388 real hosts of the field corpus | 388 | 0 | 0.0% |

The headline is out of 66 because 29 of those hosts get no page to compare and no verdict either way. Among the 37 the channel could decide, it confirmed 24 - 64.9%.

That rate is one label per provider, so it could be a property of the names drawn rather than of the providers. A second run drew a fresh label for every one of the same providers and reached the same decision on 65 of 66 of them, confirming 24 against the first run's 24. Where the two differ it is the provider, not the label: 0 of them served two different pages to two names nobody registered in the second run, which the tool refuses to decide on purpose.

Those 29 hosts are not hosts the tool has no answer for: it is one channel that has no answer, and the experiment is run with the table off. With the shipped table on, the same 29 split into 5 findings, 3 candidates, 2 refused as unverifiable and 19 not a candidate - and the 19 that come back not a candidate are names with no CNAME at all, a name registered at the provider's own zone rather than a customer subdomain pointing into it, so there is no record to dangle and 28 of the 29 have their own zone in the table already.

The positives figure moves by one host between runs, and on the volatile half rather than the DNS half: `dangle-pweqe626qnbz.agilecrm.com` read dangling at 17:12Z and not_a_candidate at 21:29Z on 2026-12-27 because the page the provider serves for it stopped matching the page it serves for a name nobody registered. A run of this measurement is a reading of a moving provider, not a constant.

The field row splits the same way: 380 of those 388 hosts got no page to compare, and of the 8 the channel could decide it flagged 0.

A corpus with candidates in it is buildable rather than hypothetical: of the 15274 real hosts enumerated under 101 companies, 830 point into a takeover-prone provider (54.3 per thousand). At that rate a hundred candidates costs about 1841 hosts, which is one or two companies rather than a survey.

The candidates have been through the tool, not only counted: 852 scanned so far, which is 481 claimed by a live resource, 69 dead records pointing at nothing, 217 not a candidate because the provider's name resolves and only resolves while the resource exists, 84 refused as unverifiable, and 1 dangling. That last one is a real finding on a live company domain - the record points at a name in a provider zone that has no wildcard and answers that one name with no address. It was put to two public resolvers over HTTPS, google and cloudflare, and both answered the same way, which is the evidence `bench/data/finding-verification.json` holds - the statuses, the counts and a hash of the host, never the name. Its host is withheld, and no claim was attempted. The standing decision, made 2026-12-28, is that a dangling host on a live company domain stays withheld by default and becomes disclosable only on a positive instruction from the owner of the record - so an unanswered question leaves it withheld rather than making it public. The same rule covers every disclosure question on this project.

And none of the 388 carries a CNAME into a takeover-prone provider, so the differential channel had nothing to decide there at all: the zero says the corpus holds no candidates, which is a weaker claim than precision and is the one the record supports.

The second row is the one that matters for noise: every host in the field corpus is a real subdomain of a real company and none of them is a dangling record, so every confirmation there would be a false positive. The record is `bench/data/discover.json`, run on 2026-12-28, one row per host with the zone it measured, the status of the unregistered-name page and the decision it reached; the certificate-transparency control was refused (certspotter: certspotter_403), so every decision above rests on the unregistered-name page, its noise and the error-status rule alone.

The channel refuses more than it confirms, and says why: 10 host differs from unowned page, 29 no unowned page measured, 1 unowned page unstable, 1 unowned page was a server error, 1 unregistered name answered with success.

## One run of the command the page tells you to run

`dangle scan huntington.com --limit 30`, recorded in bench/data/scan-run.json on 2026-12-27 23:26: certspotter (314 names) and crt.sh (731 names) answered, 848 hosts in total, and the first 30 were checked in 0.8 seconds. The run spent 0 HTTP requests - every host in that sample resolves in its own zone, so there was nothing for the measured channel to probe. What each contributed: certspotter returned 314 names, 117 of them unique in 14.0 s, and crt.sh returned 731 names, 534 of them unique in 35.6 s.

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

**The nuclei row was re-run at its widest setting on 2026-12-27.** A reader can fairly ask whether the comparison used the narrowest template set. It did: `http/takeovers` only, on 2026-12-24. Re-run with the full `-tags takeover` set, which pulls in the `dns/` takeover templates as well, nuclei reported **9 of 66** instead of 8. Nothing matched in the DNS templates; the one host it gained came from a `http` template that was added to nuclei-templates after 24 December. The command and the raw output are in `bench/results.json` under `nuclei_full_tag_recheck` and in `bench/data/nuclei-tags-positive.jsonl`.

Fingerprint liveness on the same day: **66 of 67** entries matched the provider's live response, 0 drifted, 1 unprobeable and 0 unreachable.

## The false positives this is built to avoid

From the measured run, all checkable in `bench/data/`:

- **A live bank portal reported as a takeover.** subzy reported `connecteddeposits.huntington.com` as a Cargo Collective takeover. It is a working Huntington payments login (HTTP 200, 55 KB) whose HTML happens to contain the string `404 Not Found`, which is the whole of Cargo's fingerprint.
- **An Azure gateway error reported as a takeover.** `devconnectedeposits.huntington.com` returns a 179-byte Azure Application Gateway 404. Same string, same verdict.
- **Providers that answer every name.** Five providers (cloudfront, short.io, worksites, zoho, simplebooklet) resolve any label you ask for. A tool that reads NXDOMAIN as 'claimable' reports them as free; dangle found this in its own first verification run and marks them unverifiable.

## Safety

Read-only and passive: certificate transparency for names, DNS for records, one GET to a candidate host and, with the measured channel on (the default), two unregistered-name probes and up to six controls in the provider's own zone (its apex, www, and up to four names passive DNS lists) - nine requests at most before redirects, none of them a write, plus at most five redirect hops on any one of them now that a redirect is followed only within the host and only to a public address; in the measured run the worst host cost nine, two cost five, and every host whose chain ends in its own zone cost none. No brute force, no claim attempts, no exploitation. `--no-http` keeps it to DNS only, `--no-discover` keeps it to the single GET.

**A timeout is a deadline.** The control lookup and the certificate sources were the slow part: three zones cost 69.4 s at a caller timeout of 8.0 s, because the retry helper counted the timeout per attempt and the control lookup had a 20 s floor of its own. Both obey the caller now, and the same three zones cost 11.1 s. Five hosts, cold, went from 40.8 s to 5.1 s with the verdicts unchanged.

**Where it cannot decide, it says so and names them.** 21 of the 66 providers answer a name nobody registered with nothing at all: for those, comparing a host's page with the page served for an unregistered name cannot decide anything, and the tool says so instead of guessing. They are listed here rather than left to be discovered one unverifiable host at a time: `azurewebsites.net` (the zone answers a name nobody registered with nothing at all, at DNS as well), `brightcove.com` (the zone answers a name nobody registered with nothing at all, at DNS as well), `cargocollective.com` (the zone answers a name nobody registered with nothing at all, at DNS as well), `cloudapp.azure.com` (the zone answers a name nobody registered with nothing at all, at DNS as well), `cloudfront.net` (the zone answers any name at DNS, so a name that resolves says nothing), `digitaloceanspaces.com` (the zone answers a name nobody registered with nothing at all, at DNS as well), `elasticbeanstalk.com` (the zone answers a name nobody registered with nothing at all, at DNS as well), `elb.amazonaws.com` (the zone answers a name nobody registered with nothing at all, at DNS as well), `fastly.net` (the zone answers a name nobody registered with nothing at all, at DNS as well), `fly.dev` (the zone answers a name nobody registered with nothing at all, at DNS as well), `instapage.com` (the zone answers a name nobody registered with nothing at all, at DNS as well), `jetbrains.space` (the zone answers a name nobody registered with nothing at all, at DNS as well), `ondigitalocean.app` (the zone answers a name nobody registered with nothing at all, at DNS as well), `pingdom.com` (the zone answers a name nobody registered with nothing at all, at DNS as well), `short.io` (the zone answers any name at DNS, so a name that resolves says nothing), `simplebooklet.com` (the zone answers any name at DNS, so a name that resolves says nothing), `tierranet.com` (the zone answers a name nobody registered with nothing at all, at DNS as well), `trafficmanager.net` (the zone answers a name nobody registered with nothing at all, at DNS as well), `trydiscourse.com` (the zone answers a name nobody registered with nothing at all, at DNS as well), `worksites.net` (the zone answers any name at DNS, so a name that resolves says nothing), `zohopublic.in` (the zone answers any name at DNS, so a name that resolves says nothing). For these, check by hand - the tool will not guess.

**A redirect cannot point it somewhere else.** The host under test supplies the URL, so a 302 from it is followed only when it stays on the same host and every address that host resolves to is public unicast - not loopback, link-local, private, carrier-grade NAT or a cloud metadata address. The address check is what makes it hold: a public name that resolves to 169.254.169.254 is refused. Every hop is recorded with its status and Location, and every hop counts as a request. The original host is not constrained: redirects are the untrusted host's decision, the target is the operator's.

## Honest limits

What this build cannot do, and where the thing that would go red is. Each of these is a claim about this repository, not about the world; the row says what makes it true.

- A redirect is followed only within the host under test, and only to an address that is public unicast - never loopback, private, carrier-grade NAT or a cloud metadata address.
- A zone that answers its own unregistered names cannot confirm anything, so the tool refuses to compare and says so.
- A chain that runs out of hops is unverifiable, not a finding.
- An unregistered-name page that changes between the two probes is refused rather than compared.
- A CNAME that points at itself is unverifiable, not a loop to be followed.
- Every number this README states names the file it is read from, and the row fails when the two disagree.
- The verification record behind the fingerprint numbers is not older than 36 hours - the nightly cron is 03:41Z and a fire has landed nearly eight hours late, so the window covers a late fire rather than a punctual one.
- A caller's timeout is a deadline for the whole lookup, not a budget per attempt.

**How each of these is checked.** A limit nobody tests is a sentence. No tracked file here is written in place by anything the gate runs: every writer of a page, and of every record a page renders, goes through `scripts/atomic_io.py`, and `scripts/check_page_complete.py` finds those writers from the builders' own source rather than from a list. `scripts/check_limits_backed.py` fails when a name below stops existing, and when the untested count goes up.

| Limit | Held by | Goes red first | About |
|---|---|---|---|
| A redirect is followed only within the host under test, and only to an address that is public unicast - never loopback, private, carrier-grade NAT or a cloud metadata address. | `test_a_hop_to_another_host_is_refused`, `test_a_public_name_resolving_to_the_metadata_address_is_refused`, `test_loopback_and_private_addresses_are_refused` | `test_a_hop_to_another_host_is_refused` | tool |
| A zone that answers its own unregistered names cannot confirm anything, so the tool refuses to compare and says so. | `test_a_zone_that_answers_its_unregistered_names_is_not_confirmed` | `test_a_zone_that_answers_its_unregistered_names_is_not_confirmed` | tool |
| A chain that runs out of hops is unverifiable, not a finding. | `test_a_chain_that_runs_out_of_hops_is_unverifiable` | `test_a_chain_that_runs_out_of_hops_is_unverifiable` | tool |
| An unregistered-name page that changes between the two probes is refused rather than compared. | `test_an_unstable_unregistered_page_is_refused` | `test_an_unstable_unregistered_page_is_refused` | tool |
| A CNAME that points at itself is unverifiable, not a loop to be followed. | `test_a_cname_that_points_at_itself_is_unverifiable` | `test_a_cname_that_points_at_itself_is_unverifiable` | tool |
| Every number this README states names the file it is read from, and the row fails when the two disagree. | `scripts/check_readme_row_numbers.py` | `scripts/check_readme_row_numbers.py` | tool |
| The verification record behind the fingerprint numbers is not older than 36 hours - the nightly cron is 03:41Z and a fire has landed nearly eight hours late, so the window covers a late fire rather than a punctual one. | `scripts/check_nightly_freshness.py` | `scripts/check_nightly_freshness.py` | world |
| A caller's timeout is a deadline for the whole lookup, not a budget per attempt. | `test_the_retries_fit_inside_the_caller_timeout`, `test_no_attempt_is_given_more_than_what_is_left` | `test_the_retries_fit_inside_the_caller_timeout` | tool |

## What each number is read from

Every row names the file its number is in, so a reader can check one without running
anything. Ratios and ranges are not here: a value like `65/66` is not a number any file
contains, and a row nothing can check is worse than a row that is not there.

| Figure | Value | Read from |
| --- | --- | --- |
| Hostnames enumerated | 15,274 | `bench/data/field-cnames.json` |
| Hostnames with a CNAME | 3,603 | `bench/data/field-cnames.json` |
| Hostnames into a takeover-prone provider | 830 | `bench/data/field-cnames.json` |
| Candidate rows scanned | 852 | `bench/data/field-cnames.json` |
| Claimed | 481 | `bench/data/field-cnames.json` |
| Not a candidate | 217 | `bench/data/field-cnames.json` |
| Unverifiable | 84 | `bench/data/field-cnames.json` |
| Dead CNAME | 69 | `bench/data/field-cnames.json` |
| Dangling | 1 | `bench/data/field-cnames.json` |
| Fingerprint entries live | 67 | `bench/data/fingerprints-verify.json` |
| Fingerprints unprobeable | 1 | `bench/data/fingerprints-verify.json` |
| Fingerprints drifted | 0 | `bench/data/fingerprints-verify.json` |
| Tests in the suite | 417 | `bench/results/runner.json` |
| Guards in the runner | 41 | `bench/results/runner.json` |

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
python3 bench/build_metrics.py # one file with every figure the page states, from the runs above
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

`scripts/check_commit_identity.py` reads the last fifty commits and the identity the
next commit would use, and fails on anything that is not his. CI runs it on every push.
A pre-commit hook in `.githooks/` runs it too, in a clone that sets
`git config core.hooksPath .githooks` - and only there: this environment injects
`core.hooksPath=/dev/null` through `GIT_CONFIG_PARAMETERS`, so a hook runs only when the
commit command re-enables it with a later `-c`. `scripts/land.py` does not, deliberately:
the hook runs `check_staged.py --intends-all`, which examines nothing once everything is
staged, so it would print a pass for a check that watched nothing - and a vacuous pass is
worse than no check, because it looks like evidence. `land.py` calls `check_staged.py`
itself, with the explicit list of staged files, and reads the commit back afterwards.

