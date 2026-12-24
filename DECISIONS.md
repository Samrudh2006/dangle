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
