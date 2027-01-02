# Decisions

Every choice a reviewer might ask "why that way?" about, with what else was on the
table and what the choice cost. Cite an entry as **D-3**.

---

## D-1 - A finding needs two independent observations, not one

**Decision.** dangle reports a host as dangling only when DNS shows a CNAME into a
provider that hands out names *and* the provider's own response says the resource is
not there. Everything short of that is a candidate, unverifiable, dead or clean.

**Alternatives.** The common design: match a fingerprint string in the response body
and call it vulnerable. That is what subzy does, with no DNS check at all; subjack
adds a CNAME filter but still decides on the body.

**Why this one.** One observation can be wrong in ways the user cannot see: a live
site's 404 page, a WAF challenge, a provider that changed its wording. Two
observations that agree are much harder to produce by accident, and when they do
disagree the honest answer is "look at this", which is what a candidate is.

**Cost.** Recall. On the labelled positive set dangle confirms 37 of 66 unregistered
names; a tool that matches any not-found string would "confirm" more, and also more
that are not real.

---

## D-2 - The fingerprint list is data with a provenance, and it is verified, not trusted

**Decision.** `dangle/fingerprints.json` carries 66 entries, each written from a
response dangle captured itself from the provider with a random unregistered label.
`dangle fingerprints --verify` re-runs that probe against every provider and reports
drift; CI runs it nightly.

**Alternatives.** Import can-i-take-over-xyz's list, as subzy and subjack do at
runtime. It is the de facto standard and it is free.

**Why this one.** A borrowed list is a claim nobody in this repository measured, and
its rot is silent: the scan simply stops finding things, or starts finding the wrong
ones. The verify command turns that into a red build. When this database was first
written, verification immediately caught five providers that wildcard every name
(cloudfront, short.io, worksites, zoho, simplebooklet) and four entries whose
wording had changed - entries that would have produced wrong verdicts.

**Cost.** Every entry has to be probed and dated by hand, and the list is smaller
than a borrowed one (66 entries against 76 upstream).

---

## D-3 - Three classes, because "404" is not one thing

**Decision.** An entry is `confirming` (the response can only mean the resource is
gone), `ambiguous` (a generic not-found page that a live site also returns),
`blocked` (a challenge), `wildcard` (the provider answers every name), or `nxdomain`
(unregistered names do not resolve).

**Why.** The single biggest source of takeover false positives is treating every
404 as unclaimed. 16 of the 66 entries are ambiguous for exactly this reason, and
they can never produce a finding, only a candidate.

---

## D-4 - Zero runtime dependencies

**Decision.** DNS over HTTPS and HTTP are implemented against the standard library.
No dnspython, no requests.

**Alternatives.** dnspython is better at DNS than this resolver is.

**Why this one.** The tool has to install and run with one command on Windows cmd,
on Kali and in Termux. A C extension in the dependency chain is the usual reason
that fails on one of the three. The cost is a resolver that handles A, CNAME and
NXDOMAIN and nothing else, which is all a takeover verdict needs.

---

## D-5 - Read-only, one GET, no brute force

**Decision.** dangle enumerates from certificate transparency only, resolves, and
sends a single GET to a candidate host. It never guesses labels against a target's
nameservers and never attempts a claim.

**Why.** A takeover check does not need to touch anything a browser would not, and a
scanner that brute-forces labels against third-party resolvers is the reason these
tools get blocked.

**Cost.** Hosts that never appeared in a certificate are invisible to it. `--from-file`
covers the case where the operator already has a host list.

---

## D-6 - Sensitivity and quietness are reported separately

**Decision.** The facts page reports two numbers that are never combined: detection
on a labelled positive set (66 genuinely unclaimed provider names) and false
positives on real subdomains (none of which is dangling).

**Why.** A single score hides the trade the tool is making. Anyone can have perfect
sensitivity by reporting everything; the question is what it costs in noise.

---

## D-7 - The provider's behaviour is measured, so the table is not the ceiling

**Decision.** `dangle check --discover` answers a host the fingerprint table has
no entry for by measuring the provider: two names nobody has registered in the
provider's own zone, the part of that page the provider varies per request
learned from the pair, then the host. Same page and same status as the
unregistered name, from a provider that serves its allocated names something
else, is a finding. The table is not consulted for that decision, and its answer
is kept in the evidence beside the measured one.

**Alternatives.** Add more entries. That is what every tool in this category
does, nuclei included, and it is why their coverage is a function of how many
templates somebody has written: a provider nobody has written an entry for is
invisible, and an entry that has gone stale is worse than none.

**Why this one.** The page a provider serves for a name that does not exist is
not a fact about the tool's author, it is a fact about the provider, and it can
be read at scan time. Doing so removes the table as a ceiling without asking
anybody to write anything, and it turns the one thing this category cannot do -
decide a provider it has never seen - into a measurement.

**Cost, measured.** With the table switched off, the measured channel confirms
22 of the 66 labelled positives and 0 of the 387 field hosts it completed. It
refuses the rest with a reason rather than a guess: 30 of the 66 providers did
not answer a name nobody registered at all (S3, CloudFront, Fastly and the
Azure families answer no such name over HTTP), 13 hosts served something other
than the unregistered page, and one provider answered 200 for a name nobody had
registered, which is the signature of a provider that serves every name alike
and is refused outright.

**What it still cannot do.** A provider that serves the same 4xx page for names
it has allocated and names it has not is undecidable by any HTTP response, and
the control that catches it is certificate transparency, which refused (403)
for the whole measured run. The apex of the provider's zone is recorded as a
weak anchor rather than acted on, because on a provider whose own apex is not a
site (herokuapp.com is not an app) it legitimately gets the same not-found page.

## D-8 - A record holds the best evidence per key, never the last run

Five overwrite defects in one night, all the same defect, each fixed where it
last bit: a refused enumeration wrote zeros over a measured run; a scan with
nothing to scan wrote over a precision block; a re-run that found fewer names
replaced a fuller block and moved the rate from 36.8 to 42.6 per thousand; a
two-candidate scan replaced an eighteen-candidate one. The sites differ because
each record was written by its own script, trusting that a run's output is at
least as good as the last run's. A throttled certificate source makes that
false, in a different way each time.

**The rule.** A record that holds only the last run is wrong whenever a run is
thinner than the one before. Records merge by keeping the best evidence per
key: `bench/records.py` holds the rule, and each caller states what "best"
means for its own fields - more hosts for an enumeration, a newer verdict for a
host that was re-checked. What the helper will not do is decide by arrival
order, and a block that states counts without the rows behind them is not
mergeable evidence at all: it cannot be combined with anything, so the caller
keeps whichever covered more.

**Where it does not fit, and why.** Three records are deliberately not merged.
`bench/data/discover.json` is a snapshot of one measurement of the corpus, and
the page dates it; merging two runs would produce a record of neither.
`bench/data/scan-run.json` is one run of the command the README tells you to
run, and its value is that it is exactly that run - it is protected by refusing
to be written at all when nothing was enumerated. `bench/metrics.json` is
derived, rebuilt from the other records, so it inherits their rules rather than
having one of its own.

**The cost.** A record now says more than "what happened last time", which is
also a claim about when it was last fully measured: the page states the date of
each record it cites, and `check_page_claims.py` fails a page that does not.

## D-9 - A refused page is not always a refused question

The measured channel decides a host by comparing the page the provider serves for a name
nobody registered with the page it serves for this one. When the provider serves the same
page for every name, that comparison cannot decide anything, and the host is reported
unverifiable on purpose rather than guessed at.

That refusal is about the page, and the page is not the only evidence. For a provider whose
distribution name resolves only while the resource exists, DNS already answers the
question: a live name has an address and a deleted one has none. Measured on 2026-12-28
(`bench/data/empty-answer-signal.json`): three distribution names behind hosts that serve a
site all answered with an address, two deleted distributions and two names nobody
registered answered with none.

**The rule.** A provider may declare that the target's own address decides, and only after
that declaration is measured for that provider. It is not a general rule, because it is
false for S3, whose endpoint resolves for every bucket name whether or not the bucket
exists. The test that decides whether it applies to a provider is the one in
`bench/empty_answer.py`: live names must answer with an address and absent names must not.

**Why it is written down rather than implemented in a hurry.** Twelve of the sixteen
unverifiable hosts in the field candidate scan are CloudFront-fronted and refused by the
page test. If the rule holds for CloudFront they become decidable, which is a real coverage
gain - and if it is applied to a provider it does not hold for, it turns a live resource
into a finding, which is the failure this tool exists to avoid. So it ships as a decision
with its evidence, and the next change to the engine that uses it has to carry the
per-provider measurement with it.

## D-10 - A partial scan carries the names it has not scanned

The field candidate scan is the coverage number the page quotes: how many real hosts that
point into a takeover-prone provider were decided, out of how many were found. It has only
ever been able to move forward one way - a run re-enumerates the domain, takes the
candidates that are not already rows, and scans those. That works while each enumeration is
at least as wide as the last.

It stopped working on 2026-12-28. The record held 88 decided hosts of 182 candidates, and
the next runs' certificate enumeration returned only hosts already decided, because both
free sources were thinner that hour. `scan_todo` saw nothing new, scanned nothing, and the
record stayed at 88 - not because the other 94 were undecidable, but because the names had
never been written down anywhere but that one run's memory.

**The rule.** What a partial scan has not scanned is part of the record, by name
(`scan.queue`), and a run with nothing new falls back to it. A decided host is dropped from
the queue; a redacted host is never in it, because redaction rewrites the row the host is
already in and the queue is built from rows that exist.

**What this does not fix.** The 94 names from the run that found them are gone: they were
never stored, and the queue starts from the next enumeration that is wide enough to produce
them. The record still says 88 of 182, which is the truth. What changes is that the number
can no longer get stuck this way.

## D-11 - A red job is read before it is believed

CI runs the suite on ubuntu, macos, windows and a Termux userland, and it also runs the CLI
for real on each ("The CLI answers on this platform"). Those last steps are the ones that
catch what the unit suite cannot: on 2026-12-28 a refactor deleted a helper and every
`dangle check <host>` raised NameError while 190 unit tests stayed green - the CLI step
failed on all seven jobs, and the commit was reported as landed before anyone read it.

**The rule.** A landing is not reported until its own run is read, per job. "Guards pass" is
a statement about the repository; it is not a statement about CI, and the two disagreed for
two commits.

**A red job is not automatically a defect.** The Termux job failed on aec1208 with
`termux-exec.postinst: Failed to get android_build_version_sdk value from 'getprop'` and
three failed apt attempts, exit 127 - the container's package manager, not the code. The
same job passed on the commits either side of it. The workflow already retries apt three
times, so a transient failure costs one job rather than a re-push, and the log says which
kind of failure it was. Reading the log is what separates the two.

## D-12 - A finding is only what the verification step would confirm

The tool has two places that decide a host is dangling: `dangle check`, which runs the
chain and the provider's answer, and `bench/verify_finding.py`, which re-asks two public
resolvers and confirms or refuses. On 2026-12-28 they disagreed about one host on a live
company domain: the CLI called it a finding, the verification refused to confirm it, and
the field record kept it undecidable. Two parts of one tool, two answers, about the same
host.

The CLI was wrong. It reached `cname_target_missing_and_name_is_claimable` from one
observation - the CNAME target answers NXDOMAIN - and asserted that the name is
claimable. What that observation measures is that the name does not exist, and that names
nobody registered in the same zone do not exist either. What it does not measure is the
step a finding needs: that a resource which was deleted returns its name to that state at
that provider, so somebody else can take it. Nobody has measured that for the provider in
question, and the tool must not encode an answer it did not take.

**The rule.** A finding is what the verification step would confirm. An empty answer
(NoError with no address) stays a finding where the provider's zone was measured to
answer unregistered names that way, because that state was measured. A target that
answers NXDOMAIN does not, and is reported as unverifiable with the reason saying so:
"nobody has measured whether a deleted resource's name goes back to that state at this
provider, so this is one observation and not a finding."

**What is still open.** The confirmation step lives in the scan, not yet inside
`dangle check`: a plain check reports the empty-answer class as a finding from one
observation, where the scan would put it to two resolvers first. Bringing the second
opinion inside the command is the next piece of this decision, not a part of it that is
done.

## D-13 - A chain that names two providers is attributed to the first one (open, not observed)

`match_provider` walks a chain's CNAME targets in order and returns the first provider
entry that matches. For a chain that runs example.com -> acme.herokuapp.com ->
acme.github.io, the name that has to be claimable is the last one, so the provider label
would name the wrong provider. The verdict logic around it is unchanged - the terminal
name is what the DNS verdict is drawn from - but the `provider` field a reader sees would
be the forwarding provider rather than the one holding the missing name.

**Measured on 2026-12-28:** `bench/chain_providers.py` followed the first 30 claimed and
dead chains in the record live, and **none of them names more than one provider**. So the
shape is a real gap in the attribution and not an observed defect: nothing in the record
today is labelled with the wrong provider.

**Why it is not changed here.** The shared-CDN rule below it (five providers moved behind
CloudFront, Fastly and ELB, and were being attributed to the CDN) exists because "first
match" was already adjusted once for a measured problem. Changing the order without a
measured case would be the same mistake in the other direction. If `chain_providers.py`
ever reports a chain with two providers, that host is the case to fix it on.

## D-14 - A dangling host is withheld by default, and only a positive instruction discloses it

The one host this record holds a dangling verdict on sits on a live company domain. It was
put to its owner twice on 2026-12-28 and not answered. The decision, taken 2026-12-28: it
stays withheld. Withholding is the safe default and costs nothing; a question asked a third
time is a nag rather than a decision.

The general rule, which applies to every disclosure question on this project and not only
to the host held today: **the default is withhold, and only a positive instruction from the
owner of the record makes something disclosable.** An unanswered question leaves it
withheld. `bench/data/disclosure-policy.json` holds the decision with its date, and the page
states it from that file rather than from memory.

If a future lane finds the held host already published elsewhere, that is a different fact -
it comes back with the evidence rather than being decided inside the lane.

## D-15 - Fingerprint markers are matched exactly as the provider served them

Body markers are compared byte for byte, so "No such app" does not match "no such app". Measured
2026-12-29 by asking the matcher directly: the exact string is a hit, the lowercased body is a miss.

That is deliberate. A marker exists to recognise one provider's unregistered-name page among
every other page on the web, and case-insensitive matching widens it to every page that says the
same words in any casing - including help pages and error aggregators that quote it. The failure
mode of exact matching is the safe one: if a provider changes its capitalisation, the fingerprint
stops matching, the host becomes undecided rather than a finding, and the nightly verify reports
drift the next morning because it compares the same markers. A missed decision that is visible
beats a wrong finding that is not.

The cost is stated so nobody rediscovers it as a surprise: a provider that only changes casing
turns its hosts from decided to undecided until somebody re-captures the entry. `tests/
test_marker_case.py` pins the behaviour so a future change to it is a decision rather than an
accident.

## D-16 - CI parity is a guard, and its declarations are three, not zero

Measured 2026-12-29: the workflow runs 6 checks; the runner ran 1 of them itself and covered 2 more
through a guard (a new CLI smoke that runs `dangle check example.com --no-http` and refuses a bad
hostname with exit 2), leaving 3 that CI runs and a green local run never did: the two live
fingerprint re-probes and the nightly record the job writes for its summary. Those three are
declared in `scripts/check_all.json` with their reasons, so the block is not the empty one this
note first expected. A declaration without a reason counts as unproven and fails.

Cost: the parity guard reads the workflows as text, so a check CI starts running in a shell form the
patterns do not recognise (a make target, a nested script) is unaccounted only if the pattern set
catches nothing; a command CI runs through another tool is invisible until a pattern names it. The
floor moves with the count (16 for 18 guards) so a guard dropped from the repository is caught.

## D-17 - A CNAME the resolver does not serve is still a CNAME

Measured 2026-12-29 against a stub resolver in tests/test_flattened_cname.py: when a resolver answers
a CNAME query with the final name's addresses and no CNAME record, the addresses carry the final
name as their owner. That owner is the target the chain would have shown.

Before this, the hop read as the end of the chain, so a host whose chain was flattened came back
`not_a_candidate, no_cname_into_a_takeover_prone_provider` - a decided verdict about a chain the run
never saw. The hop now records `CNAME_NOT_SERVED` with the owner it observed and the chain continues
from there, so the verdict is about the provider's answer.

Measured 2026-12-29 (bench/flattened_scan.py, record bench/data/flattened-scan.json, commit
f739678), over the 217 rows whose verdict is not_a_candidate - the rows a flattened chain could have
hidden in. Two resolvers are asked, not three: cloudflare and google are the whole list.

  cloudflare  checked 217, asked 217, flattened 0 (0.0%), CNAME served 215, NXDOMAIN 2, unmeasured 0
  google      checked 217, asked 217, flattened 0 (0.0%), CNAME served 213, NXDOMAIN 4, unmeasured 0

A zero is worth nothing without a positive control, so the same run asks five hosts the corpus
already knows have a CNAME, for addresses as well as for the CNAME. On both resolvers three of the
five answered with addresses owned by the target name - the exact signal the detector reads. The
zero therefore says "both resolvers served the CNAME on every host that could be asked", not "the
detector never fires". check_flattened_scan.py enforces that pairing: a zero with a control that
never saw the signal is a red guard, and so is a bucket set that does not add up to the hosts
checked.

So the defect this closes is not one the corpus is currently full of; it is one that would have
been invisible if it had happened, and the record now says by how much it did not happen. One host
answered NXDOMAIN on google in one pass and served in another: DNS is live and the passes are not
the same instant.

## D-18 - Published figures are a file with a record behind each one

results/figures.json lists every figure this tool publishes as {name, value, file, keys, note}. The
file is generated by scripts/render_figures.py from the records themselves, and `--check` recomputes
every value and fails on any disagreement, including a figure whose key no longer resolves. The
runner picks the script up as a guard because it answers --check, so a figure cannot drift from its
record without a red build.

Proved able to fail, not assumed: publishing "Hostnames enumerated: 15,275" against a record that
says 15,274 gave "FAIL figures: 'Hostnames enumerated' publishes 15,275;
bench/data/field-cnames.json says 15,274", exit 1. tests/test_figures.py holds that case and the
stale-figure case.

Why a second file when bench/metrics.json already holds the numbers: metrics.json is the page's own
view, grouped for rendering. figures.json names the record and the key for each number, so a
citation can read it at HEAD and check it against the commit it names without trusting this page.

Not published: figures with no field to read, such as the test count and the guard count. They are
runner output, they are stated where the runner prints them, and putting them here would be a value
with no owner.

## D-19 - The runner writes the numbers it produces

D-18 left the test count and the guard count unpublished because they had no field to read. That was
the wrong half of the rule: a published figure with no owner is the problem, so the answer is an
owner, not an omission. scripts/check_all.py now writes bench/results/runner.json after a run in
which every guard and the suite passed: {tests, guards, floor, ran_at, commit, note}. It writes only
when tests, guards or floor change, so a quiet run leaves the tree alone and ran_at means "when these
numbers were measured", not "when the runner last ran".

Measured 2026-12-29: 315 tests, 21 guards, floor 18. Publishing 314 against that record gives
"FAIL figures: 'Tests in the suite' publishes 314; bench/results/runner.json says 315", exit 1.

Both directions are covered: the figures guard fails when the published value leaves the record, and
the runner rewrites the record when the record leaves the run - a hand-edited runner.json is
corrected by the next green run, and the stale published figure then fails.

## D-20 - One canary per mechanism, and it says which mechanism answered

Every guard in this repository checks that the tool does not say something false. None checked that
it still says the true thing, so a detector could stop detecting while every negative test passed.
scripts/check_detector_canary.py takes one name nobody has registered at each of two providers and
requires each to come back dangling on every pass.

Two rules make it reusable rather than a number:

1. The canary names the mechanism that did the work. "2 canaries still found dangling" is a count;
   "(github.io by differential, Heroku by fingerprint)" is a diagnosis. If the differential broke and
   the fingerprint carried both, the count would still read 2 and the record would not say so, which
   is the failure this guard exists to prevent one level down.
2. It refuses to stay quiet and it does not guess the cause. The failure line says "either the
   provider stopped serving its unregistered-name page, or the detector regressed - the record cannot
   tell you which, and bench/positive-detection.json is where to look". A guard that guesses the
   cause will be wrong eventually, and a guard that stays silent is worse than none.

Measured 2026-12-29: 2 canaries found, github.io by differential, Heroku by fingerprint, 5.6 seconds
for both. Pointed at a name that is not dangling it fails, so the canary can fail.

## D-21 - The positive set decays, and the re-take is a snapshot with a margin

The four-tool table on the page was measured on 2026-12-24 over 66 labels that were dangling then.
Re-checked on 2026-12-29 with bench/positive_retake.py, dangle reports 28 dangling, 6 candidates,
31 not_a_candidate and 1 unverifiable: 46 of the 66 no longer read the same way, and 22 that were
found dangling now read not_a_candidate because the provider answers differently. Squarespace, for
one, answers the unregistered name with an address instead of a CNAME, so there is no chain to
follow; elasticbeanstalk answers NXDOMAIN at the name itself.

So the labels decay, and the headline "37 of 66" is a snapshot of a set that has since decayed
rather than a rate the detector can be held to today. The re-take does not replace the four-tool
table: the baselines were measured with all four tools on the same names on the same day, and only
that whole comparison is comparable.

The re-take is also not exact to the host: two passes eighty seconds apart read 27 and 28 dangling.
The script records its passes and the range, and --repeat takes more than one, because a snapshot
with no margin is a number pretending to be exact.

Not measured: why 22 providers changed their answer in five days, beyond the two shapes named above.
That is provider behaviour, not this repository's, and the canaries in D-20 are what keep the
detector honest while the labels decay.

## D-22 - The scan block is stable where the labels decay

D-21 measured the labelled positives decaying by half in five days. The obvious next question is
whether the page's 852-row scan block has the same problem. Sampled 2026-12-29 with a fixed seed
(bench/verdict_drift.py, 20 rows per verdict, 81 drawn, 80 checked): 79 of 80 still read the verdict
they were given on 2026-12-28, and the one that moved went unverifiable -> dangling.

So the block holds and the labels did not, and the difference is what each set is: a labelled positive
is an unregistered name at a live provider, which a provider can take away by answering an address;
a corpus row is a real subdomain of a real company, which changes only when that company changes it.

The one row not checked is the withheld host: its row carries a placeholder instead of the name, and
the command line refuses the placeholder rather than resolving it, which is the disclosure rule
working rather than a gap in the measurement.

A sample is not the block. This says how much the block moved, not that every row is unchanged, and
the seed is fixed so the same hosts can be re-taken rather than re-drawn.

## D-23 - The undecided rows are mostly one cause, and it is TLS

The page states 84 unverifiable rows and nothing about why. Re-checked 2026-12-29
(bench/undecided_reasons.py): 79 are still undecided, and the reasons collapse to a few causes.

  48  TLS verification failed at the provider
  23  the provider answered with a bot challenge
   4  the provider did not answer in time
   3  the CNAME target does not exist, but nobody has measured whether a deleted resource returns
      its name to that state at that provider
   3  the host itself does not exist
   1  the provider's name has no address
   1  the provider resolved the name, so the resource exists
   1  the host gets the same page the provider serves for a name nobody registered

So more than half of the block's undecided rows are a certificate the tool would not verify. That is
deliberate and it stays: ignoring a TLS error to read a page is the same class of shortcut as
defeating a bot check, and this repository does neither. The consequence is stated rather than
hidden - those rows are undecided because the tool refused to look through a broken certificate, not
because the provider said nothing.

Not measured: whether a failed certificate at a provider is itself a signal that the name is
unclaimed. It might be, and treating it as one before measuring it would be exactly the kind of
unearned inference this repository's rules exist to stop.


## D-24 - A failed certificate can be read without reading through it

D-23 left one question open: whether a failed certificate at a provider is itself a signal that the
name is unclaimed. Measured 2026-12-29 (`bench/tls_presented.py`) over the same 84 rows, reading the
certificate the provider presents and trusting nothing in it:

   49  the certificate does not name the host
   25  the chain verifies in this pass, so the certificate is not what stops them
   10  the provider did not complete a handshake

Of the 49: 40 present `*.cloudvault.m-files.com` and 6 `*.testcloud.m-files.com` - the wildcard of the
deployment the chain ends at, M-Files Oy in the certificate's own organisation field - 2 present
`nytimes.com` and 1 `firebaseapp.com`. 46 of the 49 CNAME into azure-cloudapp.

So D-23's open question has a narrow answer. A provider that presents a wildcard for something other
than the name is not configured for that name, and that is consistent with the name having nothing
behind it. It is not proof the name can be claimed: what this measures is the absence of a bound
certificate, not the availability of the target. The verdict stays unverifiable and the tool still
will not read through the chain. The handshake is read; the page is not.

The wildcard rule nearly went wrong. With a leading dot in the suffix, `*.sbx.nytimes.com` looks like
it covers `www.asterix.sbx.nytimes.com` if the dot count is off by one, and the first pass counted 4
nytimes rows as named by a certificate that does not name them. The standard library's hostname check
disagreed with that pass and was right. `tests/test_tls_presented.py` pins the rule.

The 25 rows that verify in this pass are the other reason the causes are re-taken rather than assumed:
a TLS failure is not a stable property of a row, so the page says which pass it measured.

## D-25 - The rows that never reach a certificate are followed one step past the host

Ten of the 84 undecidable rows never reach a certificate: the connection fails before there is one.
D-23 counted that as "the provider did not answer", which is true and says nothing. Measured
2026-12-29 (`bench/unreached_targets.py`), one step past the host:

   3  the CNAME target does not resolve at all
   4  the target resolves and nothing answers on 443
   3  the target resolves and answers, so the failure is somewhere above it

The three groups are different facts. The first ends at nothing. The second ends at a machine that
is there and not serving: the four are Azure endpoints that still have an address while nothing
listens, which is what a stopped resource looks like and is not the same as a name nobody holds. The
third fails between the host and a target that answered, which is a routing or edge decision and not
a statement about the name.

None of them decides a verdict. A stopped machine and an unresolvable target are both consistent with
a name that has nothing behind it, and neither proves the name can be claimed. The rows stay
undecidable and the page says which of the three it is rather than calling all ten "did not answer".

## D-26 - A verdict taken from one lookup is the run's luck

D-25 followed the ten rows that never reach a certificate one step past the host and put three of
them in a group called "the target resolves and answers, so the failure is above it". That is true
and it hid the interesting part. Asked twenty times each (`bench/resolution_stability.py`):

   2  never give an address at all
   1  gives one 2 times out of 20

So the failure for those rows is at the name's own lookup, not at the target. And the one that
answers occasionally is the sharper fact: the run's verdict for that row was decided by whichever
lookup it happened to make, and a lookup that answers one time in ten is a verdict that depends on
the attempt.

Five lookups per name found no change across the 84 undecidable rows or across a seeded 84-row
control; twenty found it. That is why the record states the lookup count beside the numbers: a
stability check with a window too short reports stability, which is a false negative that looks like
a clean result.

The rows stay undecidable. The change that follows is in the tool rather than the page: before a DNS
failure is recorded as a verdict, ask again, and only record it when every attempt fails. That is
next, and until it lands the page says plainly that a single lookup decides these rows.

## D-27 - A negative answer has to survive a second resolver

D-26 measured that one undecidable row answered with an address 2 times in 20 and with nothing the
other 18, and that the run had asked once. The reason was in the resolver: `dns.query` returned the
first answering resolver's answer, so a single NXDOMAIN became a verdict, and the second resolver was
never asked. The module's own docstring already promised the opposite - "never turns 'the resolver
did not answer' into 'the name does not exist'" - and one resolver was enough to do exactly that.

The fix keeps what was right and changes what was not:

- an answer with records is returned at once, so an ordinary lookup still costs one request;
- a negative answer (NXDOMAIN, or an empty answer) is put to the next resolver before it is returned,
  and the record says `resolvers_asked` and, when more than one was asked, `agreeing_resolvers`;
- resolvers that disagree about whether the name exists produce `answered: False` with
  `status: DISAGREEMENT`. That is not an answer, so the row becomes undecidable rather than decided
  by whichever resolver happened to be asked first;
- a second resolver that has the record wins over a first that said the name was not there, and the
  disagreement is kept on the result.

Cost: one extra DoH request, only on a path that used to produce a verdict from one observation. The
HTTP request ceiling on the page is unchanged and its guard still passes.

Re-taken 2026-12-29T02:10Z over the same 84 rows: 84 checked, 80 still undecided, the same before and
after, with two rows shifting between causes in the undecided tail and no verdict moving. So this
landing does not change a number on the page, and the record now carries the pass it replaced
(`previous`) so the next re-take publishes a delta instead of only a total.

## D-28 - The resolver that flaps is the tool's own, and two resolvers agreeing is not enough

D-26 and D-27 measured resolution through the machine's resolver, and the page sentence that came out
of them said a verdict taken from one lookup is the run's luck. That sentence was right about the
risk and wrong about the path: the tool does not use the machine's resolver, it asks DNS over HTTPS.
Asked through the tool's own path (`bench/resolution_stability.py`, cache cleared between attempts):

   pass at 02:16Z   1 of the 84 undecidable rows gave a different status on a second attempt,
                    and 1 control row did
   pass at 02:23Z   0 of the 84 did, and 0 of the control
   one row, asked five times through DoH in the 02:23Z pass: 1 NXDOMAIN, 4 NOERROR

So the instability is in the resolver the tool uses, not only in the machine's, and it does not
reproduce on demand. Two passes of the same script over the same 84 rows disagree with each other
about how many rows disagree with themselves. That is why the page states the pass, the example row
and the count from the pass before it: the phenomenon is stable, the number is not.

D-27's change - a negative answer has to survive a second resolver - is right and it is not enough.
Two resolvers can both answer NXDOMAIN in one attempt and both answer NOERROR in the next, which is
exactly what the example row did. The change that follows is to put a negative that would decide a
verdict to a second attempt in time as well, and to keep both attempts in the evidence.

Not done in this pass: the attempt-level retry itself. Until it lands, the page says plainly that a
negative verdict rests on one attempt and that the count of rows that would have changed moves between
passes.

## D-29 - A negative that would decide a verdict gets a second attempt

D-28 left this open and named it: two DoH resolvers can both answer NXDOMAIN in one attempt and both
answer NOERROR in the next, so a verdict built on one attempt is the attempt's luck. The engine now
asks again before a negative decides anything.

    SECOND_ATTEMPT_DELAY = 1.0
    dns.query(..., fresh=True)      # past the cache, and does not write it

Only an answered, empty answer with the same status agrees with the first attempt. Records on the
second attempt contradict it; an attempt that did not answer, or whose resolvers disagreed, says
nothing either way, and "says nothing" is not "agrees". Both shapes of a negative are covered: an
NXDOMAIN, and the empty answer (NOERROR with no records) that CloudFront serves for a deleted
distribution. When the second attempt does not agree, the row becomes `unverifiable` with both
attempts in the evidence, rather than being decided by the first.

Re-taken 2026-12-29T02:30Z over the same 84 rows, against the 02:10Z pass that is kept in the record:
84 checked, 79 still undecided (was 80), and one row moved out of the undecidable set from "the
provider's name has no address" to "the provider resolved the name, so the resource exists". That is
the same instability D-28 measured, seen from the other side: a name that had no address a few
minutes earlier had one now.

Cost: one extra DoH pair and a one-second wait, only on a row whose answer is a negative that decides
a verdict. The HTTP request ceiling is unchanged.

The five existing engine tests that stub a chain and expect a negative to decide were given a second
attempt that stands, because they test the verdict logic given a confirmed answer;
tests/test_second_attempt.py covers what happens when the second attempt does not agree.

## D-30 - The HTTP layer's resolver is not the resolver the verdicts rest on

The engine decides by DNS over HTTPS and then fetches the page with urllib, which resolves through
the machine's own resolver. The two disagree, and the disagreement was invisible in the verdict: a
row whose name resolves over DoH and not on this machine came back as `no_http_answer`, which reads
as a host that did not answer.

Measured 2026-12-29 over the 84 undecidable rows, DoH against `getaddrinfo` on the same host:

   2 of 84   have addresses over DoH and none from the machine's resolver

Both are nytimes names that have flapped through this whole thread, which is the point: the flapping
is in resolution, and it was reaching a verdict through a path that was supposed to be about HTTP.

The change is narrow on purpose. When the fetch fails with a name-resolution error and the chain has
DoH addresses, the reason now says the name resolves over DoH and the machine's own resolver could
not answer for it, and both are kept in the evidence. When it fails with any other transport error,
the old wording stands. A host with no DoH address never reaches the fetch, so there is no case to
write for it: the empty answer decides the row first.

Not changed: the fetch still resolves through the machine. Giving urllib a DoH resolver means either
a custom opener with a patched socket layer or fetching by address with the name in SNI and Host,
and both are large enough to be their own decision. Until then the reason says which resolver failed,
which is the difference between a page nobody fetched and a host that said nothing.

## D-31 - The rows a negative decided, re-asked: 8 of 370 moved

D-29 changed what a negative answer means, so the rows a negative decided are the rows to re-ask.
`bench/negative_retake.py` re-runs the 370 rows whose committed verdict is not_a_candidate, dead_cname
or unverifiable, with the fetch on so the comparison is like for like, and publishes the delta:

   before   69 dead_cname, 217 not_a_candidate, 84 unverifiable
   after    69 dead_cname, 212 not_a_candidate, 85 unverifiable, 3 claimed, 1 dangling

Eight rows moved, in three groups:

- 4 to unverifiable, all with the reason D-30 added: the name resolves over DoH and the machine's own
  resolver could not answer, so the page was never fetched. Before this change those rows were decided
  as not_a_candidate on evidence that was about this machine, not about the host.
- 3 to claimed, because the provider resolved the name: the names exist now and did not when the scan
  was taken. That is the internet moving, not the tool.
- 1 to dangling: partnerships.uniplaces.com, on the unbounce fingerprint, 404 with the marker
  "The requested URL was not found on this server." and the measured channel agreeing that a name
  nobody registered at that provider serves the same page and status.

That last one is not published and its name is not on the page. D-14 says withhold until the owner is
told, and there is a second reason to be careful: the marker it matched is also a generic Apache 404
line, so a human has to look at the page before this is called a finding. It is in the record, it is
reported to main, and the page keeps the count it can defend.

The counts above are over the re-asked subset, not the whole scan, and the record says so.

## D-32 - The header drew numbers nothing checked, and one of them was wrong

The README header said "66 of 66 PROVIDER FINGERPRINTS MATCHED" while `results/figures.json` said
65 of 66 with 1 unprobeable. Found 2026-12-29 by main, on the first thing a reader sees. The cause was
in the generator, not the picture: `bench/render_docs.py` wrote the alt text with a typed 6 and a
typed date, and the SVG carried the numbers typed into it by hand. A number typed twice is a number
with no owner, and these two had drifted from the record in different ways.

What changed:

- the SVG's first card reads 65 of 66, with "1 UNPROBEABLE, 0 DRIFTED" under it, both figures that
  exist in `results/figures.json`; the "RE-PROBED 27 DEC" line is gone because no record carries that
  date;
- the third card drew "6 PROVIDERS CANNOT BE DECIDED", which no figure backed and which the measurement
  does not support: the providers the measured channel cannot decide number 21, and the 6 was a number
  somebody typed. It now draws "1 CONFIRMED DANGLING / WITHHELD UNTIL THE OWNER IS TOLD", which is the
  `Dangling` figure and the withholding rule;
- the alt text is generated from the same records (matched, entries, noise hosts, dangling), so it
  cannot say a number the picture does not draw;
- `scripts/check_header_svg.py` reads the picture the way a reader does - the big number in each card,
  the label under it, the line under that - resolves each drawn number to a figure by its label, and
  fails on a drawn number with no mapping and on an alt text that disagrees with the picture. Proved
  by breaking the SVG back to "66 of 66" and watching it fail.

The lesson is the one this repository keeps relearning: a guard on the page is not a guard on the
picture of the page, and a number in two places is a number that will disagree in one of them.

## D-33 - A match at a provider whose page is ambiguous is not a finding

The re-take in D-31 promoted partnerships.uniplaces.com to dangling. The fingerprint table had already
answered the question and answered it correctly: its class for unbounce is "ambiguous", with the reason
"only a generic not-found page matched; a live site with a missing page looks the same". The measured
channel then overrode it.

Measured 2026-12-29, the evidence that settles it:

    partnerships.uniplaces.com                              404  sha cd8b79123a84  Server: cloudflare
    6de348d4903240ed9ead8b5104605653.unbouncepages.com      404  sha cd8b79123a84  Server: cloudflare
    <random 24-char label>.unbouncepages.com                404  sha cd8b79123a84  Server: cloudflare

Byte-identical, from the same two addresses. The 404 is what that edge serves for any name it does not
serve, so the differential carries no information about this name, and the marker the fingerprint
matched ("The requested URL was not found on this server.") is a generic line. The apex answers a
Cloudflare challenge page, which is a third different response.

The rule now: when the measured channel matches at a provider whose class is "ambiguous", the verdict
stays candidate and the reason says why. The table's warning outranks a match that cannot tell the two
cases apart. It is the same shape as the zone-root case - a differential that matches by construction -
and it is worth stating separately because the zone-root case is about where the name sits and this one
is about what the provider's page can distinguish.

The row is not a finding, nothing about it is published, and the fingerprint for unbounce needs a
stronger marker before anything at that provider can be called dangling on a page comparison alone.
tests/test_ambiguous_no_promotion.py pins the rule.

## D-34 - A third of the fingerprint table is inconclusive, and the facts page says so

Main asked for the count the header's third card was pretending to: how many of the 66 fingerprint
entries the measured channel cannot decide. It is 21 - 16 zones that answer a name nobody registered
with nothing at all, and 5 that answer any name at DNS, so a name that resolves there says nothing.

The count was derivable from two records that already existed (`refusal-census.json` and
`name-level-signal.json`) and nothing counted it: the facts page named the providers one by one and a
reader had to count the list. `bench/fingerprint_decidable.py` writes the record, `results/figures.json`
carries the figure, and the facts page states it:

    "21 of the 66 entries cannot be decided by the measured channel: 16 are zones that answer a name
     nobody registered with nothing at all, and 5 answer any name at DNS, so a name that resolves
     there says nothing."

It sits on facts.html and not on the header, on main's ruling: the header sells, the facts page admits.
`tests/test_fingerprint_decidable.py` holds the record's count to the list the page actually names, so
the number cannot describe a list nobody is reading.

## D-35 - Pinning the fetch works, and it would not change these rows

D-30 left an open decision: hand urllib a DoH resolver, or fetch by address with the name in SNI and
Host. D-31 found 4 rows reading unverifiable because the machine's resolver could not answer for them,
which made the question worth settling with a measurement rather than a rewrite.

`bench/fetch_via_doh.py` builds the mechanism outside the tool: resolve with dangle's own DNS over
HTTPS, connect to the address it gave, keep the name in SNI and in the Host header, so the certificate
is still checked against the name. Run against those 4 rows:

   reached 0 of 4

Each of them failed for a reason that has nothing to do with the machine's resolver: a certificate that
does not name the host, or no address at all when DoH was asked. The split moves between passes - 3
certificate failures and 1 no address in one pass, 1 and 3 in the next, and a second ask a moment later
moved two rows again - which is D-28's instability seen a third time.

So the answer to D-30's question is: the mechanism works, and it is not needed for these rows, because
there is no page behind the names to fetch. Their verdict stays unverifiable, and now with a measured
reason rather than an assumption about which resolver failed. Wiring the pinned fetch into the tool is
still worth doing for a row that DoH resolves and whose certificate names it - it has not appeared in
the corpus yet, and building it into the fetch path on the strength of no case would be a change with
no measurement behind it.

## D-36 - Unbounce has no stronger marker, and the entry says so now

D-33 stopped the measured channel promoting a match at an ambiguous provider. The other half of main's
instruction was to give unbounce a stronger marker, or to say plainly that none exists.

None exists, and the measurement says why. A page comparison at unbouncepages.com compares bytes, and
the bytes are the same for every name that edge does not serve: the host, its CNAME target and a random
24-character label all return 404 with the same body (sha cd8b79123a84) from the same Cloudflare
addresses. There is nothing in the response that distinguishes "the page was deleted" from "this name
is not one of ours". The entry already carried `claimable: false` with a claim note saying the matched
line is Apache's default not-found page; it now also carries `page_cannot_decide: true` and the
measurement, so the next reader finds the reason next to the rule instead of in a decision log.

A row at this provider stays a candidate. That is the honest verdict when the evidence cannot separate
the two cases, and it is what the engine now does (D-33).

## D-37 - Two shared guards, and the one that is not wired yet

soc-suite sent three guards that its lanes lost commits to. Two are in and green; the third is
deliberately not in the runner yet.

- `scripts/check_staged.py`, called by `scripts/land.py` with the exact list of files it is about to
  commit, after `git add -A` and before the commit. It compares `git hash-object` against HEAD's blob
  per file, so a same-size edit or a restored file with an older mtime cannot slip past git's stat
  cache. Proved on this repository: asked about README.md, which is byte-identical to HEAD after a
  re-render, it says exactly that instead of "staged".
- `scripts/check_svg_claims.py` plus `docs/svg-claims.json`, which names the five figures the README
  header draws. It reads the numbers out of the SVG text nodes, resolves each claim to a figure, and
  fails on a drawn number no claim names. It reports 10 numbers checked across the two SVGs, 0 stale,
  0 unowned, 0 unclaimed. It replaces nothing: `scripts/check_header_svg.py` stays, because it checks
  one thing the shared guard does not - that the README's alt text says the same numbers the picture
  draws - and that is where the typed 6 was hiding.
- `scripts/check_readme_numbers.py` is NOT in the runner yet. It reads markdown tables whose header
  says "read from" or "source", and this README has no such table: its numbers are guarded against
  `bench/metrics.json` by `check_page.py` and `check_metrics.py`, in the page rather than in the
  README. Run against this repository it says EXAMINED NOTHING, which by its own rule is not a pass.
  The fix is a generated "what each number is read from" table in the README, from the same sources
  `metrics.json` already carries. That is the next landing, not a reworded sentence.

## D-38 - Three shared guards, installed with their defects named

soc-suite sent three guards, then re-issued two of them with fixes, and one of the re-issues was still
broken. What is in the repository now, and what each one actually does here:

- `scripts/check_staged.py` (their fixed copy, sha256 10460fa2...) is called by `scripts/land.py` with
  the exact list of files after `git add -A`, and by `.githooks/pre-commit` with `--intends-all`.
  Proven both ways in a scratch clone: an unstaged edit gives `STAGING: README.md differs from HEAD but
  is not staged`, the commit is refused and HEAD does not move; a good commit prints `3 file(s)
  intended, each staged with a different blob than HEAD`.
- The first re-issue they sent still had `git diff --name-only`, which is empty once everything is
  staged: run in a clone, it printed "no files named as intended" and let a commit through. I patched
  that copy before their fixed one arrived, and the fixed one is what is installed.
- `scripts/check_svg_claims.py` (sha256 054493a4...) plus `docs/svg-claims.json`, now claiming each
  figure with the label it is drawn under. Proof it refuses, run against a scratch repo with the
  header's number changed to 66 of 66: `WRONG LABEL ... '65/66' is drawn, but not with 'PROVIDER
  FINGERPRINTS MATCHED'`, `UNCLAIMED ... draws '66' ... and no claim accounts for it`, exit 1. Against
  this repository: 10 numbers checked, 0 stale, 0 unowned, 0 unclaimed, 0 mislabelled, exit 0.
- `scripts/check_readme_row_numbers.py` (their rename) reads the README's new "What each number is read
  from" table: 14 rows with a named source, 11 numbers checked, 0 problems.

Two things about this environment that change how the guards are used:

- `git config --get core.hooksPath` answers `/dev/null` from `GIT_CONFIG_PARAMETERS`, which this
  sandbox sets, so a repo-local `git config core.hooksPath .githooks` reads back correctly and the
  effective value stays `/dev/null`: hooks do not run. The proof above used `env -u
  GIT_CONFIG_PARAMETERS`. That is why `land.py` runs the staging check by hand with the explicit file
  list rather than relying on the hook.
- `check_staged.py` cannot run in the sweep: it compares the working tree against the index, so it is
  red by design on any tree with an unstaged change. It is named in `scripts/check_all.json` under
  `exempt_guards` with that reason, and the runner prints `skip` rather than `ok`, so nobody reads it
  as coverage.

`scripts/check_header_svg.py` stays beside the shared SVG guard, on main's ruling: the shared one sweeps
every SVG for an unowned number and binds a number to its label; mine checks the README alt text, which
neither the shared guard nor any page guard reads, and which is where a typed 6 was hiding.

## D-39 - The probe's vantage is part of the measurement

The nightly's only failing job is the one that re-probes all 66 fingerprints, and it has failed every
time it ran. The 28 Dec log says why: `66 entries: 61 match, 5 drifted`, and the five are zendesk
(301 where 403 was expected), agilecrm (302), wordpress (302), strikingly (301) and thinkific (403
where 404 was expected).

Probed from this machine, the same five answer differently again: 4 match the fingerprint and 1
(zendesk) cannot be probed at all. So what differs is where the probe stands. Four of them are
Cloudflare-fronted providers that answer a datacenter address with a redirect or a challenge and a
residential probe with the page the fingerprint describes.

That makes the nightly's red a measurement of the tool's blind spot rather than a provider changing its
mind, and it belongs on the page: a verdict that flips on the prober's IP is a verdict a reader would
act on. `bench/vantage_probe.py` records both answers per entry - the runner's from the run's own log
lines, this machine's taken now - and the facts page states the count with the reason.

The limit is stated in the record and not hidden: only the five the runner flagged are compared, because
the runner's other 61 matched there and this machine's record matches here; nothing here proves the
other 61 would not differ under a third vantage. What is measured is the five, and the page says "5 of
the 66 entries answered differently on the nightly's runner than they do from here", not "5 of 66 differ
by vantage in general".

Not done: the nightly still exits non-zero on this. Main's instruction is not to widen the exit
condition, and I have not: the honest end state is a job that reports the vantage count as a number
beside the drift count, and that change needs the workflow to call this record, which is the next
landing.

## D-40 - The nightly's red says which drifts are its own blind spot

D-39 made the vantage difference a result. This puts it where the red light is: a step after the
verification, with `if: always()`, that reads tonight's record and the vantage record and prints

    N drifted from this vantage; M of them are entries that answer differently by vantage
    (id, id, ...); K unclassified

The job still exits non-zero on a drift. The exit condition is untouched, which is the point: what
changes is that the failure now names which of its drifts are the tool's blind spot and which need a
person. `bench/vantage_annotate.py` does the reading and has three tests, including the case of a
missing record, which prints why it cannot annotate rather than failing the job a second time for the
same reason.

Not yet exercised: the step has not run, because no scheduled run has fired since it landed. The first
one that does is the proof, and until then it is a step with tests and no live run behind it.

## D-41 - check_staged v4, and the mode that made the hook a no-op

Four revisions of the shared staging check arrived in one morning, each fixing a defect found in a real
repository. What is installed is v4 (sha256 ece77e72...), and both of its new cases are proved here:

- a staged deletion passes: in a scratch clone, `git rm bench/data/page-weight.json` then a commit with
  the hook on lands, and the pass line names the deletion. v3 refused every commit that deleted a file.
- a mode-only change that is not staged is refused by name: `STAGING: docs/img/dangle-header.svg changed
  mode only (100644 -> 100755) and that mode is not staged`. v3 compared hashes only and would have
  passed it.

That second case is not academic here. `.githooks/pre-commit` was mode 100644 in this repository's index
until a minute ago: `chmod +x` followed by `git add` did not change it, because git's stat cache called
the file unchanged - the very trap the check exists for. It took
`git update-index --chmod=+x .githooks/pre-commit` to make the index carry 100755, which
`git ls-files -s` now shows. A hook that is not executable in the index is a hook that never runs in a
fresh clone, and this repository had one.

---

## D-42 - A self-test that mutates a tracked file is removed, not made atomic

**Decision.** The gate's self-test breaks a number and requires a page guard to reject it. It takes the
`--page` route, which points a guard at a broken copy in a temporary directory. When no guard took
`--page` it used to fall back to breaking the real `docs/index.html` for one run and restoring it, and
then to scrambling a real record. Both fallbacks are gone; with no `--page` guard the self-test refuses
and names the fix.

**Alternatives.** Make the mutation atomic - write the broken page to a temporary file beside it and
`os.replace` it, so a kill cannot leave a prefix. That is what the atomic writers do everywhere else in
this repository, and it was the first thing tried here.

**Why not that.** An atomic write makes the broken page a *complete* file. A kill between the break and
the restore then leaves the repository holding a whole page that is wrong, which every later run reads
and nothing marks as broken. A prefix is obviously broken and a reader sees it; a complete page carrying
a mutation is not, so atomicity removes the visible failure and keeps the invisible one. The window that
matters is not "half a file", it is "a tracked file changed by a test".

**Cost.** The self-test can no longer prove anything in a repository where no page guard accepts
`--page`; it fails there instead of quietly mutating. Five guards here take `--page`, so the route
exists, and the branch was unreachable in this repository - removing it costs nothing today and stops
the next repository that shares this file inheriting the trap.

---

## D-43 - A page that should do something on load: ask which elements carry the class, not which script runs

**Decision.** When a served page declares an entrance reveal, the check is not "is there a script" but
"does any element carry the class the CSS and the script are about". The method is to split every class
attribute on every page into tokens and ask which tokens actually occur - not to search the markup for a
name.

**Alternatives.** Read the script and look for a bail; grep the page for the class name. Both were the
method of first resort on 2026-12-30 and both would have missed this case.

**Why.** Three causes now known for the same symptom - a measurement row that reads PRESENT with 0
elements carrying a computed delay. Two other repositories found a script bailing on markup
(`if (h1.innerHTML.indexOf('<') < 0)`, never true for a heading carrying `<em>`), and a safety net adding
`transition:none !important` 600ms after load, which computes every declared delay to zero. This
repository had the second and a third: `.mo` and `.mo-w` declared with opacity and transform
transitions, a `.mo-w.in` state, and a timer adding `mo-done` at 600ms - and no element on any of the
seven pages carrying either class. `mo` and `mo-w` appear in none of them; the token that a prefix
search matches is `.mono`, the monospace class, which is why a grep would have stopped on a false hit and
reported the mechanism as present.

**Cost.** The dead reveal and its net were removed rather than implemented, which leaves the page with no
entrance animation. A real reveal is a separate change and needs a visual check at 1440 and 390 that this
one did not do and does not claim; until someone has looked at both widths, the item stays open.

---

## D-44 - A fixture that leans on the clock is a fixture that fails on a faster machine

**Decision.** When a test depends on one file being newer than another, it sets that ordering itself -
`os.utime(path, (now + 60, now + 60))` - instead of writing the file and hoping the next event lands in
a later second.

**Alternatives.** Write the file in `setUp` and let the assertion run "immediately after", which is what
this repository did.

**Why.** On 2026-12-30 `test_a_commit_carrying_the_wrong_identity_is_refused_before_the_push` failed on
ubuntu-22.04 / python 3.9 and passed on the other six runners. The landing refused earlier than the test
expected - "the message file has not been modified since the last commit" - because the fixture wrote its
message file in `setUp` and the fake commit time was read microseconds later, so on a fast runner both
landed in the same second. Six of seven runners passing is exactly how that hides: the failure reads as
an intermittent runner problem rather than as a test that measures the machine's speed. A test that
passes because the runner is slow will fail on a faster one, and the fix is to make the ordering true by
construction rather than by timing.

**Cost.** One extra line per timing-dependent fixture, and the fixture no longer exercises "a message
written in the same second as the last commit" - which is a real case land refuses. That case is covered
by the test that asserts the refusal message itself, not by leaning on the clock here.

**Also recorded.** A self-test that prints a guard's refusal for an expected failure prints it quoted as
data (`%r`), never as a bare line beginning `FAIL`. On 2026-12-30 the expected refusal
"FAIL figures: 'Hostnames enumerated' publishes 15,275" was read as a live page fault by someone
reading the run - the second time that confusion has been recorded, and the reason the line is now a
repr rather than a sentence.

---

## D-45 - The reliable repair for a same-size edit is the index entry, not a touch

**Decision.** When a tracked file has been edited to the same size and git reports the tree clean, the
repair is `git update-index --cacheinfo 100644,$(git hash-object -w FILE),FILE`: write the new blob and
point the index at it, with no stat cache in the path.

**Alternatives.** `git add`, `git update-index --refresh`, `git update-index --really-refresh`, and
`touch FILE && git add FILE`. All four were tried on 2026-12-31 against a one-character change to
`NO_CASE_MAX` - 25 to 24, same byte count - and the first three left the index unchanged;
`check_worktree_matches_index` refused the landing both times with the file named.

**Why.** git decides a file is unchanged from its size and timestamps. A same-size edit leaves the size
identical, so everything rests on the timestamps, and a touch that lands in the same second as the write
does not move them far enough to matter. `--cacheinfo` does not consult the stat cache at all, so there
is no timestamp to race, and the guard then sees the index holding the bytes the worktree holds.

**Cost.** It is a longer command to remember, and it writes a blob even when the file was genuinely
unchanged - harmless, but it means the command should name the file deliberately rather than a glob.
The touch is still the one that usually works; this is the one that always does.

**Follow-up, 2026-12-31.** The repair above is now a script, `scripts/stage.py`, because a repair that
lives in a decision record is a repair somebody has to remember: it was documented and still cost two
landings the same night. It writes the blob and points the index at it, prints both hashes whenever a
change kept the file's size - at that size a success and a no-op are indistinguishable - and
`scripts/land.py` stages every file through it after `git add -A`. Its self-test proves the staging and
the reporting; it deliberately does not claim to reproduce the skip, because whether plain `git add`
catches a same-size edit depends on ctime and on git's racily-clean rule, so a case that asserted the
skip would be a case that passes on some machines and not others.

## D-46 - A landing asks whether it can push before it runs a single guard

**Decision.** `scripts/land.py` runs `git push --dry-run origin main` before the sweep. If that fails it
prints git's own words and exits, having staged nothing, committed nothing and run nothing. When a deploy
token is available (`DANGLE_GIT_TOKEN_FILE`, defaulting to this box's vault entry) the probe and the real
push carry a one-shot `credential.helper` that reads the token from the file, so the token never appears in
an argument line and nothing is written into a config file.

**Why.** Measured 2026-12-31: a landing ran all 42 guards, committed, and only then met
`could not read Username for 'https://github.com'`. There is no credential helper, no ssh key and no stored
credential in this environment, so `git push` could not authenticate at all - and the commit sat on disk
and nowhere else, which is the state the landing script exists to prevent. The fault had never fired
because earlier pushes had been made by hand with the token supplied on the command line.

**The probe is a write probe.** The first version used `git ls-remote`, which passed with the token
deliberately misdirected: reading a public repository's refs needs no credential, so a read answers a
different question than a landing has. `git push --dry-run` performs the operation that needs the
credential with the update suppressed. After the real push, `ls-remote` still decides whether the sha
landed, because an exit status is a status line and the remote's ref is the blob.

**The lock records the kernel's start time.** `scripts/check_all.py` now writes its own start time from
`/proc/self/stat` field 22 into the gate lock and compares it before treating a recorded pid as the holder,
alongside the existing zombie check. A pid alone answers only "does this process exist"; a zombie answers
`kill(0)` forever, and a reused pid is a different process wearing the holder's number. Both look alive.

## D-47 - One sweep record keyed to the tree, and a landing that refuses a record about another tree

**Decision.** `scripts/check_all.py` writes one record - `{"tree": <key>, "green": [...], "complete":
<bool>}` - and `scripts/land.py` refuses to stage anything unless that record is complete and was measured
on the tree it is about to commit, naming the recorded key and the current one when they differ.
`complete` is set when the guard loop reaches its end, before the suite phase, because a failure in the
suite is a red gate and not an unfinished sweep.

**Why one record and not one per shard.** A shard design was proposed: `sweep.py --shard N --of 4`, a
result file per shard, the gate checking that the slices cover the guard set for one commit and one tree.
The union check is the right idea and is kept. The per-shard files are not: the sweep already writes one
record keyed to the tree, and a second record of the same facts is a second way for the two to disagree,
with the disagreement found by a person, later, about a commit that already exists. Worse, the event that
invalidates a shard's result - the index changing - is the event the landing itself causes when it stages,
so the shards would be voided by the act they were meant to make safe.

**What the third question catches.** The tree key covers HEAD, `git status --porcelain` and `git diff
HEAD`. Regeneration runs after the sweep and can rewrite a page; a file can be edited by hand between the
sweep and the commit. Every verdict then belongs to a tree that no longer exists, and every one of them is
green. That is the fault the check exists for, and `tests/test_sweep_union.py` proves it refuses in each of
the three shapes: no record, an unreadable one, a cut batch, and a record about another tree.

**A landing that runs out of window exits 75.** `land.py` hands back after a 70-second sweep budget rather
than looping until its caller's ceiling kills it, and says that nothing was staged, committed or pushed.
A resumable exit is what makes a nine-attempt landing recoverable instead of corrupt.

## D-48 - Open: the runner record is both generated and committed

**The friction, named so it is not rediscovered.** `bench/results/runner.json` records the test count, the
guard count and the floor. The gate rewrites it when the suite grows and then fails, correctly, until the
rewritten record is committed - so adding a single test costs a whole extra landing attempt, and on
2026-12-31 it cost one outright.

**Not decided here.** Either the record belongs in the commit (and the gate should rewrite and continue in
the same run) or it is generated at build time and not tracked (and then nothing can cite it without
regenerating it first). The second is cleaner and changes what the README rows are allowed to cite, so it
is a decision for a lane with time to move every citation with it, not a patch made while landing.


## D-49 - A programmatic edit asserts that its replacement matched

**Measured 2026-12-31, in this repository, by the lane that then spent two runs misreading its own output.**
The sweep's tree key was resetting on every landing attempt, so the key was split into three hashed parts -
HEAD, the content diff, the untracked names - and the record was to carry them so a reset could name the
component that moved. Three string replacements made the change. Two of them asserted that the text they
replaced was present. The third, the one that made `save_state` write the parts, did not, and it silently
did nothing: the record kept writing only the key, the diagnostic printed three question marks, and those
question marks were read as "the old record predates the parts" for two runs.

**The rule.** A patch, a `sed`, or a `str.replace` that finds nothing is a no-op that reports success. Every
programmatic edit asserts that its replacement matched, in the same statement that makes it, so a change
that did not apply fails where it was made instead of in the reading of a result three steps later. When one
of a set of edits has the assert, the others are luck until they have it too.

**Why it matters more than the bug.** A broken diagnostic is worse than no diagnostic: it does not fail, it
answers, and it answers in the voice of the thing that was built to be certain. The same shape as a guard
that examines nothing and prints green, arriving through the tool instead of through the check.

## D-50 - A budget larger than the work gets spent on the wrong work

**Measured 2026-12-31, over five consecutive landings.** `land.py --budget-seconds` bounds how long it may
spend sweeping before it hands back with exit 75 and asks to be run again. When the sweep record was
already complete - every guard green for this tree, cached - a budget of 45 seconds spent the whole command
window re-walking the cached state and was killed before it reached staging, the checks or the push. Five
runs at the 105-second ceiling, each one making the same progress and stopping in the same place. With
`--budget-seconds 5` the same landing committed and pushed in 70 seconds.

The rule is not "use a small number". It is that the budget must match the work it bounds: a cap shorter
than the thing it times measures the cap, and a cap longer than the thing it times is spent somewhere the
caller did not intend. A caller that knows its sweep is complete is asking a different question than one
starting cold, and should say so with the number.

---

## D-51 - A page whose content is one table is not improved by twelve tracks

**Decision.** The design standard's twelve-column grid applies to the landing page and to the console,
where it aligns two things a reader compares - the claim against the verdict panel, the verdict against
the terminal. It does not apply to `facts.html`, and that page keeps no grid.

**Alternatives.** Add twelve tracks to every served page so the item scores everywhere. That is the
tempting shape when a standard is scored by a count: the number moves, and nothing else does.

**Why this one.** The grid earns its place by aligning what a reader compares. On `facts.html` the
content is a single figures table that already runs the full width of the page; there is no second thing
beside it, so twelve tracks would either leave empty ones or change nothing. A page that paints an empty
column is worse than a page that does not claim a grid, which is the same fault as the console reserving
four tracks for a verdict panel that does not exist until a check runs.

**Measured 2026-01-02, on the built page, in headless Chrome at 1440 and 390, computed styles.** Landing
page 12 tracks at 1440 collapsing to 1 at 390; console 0 grid containers before this decision and 12
after, with the terminal taking all twelve at rest and the verdict's four only when a verdict exists;
`facts.html` 0 grid containers, one table, no pair of elements a reader compares side by side. A
measurement that produces no change is a result: the next reader should be able to tell "not measured"
from "measured, and it should not change", and this entry is where that difference is recorded.
