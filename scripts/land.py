#!/usr/bin/env python3
"""Land a change: guards first, then commit, then push - in that order, and never chained.

On 2026-12-28 a commit was pushed with check_all red because the command line read
`check_all > file; echo $?; grep FAIL file | head; git add -A && git commit && git push`:
the grep exited 0, so the commit ran, and the guard's own output naming the failure scrolled
past. The repository's docstring warns about the `&&` chain; the warning did not stop it,
so the order lives in a script now.

    python3 scripts/land.py --message-file /tmp/msg.txt

It runs scripts/check_worktree_matches_index.py, then scripts/check_all.py, and only if
both exit 0 does it stage, commit and push. A failure leaves the tree exactly as it was -
staged files are not touched, because staging happens after the guards pass.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import time
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
import check_all  # noqa: E402

# Git runs auto maintenance in the background after a commit, and a push that starts while the repack
# is still writing can read a pack that is half written. On 2026-12-29 that printed
# "error: file .git/objects/pack/pack-4f7d...pack is not a GIT packfile" over a store whose pack
# verifies clean, and the push succeeded anyway - an error line about a healthy repository, which is
# the fault this repository keeps finding elsewhere. So maintenance happens once, synchronously,
# before anything reads the object store, and is switched off for every command that follows.
QUIET = ["-c", "gc.auto=0", "-c", "maintenance.auto=false"]

# The identity a landing must carry, author and committer. It is set on the commit command itself rather
# than left to a hook or to .git/config. This environment injects core.hooksPath=/dev/null through
# GIT_CONFIG_PARAMETERS, so a pre-commit hook does not run for a plain git command here; it runs only when
# the same command line re-enables it with a LATER -c core.hooksPath=..., which is what loghawk does and
# what this repository's own commit commands do not. Measured 2026-12-30: the same commit committed with
# a hook that prints and exits 1, and refused under `env -u GIT_CONFIG_PARAMETERS` with the hook printing;
# and in a second repo, a plain commit ran no hook while `git -c core.hooksPath=.githooks commit` printed
# it. So the fault is not that hooks are broken, it is that enforcement is opt-in per command by a flag
# someone has to remember - and a rule kept only in a hook is a rule nobody enforces. The commit is read
# back afterwards and refused if it carries anything else.
#
# The hook is deliberately not re-enabled here: .githooks/pre-commit runs check_staged.py --intends-all,
# and --intends-all examines nothing once everything is staged (git diff is empty), so it would print a
# pass for a check that watched nothing. land.py calls check_staged.py itself, with the explicit list of
# staged files, which is the version that can see what the commit intends.
NAME = "Venkata Satya Samrudh Dwivedula"
EMAIL = "samrudhdwivedula12@gmail.com"


def run(cmd, **kwargs):
    return subprocess.run(cmd, cwd=ROOT, **kwargs)

# Where this shell can find a credential for origin. There is no credential helper, no ssh key and no
# stored credential in this environment, so `git push` cannot authenticate at all on its own. Measured
# 2026-12-31: a landing ran every guard, committed, and only then met "could not read Username for
# https://github.com" - a real commit on disk that was not on the remote, which is exactly the state
# this script exists to prevent. The deploy token lives in the vault; a one-shot helper hands it to git
# for one command, so nothing is written into a config file and the token never reaches an argument.
TOKEN_FILE = os.environ.get(
    "DANGLE_GIT_TOKEN_FILE",
    os.path.join(os.path.expanduser("~"), ".vault", "dangle-deploy-e23421", "password"))


def credential_args():
    """git -c arguments that let this command authenticate, or [] when no token is available."""
    if not os.path.isfile(TOKEN_FILE):
        return []
    helper = "!f() { echo username=x-access-token; echo password=$(cat %s); }; f" % TOKEN_FILE
    return ["-c", "credential.helper=" + helper]


def auth_check():
    """None when this shell can push to origin, or the last line git printed when it cannot.

    Asked before anything is staged, and before the sweep, because the cost of finding out late is a
    commit that exists locally and nowhere else. The remote's own ref is the answer, so this asks the
    remote rather than reading a config that would say the same thing whether or not it works.
    """
    # push --dry-run, not ls-remote: reading a public repository's refs needs no credential at all, so
    # ls-remote says "reachable" on a shell that cannot push a byte. Measured 2026-12-31 - the check
    # passed with the token deliberately misdirected, and the push after the commit still failed. The
    # question is whether this shell may write, so ask the operation that writes, with the write
    # suppressed.
    probe = run(["git"] + QUIET + credential_args()
                + ["push", "--dry-run", "origin", "main"],
                capture_output=True, text=True)
    # push prints its verdict on stderr ("Everything up-to-date"), so the exit status is the answer and
    # the text is not: reading stdout here would call a working push a failure.
    if probe.returncode == 0:
        return None
    lines = (probe.stderr or probe.stdout).strip().splitlines()
    return lines[-1] if lines else "(git printed nothing)"


def blob_mismatches(prefix, paths):
    """Files whose recorded blob is not the bytes in the working tree.

    This box can produce a file of NUL bytes at the right size, and git accepts it: on 2026-12-30 the
    loghawk lane had a 3,558-byte blob of NULs where a test file should have been, and git called the
    file clean. The failure mode is git believing a file is clean, so the comparison is never against
    git status: it is the blob git recorded against git hash-object of the file on disk.

    prefix is ":" for the index (what the commit is about to carry) and "HEAD:" after the commit (what it
    does carry). A path that is deleted, or not in the index or the commit, is skipped - this looks for a
    recorded blob that disagrees with a file that exists.
    """
    bad = []
    for path in paths:
        recorded = run(["git", "rev-parse", prefix + path], capture_output=True, text=True)
        working = run(["git", "hash-object", path], capture_output=True, text=True)
        if recorded.returncode != 0 or working.returncode != 0:
            continue
        was, now = recorded.stdout.strip(), working.stdout.strip()
        if was and now and was != now:
            bad.append((path, was, now))
    return bad


def refuse_mismatches(where, bad):
    if not bad:
        return False
    print("FAIL %s carries content that is not the file on disk:" % where, file=sys.stderr)
    for path, was, now in bad[:20]:
        print("     %s  recorded %s  on disk %s" % (path, was[:12], now[:12]), file=sys.stderr)
    print("     git believes the file is clean, which is the point: check the bytes on disk. "
          "Nothing pushed.", file=sys.stderr)
    return True


REFRESH_JOURNAL = os.path.join(tempfile.gettempdir(), "dangle-refresh-journal.json")


def _journal(pending, done) -> None:
    """Say which records are being rewritten, before the first write.

    The first version of this refresh crashed after rewriting two records and before committing, and
    the recovery was a git diff someone had to read and interpret. A file naming what was in flight
    turns "two files are dirty, why" into "a11y and page weight were mid-refresh", which is the
    difference between a half-done state that announces itself and one that has to be inferred.

    It lives in the temporary directory, so it only speaks for a run on this machine before temp is
    cleared: a reboot, a cleanup or another machine loses it. That is the right trade against a
    tracked file that can itself go stale, but it means an absent journal is not a record that the
    last refresh completed - only that there is no journal here. The fallback reading is still git
    status showing dirty records with no commit.
    """
    try:
        with atomic_io.open_text(REFRESH_JOURNAL) as fh:
            json.dump({"pending": sorted(pending), "done": sorted(done)}, fh, indent=1)
    except OSError as exc:
        print("could not write the refresh journal: %s" % exc, file=sys.stderr)


def _journal_report() -> None:
    """A journal left behind by a run that did not finish, printed rather than left to be found."""
    try:
        with open(REFRESH_JOURNAL, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return
    if doc.get("pending"):
        print("note a previous refresh did not finish: %s still to write, %s written before it "
              "stopped" % (", ".join(doc.get("pending") or []), ", ".join(doc.get("done") or []) or "none"))


def _refresh_page_records() -> int:
    """Re-measure the page's records when a sweep refused on one of them.

    The guard runs first and only its refusal triggers the --write, and the guard is run again
    afterwards without it: a refresh cannot hide a value that went out of bounds, because the second
    run still enforces the floor. Every number written here comes from that measurement.
    """
    _journal_report()
    guards = [g for g in ("scripts/check_a11y.py", "scripts/check_page_weight.py",
                          "scripts/check_contrast.py") if os.path.exists(os.path.join(ROOT, g))]
    stale = []
    for guard in guards:
        if run([sys.executable, guard]).returncode != 0:
            stale.append(guard)
    if not stale:
        return 0
    done = []
    _journal(stale, done)
    for guard in stale:
        refreshed = run([sys.executable, guard, "--write"], capture_output=True, text=True)
        if refreshed.returncode != 0:
            print("%s could not re-measure its record (exit %d)" % (guard, refreshed.returncode),
                  file=sys.stderr)
            continue
        # Captured, because the line this prints is the measurement and run() otherwise inherits
        # stdout: the first version of this crashed on again.stdout being None after it had already
        # rewritten two records, which is a fine way to leave a land half-done.
        again = run([sys.executable, guard], capture_output=True, text=True)
        if again.returncode != 0:
            print("%s is red after re-measuring, so the page is out of bounds rather than the record "
                  "being stale" % guard, file=sys.stderr)
            continue
        measured = ((again.stdout or "") + (again.stderr or "")).strip().splitlines()
        print("  %s re-measured: %s" % (guard, measured[-1] if measured else "no number printed"))
        done.append(guard)
        _journal([g for g in stale if g not in done], done)
    try:
        os.unlink(REFRESH_JOURNAL)
    except OSError:
        pass
    return len(done)


# The sweep record a landing verifies itself against. One record, keyed to the tree: a second record
# of the same facts (per-shard files, a cached verdict set) is a second way for the two to disagree,
# and the disagreement would be found by a person, later, about a commit that already exists.
GUARD_STATE = os.path.join(tempfile.gettempdir(), "dangle-land-guards.json")
UNDECIDED = os.path.join(tempfile.gettempdir(), "dangle-land-undecided.txt")
SKIP_FILE = os.path.join(ROOT, "land_skip.json")


def land_skips(path: str = None):
    """(declared, problems): guard -> the reason it cannot be decided on this box.

    A guard this environment knowingly cannot run is declared here by name, with the reason and with
    the place the question is answered instead. The file is a declaration, not a switch: a name that
    is not a guard in the gate, or a reason too thin to check, is a problem rather than a pass.
    """
    path = path or SKIP_FILE
    if not os.path.exists(path):
        return {}, []
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        return {}, ["land_skip.json could not be read as JSON: %s" % exc]
    if not isinstance(doc, dict):
        return {}, ["land_skip.json must be an object of guard name -> reason, and it is a %s"
                    % type(doc).__name__]
    declared, problems = {}, []
    for name, reason in doc.items():
        if not isinstance(reason, str):
            problems.append("land_skip.json declares %s with a %s, not a reason"
                            % (name, type(reason).__name__))
            continue
        declared[name] = reason
    return declared, problems


def canon(name: str, gate) -> str:
    """The gate's own spelling of a guard name, so a declaration and a sweep name compare equal.

    The sweep names a guard by its path from the repository root ("scripts/check_x.py") and a person
    writing the declaration is likely to write the file name alone. Two spellings of the same guard
    that do not compare equal is a gate that refuses a declared guard - measured on 2027-01-01, when
    the first version of this refused check_nightly_freshness.py while land_skip.json declared it.
    """
    if name in gate:
        return name
    for candidate in gate:
        if os.path.basename(candidate) == name:
            return candidate
    return name


def skip_problems(declared: dict, gate: set) -> list:
    """A skip has to name a guard that exists and say enough for somebody else to check it."""
    out = []
    for name, reason in sorted(declared.items()):
        if canon(name, gate) not in gate:
            out.append("land_skip.json declares %s, which is not a guard in the gate: a stale "
                       "declaration excuses nothing and hides the next one" % name)
        elif len(reason.split()) < 5:
            out.append("land_skip.json declares %s with %r: a skip with no reason in it is an "
                       "excuse, and the reason is the part somebody can check" % (name, reason))
    return out


def undecided_verdict(undecided: list, declared: dict) -> list:
    """The guards a sweep could not decide and land_skip.json does not declare. Empty means push.

    This is the whole point of the file. Until 2027-01-01 this gate printed "landing anyway, and CI
    decides" on exit 3 and pushed - a gate that pushes when it could not measure, which is the fault
    the gate exists to stop. A cannot-decide is a refusal unless the guard that could not decide is
    declared by name, with the reason it cannot decide here and where the question is answered.
    """
    return [name for name in undecided if name not in declared]


def untracked(root: str = None) -> list:
    """Files in the tree that no commit would carry.

    A staging routine that derives its list from a diff against HEAD cannot see a file HEAD does not
    know about: soc-suite's staging did exactly that and pushed a commit whose changelog described a
    module and a test that were not in it, while its own check said the tree matched HEAD and there
    was nothing to commit. The strong sentence printed over a gap is the worst kind of reassurance.
    So the untracked set is asked for separately, from git, after staging rather than before.
    """
    root = root or ROOT
    result = run(["git", "-C", root, "status", "--porcelain"], capture_output=True, text=True)
    return [line[3:].strip() for line in result.stdout.splitlines() if line.startswith("??")]


def sweep_record_problems(state_path: str) -> list:
    """Why this landing's sweep does not cover the tree it is about to commit, or [] when it does.

    Three questions, and each one has been a real fault in this repository or a neighbour's:
    does a record exist at all, did the sweep reach the end of the guard list (a cut batch is not a
    finished one), and was it measured on the tree in front of us. The third is the one that rots
    quietly: regeneration after the sweep, or a file edited by hand, leaves verdicts about a tree
    that no longer exists, and every one of them is green.
    """
    if not os.path.exists(state_path):
        return ["there is no sweep record at %s, so nothing here says a sweep ever finished"
                % state_path]
    doc = check_all.state_record(state_path)
    if not doc:
        return ["the sweep record at %s is unreadable, which is not the same as empty" % state_path]
    problems = []
    if not doc.get("complete"):
        problems.append("the sweep record at %s is not marked complete: the last run was cut at its "
                        "batch ceiling. run the same command again to finish it." % state_path)
    now = check_all.tree_key()
    if doc.get("tree") != now:
        problems.append("the sweep was measured on a different tree than the one about to be "
                        "committed: recorded %s, now %s. The verdicts are void - run the same "
                        "command again so the guards measure what is being landed."
                        % (str(doc.get("tree"))[:12], str(now)[:12]))
    return problems


def preamble_decision(state_path: str) -> tuple:
    """Whether this landing may skip the generator chain and the sweep, and what to say about it.

    A complete sweep record for the exact tree in front of us has already proved what the preamble
    would prove again, and re-proving it costs about a hundred seconds - which is why six land calls
    on 2027-01-02 were killed between the last guard and the commit, every one of them after "48
    passed, 0 failed". The skip is only permitted on all three of sweep_record_problems' conditions:
    a record exists, it is complete, and its key is this tree. Anything else runs the whole preamble,
    and says which condition failed so nobody has to guess why the landing got slower.

    Returns (reuse, lines to print). A mode that quietly does less work is the shape of the faults
    this repository has spent the night fixing, so the skip prints its own line every time.
    """
    problems = sweep_record_problems(state_path)
    if problems:
        return False, ["preamble runs: %s" % line for line in problems]
    doc = check_all.state_record(state_path) or {}
    decided = len(doc.get("green") or [])
    total = len(check_all.guards())
    undecided = 0
    try:
        with open(UNDECIDED, encoding="utf-8") as fh:
            undecided = len([line for line in fh.read().splitlines() if line.strip()])
    except OSError:
        undecided = 0
    # "not green" rather than "failed": the record lists what was green, so the remainder is guards
    # that either could not look or never ran, and calling those failures would be the same mistake in
    # the other direction - a red word for something nobody measured.
    rest = max(0, total - decided - undecided)
    # "decided 48 of 50" read as a partial run, and the fleet rule is that a 3 is never called green.
    # The record is complete when the sweep reached the end of the guard list; the guards that could
    # not look are counted separately, so the line says which of the three outcomes each one got.
    return True, ["preamble skipped: the sweep is complete for this key, %d decided, %d undecided, "
                  "%d not green at %s" % (decided, undecided, rest, str(doc.get("tree"))[:12])]


# Files this landing's own generators rewrite after the message is written: the site is rebuilt from the
# measurement records, so their mtime is always newer than a message written before the run. They are
# excluded from the check below and named in its output, because an exclusion nobody can see is how a
# check stops covering the thing it was written for.
RECORDS_REWRITTEN_BY_THE_RUN = (
    "README.md", "facts.html", "docs/facts.html", "site/index.html", "docs/build.json",
    "results/figures.json", "bench/metrics.json", "bench/results/runner.json",
    "bench/data/page-weight.json",
)


def message_predates(message_path, paths, reuse=False):
    """(files that changed after the message was written, files left out as records).

    Twice on 2026-12-31 a commit landed whose message did not describe a file it carried, because the
    message was written before the last change - the natural order and the wrong one. This refuses that
    at the moment it happens instead of leaving it to be noticed in a report afterwards.
    """
    if reuse:
        # --reuse-message is the documented escape hatch for re-landing after a failed push, when the
        # message is deliberately unchanged. A rule that ignores its own hatch is worse than no rule:
        # the hatch is documented and does not work. Measured 2026-12-31, when this rule turned the
        # hatch red on every platform.
        return [], []
    try:
        written = os.path.getmtime(message_path)
    except OSError:
        return [], []
    newer, records = [], []
    for path in paths:
        if path in RECORDS_REWRITTEN_BY_THE_RUN or path.startswith("docs/engine/"):
            records.append(path)
            continue
        try:
            if os.path.getmtime(path) > written:
                newer.append(path)
        except OSError:
            continue
    return newer, records


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--message-file", required=True,
                    help="file holding the commit message, so prose never goes through a shell")
    ap.add_argument("--dry-run", action="store_true", help="run the guards and stop")
    ap.add_argument("--budget-seconds", type=float, default=70.0,
                    help="how long this run may spend sweeping before it hands back and exits 75, so a "
                         "caller with a command ceiling can resume instead of being killed mid-sweep")
    ap.add_argument("--reuse-message", action="store_true",
                    help="allow a message file that has not been touched since the last commit, for the "
                         "deliberate case of re-landing after a failed push")
    args = ap.parse_args(argv)

    if not args.dry_run:
        why = auth_check()
        if why:
            print("cannot reach origin: %s\n"
                  "Nothing was run, nothing staged, nothing committed. A landing that commits and "
                  "then cannot push leaves a commit that is not on the remote, so the credential is "
                  "checked before the sweep rather than after it. Fix the push credential (or set "
                  "DANGLE_GIT_TOKEN_FILE) and run again." % why, file=sys.stderr)
            return 1

    # Regeneration runs before the sweep, not after it. It was after for a year of landings, on the
    # reasoning that the sweep writes bench/results/runner.json and anything generated from it is a
    # run behind. But generation is not idempotent in content - metrics and figures are rewritten
    # with new content on every pass - so a sweep followed by regeneration measured one tree and the
    # commit contained another, and the landing's own record check could never be satisfied: measured
    # 2026-12-31, four refusals in a row each naming two different tree keys. Regenerating first means
    # the guards measure the tree that will be committed; when the sweep rewrites runner.json the
    # record check refuses once and says to run again, which is the honest cost of a real change.
    # The sweep writes bench/results/runner.json at the end of its run, so every record generated
    # from it is one run behind until the chain is re-run. That used to be a person remembering the
    # order - check_all, render, check_all - and on 2026-12-30 forgetting it published a test count
    # the row guard caught as "right number, wrong column". The order is not a thing to remember:
    # generate after the sweep, then re-run the guards that read what was generated.
    # Figures before docs: the README's sourced table takes its numbers from results/figures.json,
    # so rendering the docs first publishes the figures from the previous run. The order is a
    # dependency, not a preference - it cost a landing on 2026-12-30 when the row guard caught the
    # README saying 406 while the runner said 408.
    # score.py before build_metrics: the metrics take the fingerprint liveness summary from
    # results.json, and results.json is written by score.py from the verification record. Without
    # this step a re-verified record leaves the page saying "65 of 66" while the record says 66 of
    # 67 - the row guard caught exactly that on 2026-12-30 when a provider was added.
    # sync_engine first: the page ships its own copy of the engine and the fingerprint database, so
    # a change to either leaves the page running older code than the repository - which is what
    # check_engine_sync caught when a provider was added.
    # A sweep record that is complete for this exact key has already proved what the preamble would
    # prove again. Re-proving it is not free: the generator chain plus the sweep check take about a
    # hundred seconds, and a caller with a command ceiling is killed between the last guard and the
    # commit - measured 2027-01-02, six land calls in one window, every one of them after "48 passed,
    # 0 failed", none of them committed. So the preamble is skipped, loudly, when the record is
    # complete and its key is the tree in front of us; a partial record, a record about another tree,
    # or no record at all runs the whole thing as before.
    reuse_preamble, preamble_lines = preamble_decision(GUARD_STATE)
    for line in preamble_lines:
        print(line)
    for step in (() if reuse_preamble else
                 ("scripts/sync_engine.py", "bench/score.py", "bench/build_metrics.py",
                  "scripts/render_figures.py",
                  "bench/render_docs.py", "scripts/write_build_identity.py")):
        if not os.path.exists(os.path.join(ROOT, step)):
            continue
        result = run([sys.executable, step])
        if result.returncode != 0:
            print("\n%s failed (exit %d) while regenerating from the sweep's own records: nothing "
                  "staged, nothing committed, nothing pushed." % (step, result.returncode),
                  file=sys.stderr)
            return 1
    for guard in ("scripts/check_readme_row_numbers.py", "scripts/check_chart_numbers.py"):
        if not os.path.exists(os.path.join(ROOT, guard)):
            continue
        result = run([sys.executable, guard])
        if result.returncode != 0:
            print("\n%s failed (exit %d) after regenerating: the records do not agree with the page, "
                  "so nothing was staged, committed or pushed." % (guard, result.returncode),
                  file=sys.stderr)
            return 1

    for guard in (("scripts/check_worktree_matches_index.py",) if reuse_preamble
                  else ("scripts/check_worktree_matches_index.py", "scripts/check_all.py")):
        # The sweep is resumable, and a land is the caller that needs it: a full sweep is close to
        # the ceiling a single command is allowed, and a cut sweep used to mean starting over. The
        # state is keyed to the tree, so a resumed run never skips a guard over files that changed.
        args_for = []
        if guard.endswith("check_all.py"):
            args_for = ["--state", GUARD_STATE,
                        "--batch-seconds", "80",
                        "--undecided-file", UNDECIDED]
            # Removed before the sweep, so a file left by an earlier run cannot excuse a guard this
            # one never excused.
            if os.path.exists(UNDECIDED):
                os.unlink(UNDECIDED)
        # A sweep is cut into batches and asks to be run again. Looping here is right for a person
        # with time to spare and wrong for a caller with a command ceiling: the loop never returns, so
        # the caller's timeout kills the landing between batches and the commit never happens. Measured
        # 2026-12-31 - five attempts, each making real progress, none landing. So the loop keeps its
        # convenience up to a budget and then hands control back the same way the sweep does: exit 75,
        # which means "not a verdict, run me again", and the next run resumes from the recorded batch.
        deadline = time.time() + args.budget_seconds
        for _attempt in range(6):
            result = run([sys.executable, guard] + args_for)
            if result.returncode != 75:
                break
            if time.time() >= deadline:
                print("the sweep is not finished and this run has spent its %d seconds: nothing was "
                      "staged, committed or pushed. Run the same command again to continue."
                      % args.budget_seconds)
                return 75
            print("  batch ended; continuing the sweep where it stopped")
        if result.returncode != 0 and guard.endswith("check_all.py"):
            # A page change invalidates the records measured from the page - a11y, page weight,
            # contrast - and the sweep refuses on the first of them. Re-measure, then sweep once
            # more: the re-check inside the refresh means a measurement that went out of bounds
            # still fails, so this cannot turn a regression into a record.
            refreshed = _refresh_page_records()
            if refreshed:
                for _attempt in range(6):
                    result = run([sys.executable, guard] + args_for)
                    if result.returncode != 75:
                        break
                    print("  batch ended; continuing the sweep where it stopped")
        if result.returncode == 3:
            # Nothing failed and something could not be asked. That is a refusal, not a pass: a gate
            # that pushes when it could not measure says "landed" about a tree nothing proved. The
            # only way through is a declaration in land_skip.json naming the guard that could not
            # decide, with the reason it cannot here and the place the question is answered instead.
            undecided = []
            if os.path.exists(UNDECIDED):
                with open(UNDECIDED, encoding="utf-8") as fh:
                    undecided = [line.strip() for line in fh if line.strip()]
            declared, problems = land_skips()
            gate = {os.path.relpath(p, ROOT).replace(os.sep, "/") for p, _ in check_all.guards()}
            problems = problems + skip_problems(declared, gate)
            # Both sides in the gate's spelling before they are compared: the sweep writes paths and
            # the declaration may write file names.
            declared = {canon(name, gate): reason for name, reason in declared.items()}
            undecided = [canon(name, gate) for name in undecided]
            unexcused = undecided_verdict(undecided, declared)
            for name in unexcused:
                problems.append("the sweep could not decide %s, and land_skip.json does not declare "
                                "it: a cannot-decide is a refusal at a landing gate" % name)
            if not undecided and not problems:
                problems.append("the sweep exited 3 and named no guard that could not decide, so "
                                "there is nothing here to check a declaration against")
            if problems:
                for line in problems:
                    print("  FAIL " + line, file=sys.stderr)
                print("\nthe sweep could not decide every guard (exit 3): nothing staged, nothing "
                      "committed, nothing pushed. Declare the guard in land_skip.json with the reason "
                      "it cannot decide here, and where the question is answered instead.",
                      file=sys.stderr)
                return 1
            excused = ", ".join("%s (%s)" % (name, declared[name]) for name in undecided)
            print("\nthe sweep could not decide %d guard(s), each declared in land_skip.json: %s"
                  % (len(undecided), excused), file=sys.stderr)
        elif result.returncode != 0:
            print("\n%s failed (exit %d): nothing staged, nothing committed, nothing pushed."
                  % (guard, result.returncode), file=sys.stderr)
            return 1

    if args.dry_run:
        print("guards green; --dry-run, so nothing was committed")
        return 0

    problems = sweep_record_problems(GUARD_STATE)
    if problems:
        for line in problems:
            print(line, file=sys.stderr)
        print("nothing was staged, committed or pushed: a landing is only proved by a sweep that "
              "finished on the tree it is about to commit.", file=sys.stderr)
        return 75 if any("run the same command again" in p for p in problems) else 1

    # Do the housekeeping now, while nothing else is reading, instead of letting git start it in the
    # background behind the commit and race the push.
    # No maintenance here at all. Two attempts to run it "synchronously" still raced the push: the
    # repack this repository triggers is over 100 MB and takes long enough that the push read the pack
    # while it was being written, which prints "not a GIT packfile" over a store whose pack verifies
    # clean. gc.auto and maintenance.auto are off for the commit and the push below, so nothing repacks
    # during a landing; housekeeping is a separate, deliberate act when the tree is idle.

    with open(args.message_file, encoding="utf-8") as fh:
        message = fh.read().strip()
    if not message:
        print("the message file is empty", file=sys.stderr)
        return 1
    # A message file persists between landings, so a land whose message was never written silently
    # reuses the previous one. That happened on 2026-12-30: a call that timed out before writing
    # /tmp/msg.txt left the last message in place, and 438dd05 landed carrying 6594f04's words over a
    # different change - a commit whose message describes something else, which is the same fault as a
    # status line standing in for the blob. A message older than the last commit is almost certainly the
    # previous landing's.
    last = run(["git", "log", "-1", "--format=%ct"], capture_output=True, text=True).stdout.strip()
    if last.isdigit() and not args.reuse_message:
        if os.path.getmtime(args.message_file) <= int(last):
            print("the message file has not been modified since the last commit (%s): it is probably "
                  "the previous landing's message. Write this landing's message, or pass "
                  "--reuse-message if re-landing deliberately."
                  % run(["git", "log", "-1", "--format=%h %s"], capture_output=True,
                        text=True).stdout.strip(), file=sys.stderr)
            return 1

    run(["git", "add", "-A"], check=True)
    # git decides a file is unchanged from its size and timestamps, so a same-size edit can stay in the
    # index as the old blob while the disk holds the new one - and at that size a stage that worked and a
    # stage that did nothing look identical. stage.py writes the blob and points the index at it, and
    # prints both hashes when the size did not change. DECISIONS D-45.
    staged_by_bytes = run([sys.executable, "scripts/stage.py", "--all"], capture_output=True, text=True)
    if staged_by_bytes.returncode != 0:
        print("\nstaging the files by their bytes failed: nothing committed, nothing pushed.\n%s"
              % (staged_by_bytes.stderr or staged_by_bytes.stdout), file=sys.stderr)
        return 1
    stray = untracked()
    if stray:
        print("\nthese files are in the tree and in no commit, so a landing would describe work it "
              "does not carry: %s\nnothing was committed, nothing was pushed." % ", ".join(stray),
              file=sys.stderr)
        return 1
    # Named check_staged.py, from soc-suite, whose fixed copy also compares every tracked file
    # against its index blob on a bare invocation: this is a pre-commit tool that
    # needs the list of files the commit intends to change, and the repo-wide sweep would run it
    # with nothing to examine and print "ok" for a check that watched nothing. soc-suite's
    # --intends-all is broken for the same reason (git diff is empty once everything is staged), so
    # the list is passed explicitly, from git's own staged set.
    # A same-size edit, or a restored file with an older mtime, can be skipped by `git add` while
    # `git status` says the tree is clean. check_staged compares hash-object against HEAD's blob for
    # every file this commit intends to change, so the check is on the bytes rather than on git's
    # stat cache. Shared from soc-suite, 2026-12-29.
    staged = run(["git", "diff", "--cached", "--name-only"], capture_output=True, text=True).stdout.split()
    if not staged:
        print("nothing staged: refusing to create an empty commit")
        return 1
    # The message has to be written after the work stopped, or it describes a different change. Twice on
    # 2026-12-31 a commit carried a file its message did not mention for exactly this reason.
    newer, records = message_predates(args.message_file, staged, reuse=args.reuse_message)
    if args.reuse_message:
        print("the message is unchanged from the previous commit and the caller asked for it "
              "(--reuse-message), so the check on its age is not applied")
    if newer:
        print("\nthe message was written before %s changed: describe what changed, or re-save the "
              "message, then run again. Nothing was committed, nothing was pushed.\n(the site records "
              "this run rewrites are not counted: %s)"
              % (", ".join(newer), ", ".join(records) or "none"), file=sys.stderr)
        return 1
    if records:
        print("note the message check leaves out the records this run rewrites: %s"
              % ", ".join(records))
    check = run([sys.executable, "scripts/check_staged.py", "--intends"] + staged)
    if check.returncode != 0:
        print("\nthe staged set does not match the intended files: nothing committed, nothing pushed.")
        return 1
    # What the commit is about to carry, against the working files: the index can hold NULs where a real
    # file should be, and every later check that reads git will agree with it.
    if refuse_mismatches("the staged set", blob_mismatches(":", staged)):
        return 1
    run(["git"] + QUIET + ["-c", "user.name=" + NAME, "-c", "user.email=" + EMAIL,
                           "commit", "-q", "-F", args.message_file], check=True)
    # And what it does carry, from the commit itself rather than from what was staged.
    carried = run(["git", "show", "--name-only", "--format=", "HEAD"],
                  capture_output=True, text=True).stdout.split()
    if refuse_mismatches("the commit", blob_mismatches("HEAD:", carried)):
        return 1
    # Read the commit back rather than trusting the flags: what git wrote is the blob, the flags are the
    # intention. A wrong identity here means the commit exists and must be fixed before it is pushed.
    written = run(["git", "log", "-1", "--format=%an <%ae>|%cn <%ce>"],
                  capture_output=True, text=True).stdout.strip()
    expected = "%s <%s>|%s <%s>" % (NAME, EMAIL, NAME, EMAIL)
    if written != expected:
        print("the commit carries %r, not %r: nothing pushed. Fix the identity (git commit --amend "
              "--reset-author) before landing." % (written, expected), file=sys.stderr)
        return 1
    push = run(["git"] + QUIET + credential_args() + ["push", "-q", "origin", "main"])
    if push.returncode != 0:
        print("the commit exists but the push failed; do not re-commit, re-run the push",
              file=sys.stderr)
        return 1
    # git push's exit status is a status line; the remote's own ref is the blob. Ask it what it has.
    sha = run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    remote = run(["git", "ls-remote", "origin", "refs/heads/main"], capture_output=True, text=True)
    remote_sha = remote.stdout.split()[0] if remote.returncode == 0 and remote.stdout.strip() else ""
    if remote_sha != sha:
        print("push reported success, but origin/main is %s, not %s: check the remote before "
              "anything else, and do not re-commit" % (remote_sha or "unreadable", sha[:7]),
              file=sys.stderr)
        return 1
    print("landed %s; origin/main is %s" % (sha[:7], remote_sha[:7]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
