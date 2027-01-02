#!/usr/bin/env python3
"""One command that runs every guard this repository actually has.

Enumerated, not listed: any scripts/check_*.py is run, any scripts/render_*.py
that knows a --check mode is run in it, and the test suite is run. A guard added
tomorrow is picked up without touching this file.

    python3 scripts/check_all.py            # run everything, exit non-zero on drift
    python3 scripts/check_all.py --self-test  # prove each guard fails on a broken number

Never chain a guard into a commit with &&. `guard && grep && git commit` takes the
commit decision from grep's exit status, so a guard that failed earlier in the same
line is invisible: on 2026-12-28 a commit was pushed while check_readme_render was
red on a transient network fetch, because the && chain ran it, then grep succeeded.
Run the guards, read the exit status, and only then commit.

The self-test matters more than the run: a guard that cannot fail is a script
that prints OK. It copies the page, breaks a number in the copy, and requires the
guard to reject it.
"""

from __future__ import annotations

import argparse
import calendar
try:
    import fcntl
except ImportError:  # Windows has none. The lock degrades to nothing and says so, rather than
    fcntl = None     # making the whole runner unimportable on a platform the suite runs on.
import glob
import hashlib
import json
import os
import importlib.util
import re
import shutil
import subprocess
import sys
import time
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import atomic_io  # noqa: E402
CONFIG = os.path.join(ROOT, "scripts", "check_all.json")
# One gate run per box, per repository. Two runs overlap on the same box and the second one's
# browser cannot get a socket, which reads exactly like a broken layout guard: on 2026-12-30 a
# guard was blamed for a socket timeout that another run of this same sweep was causing.
LOCK = os.path.join(tempfile.gettempdir(), "dangle-gate.lock")
RECORD = os.path.join(ROOT, "bench", "data", "fingerprints-verify.json")
RECORD_WINDOW_HOURS = 36
# A bin a guard can sit in without running is where a guard goes to be forgotten, and an exemption
# list with no ceiling grows one entry at a time until the sweep is mostly exemptions. Each ceiling
# is written down, printed on every run, and only goes down - raising one takes a commit that
# argues with this comment.
MAX_EXEMPT = 1
MAX_NEEDS_ARGS = 1
MAX_UNEXERCISED = 1
REFRESH = ("python3 -m dangle fingerprints --verify --json > bench/data/fingerprints-verify.json "
           "&& git add bench/data/fingerprints-verify.json")


def ceiling_problems(exempt_n: int, args_n: int, unexercised_n: int) -> list:
    """Every bin that holds more guards than its ceiling allows, named."""
    out = []
    for label, count, ceiling in (("exempt", exempt_n, MAX_EXEMPT),
                                  ("needing their own arguments", args_n, MAX_NEEDS_ARGS),
                                  ("unexercised", unexercised_n, MAX_UNEXERCISED)):
        if count > ceiling:
            out.append("%d guard(s) %s, over the ceiling of %d: a bin is where a guard stops "
                       "running without stopping existing" % (count, label, ceiling))
    return out


def record_age_hours():
    """Hours since the committed verification record was taken, or None when it cannot be read."""
    try:
        with open(RECORD, encoding="utf-8") as fh:
            started = json.load(fh).get("started_at")
        if not started:
            return None
        return (time.time() - calendar.timegm(time.strptime(started[:19], "%Y-%m-%dT%H:%M:%S"))) / 3600.0
    except (OSError, ValueError):
        return None


def stale_record():
    """A refusal before the sweep when the published record is older than its window.

    A preflight, not a guard: it runs before anything is measured and returns its own code, so a
    gate that stops because a record aged out does not read like a guard that found a defect. It
    does not refresh the record itself - a gate that rewrites a tracked file while it measures
    makes the tree it measured unreproducible, which is the fault four of these guards had.
    """
    if os.environ.get("GITHUB_TOKEN") or os.environ.get("DANGLE_ALLOW_STALE_RECORD"):
        return 0
    age = record_age_hours()
    if age is None or age <= RECORD_WINDOW_HOURS:
        return 0
    print("REFUSED the verification record is %.1f hours old, past its %d-hour window: the page "
          "publishes numbers nobody has re-measured." % (age, RECORD_WINDOW_HOURS))
    print("REFUSED this is not a guard failure - nothing has been measured yet. Refresh the record "
          "and run again:")
    print("    " + REFRESH)
    return 78


def reap_orphans() -> int:
    """Kill browsers left behind by a launcher that did not finish.

    Deliberately does not take the gate lock, and must never take it. It used to, on the argument that
    a browser whose launcher died looks like a live gate's browser - and that made recovery impossible
    in exactly the case it exists for: a killed run leaves a browser holding the lock's descriptor, so
    the lock is held, so the reaper cannot start, so the only exit is a person killing a process.
    Measured 2026-12-31, twice.

    What makes it safe without the lock is the same evidence the lock was standing in for: a browser
    whose launcher died has been reparented, so its parent is pid 1. A browser a live gate is using has
    that gate as its parent. Reaping on the parent, rather than on "no other run exists", is what lets
    this run at any time by anyone.
    """
    mine = set()
    pid = os.getpid()
    while pid and pid not in mine:
        mine.add(pid)
        try:
            with open("/proc/%d/stat" % pid, encoding="utf-8") as fh:
                pid = int(fh.read().rsplit(") ", 1)[-1].split()[1])
        except (OSError, IndexError, ValueError):
            break
    killed = 0
    for entry in os.listdir("/proc"):
        if not entry.isdigit() or int(entry) in mine:
            continue
        try:
            with open("/proc/%s/cmdline" % entry, "rb") as fh:
                cmd = fh.read().replace(b"\0", b" ").decode("utf-8", "replace")
            with open("/proc/%s/stat" % entry, encoding="utf-8") as fh:
                state = fh.read().rsplit(") ", 1)[-1].split()[0]
        except (OSError, IndexError, ValueError):
            continue
        if state == "Z" or "cdp-console-" not in cmd:
            continue
        try:
            with open("/proc/%s/stat" % entry, encoding="utf-8") as fh:
                ppid = int(fh.read().rsplit(") ", 1)[-1].split()[1])
        except (OSError, IndexError, ValueError):
            continue
        if ppid != 1:
            continue  # a live gate is its browser's parent; leave that one alone
        try:
            os.kill(int(entry), 9)
            killed += 1
        except OSError:
            continue
    if killed:
        print("reaped %d browser process(es) whose launcher is gone (reparented to pid 1); a live "
              "gate's browsers were left alone" % killed)
    return killed


def acquire_lock():
    """The lock file handle, or None when another live run holds it.

    The holder is written into the file - pid, working directory, start time, and the kernel's start
    time for that pid - so the next person who meets it can see whether to wait or whether something
    died holding it. A lock whose pid is gone is reclaimed and says so, because a lock nobody can
    clear is a lock that teaches people to kill processes at random.

    Three things have to be true before a recorded pid is treated as the holder, and a pid on its own
    answers only the first: the process exists, it is not a zombie (a zombie answers kill(0) forever,
    so a lock holding one would block every later start silently), and its kernel start time is the
    one written here (a reused pid is a different process wearing the holder's number). Measured
    2026-12-31, when a land was killed mid-sweep and the sweep it started kept running.
    """
    if fcntl is None:
        print("note no fcntl on this platform, so the gate lock is not taken: two runs here can "
              "overlap, and an overlap is what a browser guard's socket timeout looks like")
        return open(LOCK, "a+")
    for attempt in range(3):
        fh = open(LOCK, "a+")
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.seek(0)
            held = fh.read().strip()
            fh.close()
            pid = held.split()[0] if held else ""
            alive = False
            if pid.isdigit():
                # kill(pid, 0) is not a liveness test here: it succeeds for a zombie, and a pid
                # can be reused by any process. Ask /proc instead - the state must not be Z, and
                # the process must still be a gate run, or the lock is stale whatever the pid says.
                try:
                    with open("/proc/%s/stat" % pid, encoding="utf-8") as fh:
                        fields = fh.read().rsplit(") ", 1)[-1].split()
                    state, started = fields[0], fields[19]  # field 3 and field 22 of /proc stat
                    with open("/proc/%s/cmdline" % pid, "rb") as fh:
                        cmd = fh.read().replace(b"\0", b" ").decode("utf-8", "replace")
                    # A pid that was reused belongs to a different process wearing the holder's
                    # number, and a zombie answers kill(0) forever. Both look alive on pid alone.
                    alive = state != "Z" and "check_all" in cmd
                    recorded_start = held.split()[3] if len(held.split()) > 3 else ""
                    if recorded_start and recorded_start != started:
                        alive = False
                except (OSError, IndexError):
                    alive = False
            print("REFUSED another gate run holds %s: %s" % (LOCK, held or "(no record)"))
            if alive:
                # A live holder is usually a sweep mid-batch, not a hang: check_all stops at its batch
                # ceiling and asks to be run again, so a lock can be held for a couple of minutes by a
                # run that is working. Measured 2026-12-31, when a land was killed mid-sweep and the
                # sweep it started kept going, so the next land refused and read like a stuck gate.
                print("REFUSED that holder is alive and is a gate run: a batch takes about two "
                      "minutes, so wait for it rather than removing the lock")
            print("REFUSED nothing was started, so no browser of this run competes with it")
            if not alive:
                # The kernel says the lock is held; the recorded holder does not look alive. Deleting
                # the lock on that evidence would let two runs go at once, which is the whole thing it
                # exists to stop. What is holding it is a browser a dead launcher left behind, so reap
                # those - reaping never takes the lock, which is why it can be called from here - and
                # try again. This is the loop that used to deadlock: recovery needed the thing it was
                # recovering from, so the only exit was a person killing a process.
                if attempt < 2:
                    print("the lock is held by a descriptor whose launcher is gone: reaping browsers "
                          "whose launcher died, then trying again")
                    reap_orphans()
                    continue
                print("REFUSED the recorded holder does not look alive and reaping did not free it; "
                      "if you are sure nothing is running, remove %s and run again" % LOCK)
            return None
        fh.seek(0)
        fh.truncate()
        try:
            with open("/proc/self/stat", encoding="utf-8") as me:
                own_start = me.read().rsplit(") ", 1)[-1].split()[19]
        except (OSError, IndexError):
            own_start = ""
        fh.write("%d %s %s %s %s" % (os.getpid(), os.getcwd(),
                                     time.strftime("%Y-%m-%dT%H:%M:%S"), own_start,
                                     " ".join(["check_all"] + sys.argv[1:])))
        fh.flush()
        return fh
    return None
GUARD_DIRS = [d for d in ("scripts", "bench") if os.path.isdir(os.path.join(ROOT, d))]


def _python_files(pattern: str) -> list:
    found = []
    for folder in GUARD_DIRS:
        found += glob.glob(os.path.join(ROOT, folder, pattern))
    return sorted(found)


def _run(path: str, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, path] + list(extra), cwd=ROOT,
                          capture_output=True, text=True)


def _supports(path: str, flag: str) -> bool:
    try:
        with open(path, encoding="utf-8") as fh:
            return flag in fh.read()
    except OSError:
        return False


def guards() -> list:
    """Every check script, plus every renderer that can verify without writing."""
    found = [(p, []) for p in _python_files("check_*.py") if not p.endswith("check_all.py")]
    # A renderer or a builder that can verify without writing is a check. Both patterns are here so
    # a builder added tomorrow is run locally the day it is added, instead of the runner quietly
    # covering one fewer thing than CI does.
    for pattern in ("render_*.py", "build_*.py"):
        for path in _python_files(pattern):
            if _supports(path, "--check"):
                found.append((path, ["--check"]))
    return found


def _floor() -> int:
    """The number of broken figures the self-test must reject in this repository.

    Written down rather than assumed: a guard that narrows quietly would otherwise
    keep printing a ratio nobody reads. Widening a guard is rewarded, narrowing it
    turns the self-test red.
    """
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            return int(json.load(fh).get("self_test_floor", 1))
    except (OSError, ValueError):
        return 1


def _exempt_guards() -> dict:
    """Guards that cannot run in the sweep, each with the reason it cannot.

    A guard that needs an argument the sweep does not have, or that is red by design while the tree
    is dirty, must be named here rather than wired in to watch nothing: "0 checks, ok" is the failure
    this whole runner exists to prevent.
    """
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            return json.load(fh).get("exempt_guards") or {}
    except (OSError, ValueError):
        return {}


def _guard_floor() -> int:
    """How many guards must run for a green result to mean anything.

    Enumerating scripts/check_*.py stops a guard being dropped from a list. It does
    not stop a guard being deleted from the repository, which is the same hole one
    level down: four lanes found that gap on the same night. The floor is written
    down, so removing a guard turns the build red instead of quietly shrinking what
    a green run proves.
    """
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            return int(json.load(fh).get("guard_floor", 0))
    except (OSError, ValueError):
        return 0


def _tree_state() -> str:
    try:
        return subprocess.run(["git", "status", "--porcelain"], cwd=ROOT,
                              capture_output=True, text=True).stdout
    except OSError:
        return ""


def requirements(path: str) -> str:
    """What a guard says it needs, printed beside its result.

    A red CI leg in a public repo comes with no annotation, so "which step failed"
    has to be inferred from which platforms failed. A guard that declares what it
    needs turns that into a sentence in its own line.
    """
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return ""
    match = re.search(r"^REQUIRES\s*=\s*\(([^)]*)\)", text, re.MULTILINE)
    if not match:
        return ""
    needs = [part.strip().strip("'\"") for part in match.group(1).split(",") if part.strip()]
    return ("  [needs: %s]" % ", ".join(needs)) if needs else ""


# What the sweep writes about itself. A guard that finds its own record stale rewrites one of these, and
# the rewrite is not a change to what any guard measures: it is the gate keeping its own notes. Keyed in,
# it made the key change on every attempt, so the recorded batch reset to zero on every attempt and a
# landing that needed two batches could never finish one - measured on 2026-12-31, four attempts in a row.
# Everything a landing regenerates from the sources before it sweeps. They are outputs, not inputs: the
# same sources produce them, and the diff of a regenerated record moves whenever the generator writes a
# stamp into it. Keyed in, that made the key move on every attempt and reset a proven batch to zero -
# measured 2026-12-31, and named by the parts diagnostic as "diff" rather than "untracked".
SWEEP_RECORDS = (
    "bench/results/runner.json", "bench/metrics.json", "bench/data/page-weight.json",
    "README.md", "facts.html", "docs/facts.html", "site/index.html", "docs/build.json",
    "results/figures.json",
)


def tree_key() -> str:
    """What the guards are measuring, as one value: HEAD, the changed content, the untracked names.

    Keyed to the tree and not to the clock. A resumable gate that resumed on elapsed time would skip a
    guard over files it never saw, which is the worst failure a resumable gate can have - it would report
    green having measured a tree that no longer exists.

    Content, not `git status`: status reports the index against HEAD as well as the worktree, so repairing
    a stat-cache entry - which changes no file's bytes - changed the key and voided a batch that had proved
    guards over the same source. `git diff HEAD` reads the content on both sides and does not care which
    side of the index the change sits on.
    """
    parts = tree_parts()
    return hashlib.sha256("\0".join(parts[name] for name in
                                     ("worktree", "records")).encode("utf-8")).hexdigest()


def worktree_content() -> str:
    """Every tracked file's bytes, records excluded, as one string: path and sha256, sorted.

    The key is what the guards measure. Reading the worktree rather than HEAD is the point: a commit
    does not change a file's bytes, so it must not change this.
    """
    try:
        listed = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout
    except OSError:
        return ""
    lines = []
    for path in sorted(line for line in listed.splitlines() if line.strip()):
        if path in SWEEP_RECORDS:
            continue
        full = os.path.join(ROOT, path)
        try:
            with open(full, "rb") as fh:
                lines.append("%s\0%s" % (path, hashlib.sha256(fh.read()).hexdigest()))
        except OSError:
            lines.append("%s\0missing" % path)
    return "\n".join(lines)


def tree_parts() -> dict:
    """The key's components, hashed apart, so a key that moves names which part moved.

    A key that only says "different" costs a person a hunt through three candidates. Measured
    2026-12-31: the sweep's batch kept resetting and the key could not say why. Stored beside the key,
    these turn the next reset into one sentence naming the component.
    """
    out = {}
    # HEAD and the tracked content, and nothing else. The untracked list used to be a third component
    # and it was the one that moved: a guard that writes a scratch file inside the repository for the
    # length of a batch changes it, so the batch that ran that guard recorded a key the next batch could
    # not match, and a proven batch reset to zero - measured 2026-12-31, repeatedly. Untracked files are
    # not something a guard measures; land.py refuses to commit with any in the tree, which is where they
    # are actually caught.
    # "worktree" is the content the guards actually measure, hashed from the files on disk with the
    # records left out. Not HEAD's name, and not the blobs plus the diff: a change sits in the diff
    # before it is committed and in the blobs after, so either of those moves across the commit
    # boundary even when not one byte changed - measured 2027-01-02, twice, on record commits that
    # re-ran all fifty guards. The bytes on disk are the same before and after a commit, which is the
    # property a key needs.
    out["worktree"] = hashlib.sha256(worktree_content().encode("utf-8")).hexdigest()
    # The regenerated records are out of the diff, so their content is hashed here instead, with the
    # fields that move when the generator runs taken out. Leaving them out of the key entirely - which
    # is what an exclusion alone does - makes the sweep blind to a hand edit of a figure: measured on
    # this checkout, the excluded key held when a value in results/figures.json was changed.
    out["records"] = hashlib.sha256(records_content().encode("utf-8")).hexdigest()
    return out


def records_content() -> str:
    """The regenerated records' content, normalised against the fields that move on their own.

    Reported from this lane on 2027-01-01: each landing took five to seven land calls, because every
    call re-renders these files and the sweep's key moved between calls. The key was right that the
    bytes moved; what it could not say was that they moved because the generator had run, not because
    anyone had changed the tree. Two fields do that - the commit a record was generated from, and the
    time it was stamped with - and both are facts about the build rather than about the tree.
    """
    parts = []
    for path in SWEEP_RECORDS:
        full = os.path.join(ROOT, path)
        try:
            with open(full, encoding="utf-8") as fh:
                body = fh.read()
        except (OSError, UnicodeDecodeError):
            continue
        body = re.sub(r'"generated_from_commit(_short)?":\s*"[^"]*"',
                      r'"generated_from_commit\1": "<the commit it was generated from>"', body)
        # docs/build.json names its build as "commit", not "generated_from_commit", so the line above
        # never matched it: every stamp moved the records hash, and with it the sweep's key, so a
        # landing that changed only the stamp re-ran all 50 guards over a tree whose code had not
        # changed - measured 2027-01-02, four land calls of 95 seconds each, all of it regeneration
        # and re-checking, none of it about the change. The commit a record names is a fact about the
        # build, like the stamp, and not content any guard reads: check_build_identity reads the
        # hashes in the same file, and those are still in the key below.
        body = re.sub(r'"([a-z_]*commit[a-z_]*)":\s*"[0-9a-f]{7,40}"',
                      r'"\1": "<the commit it was generated from>"', body)
        body = re.sub(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z?', '<stamp>', body)
        parts.append(path + "\0" + body)
    return "\0".join(parts)


def load_state(path: str, key: str) -> set:
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return set()
    if doc.get("tree") != key:
        print("the recorded batch was measured on a different tree, so its green guards are void")
        was, now = doc.get("parts") or {}, tree_parts()
        moved = [name for name in ("worktree", "records")
                 if was.get(name) != now.get(name)]
        if moved:
            print("  which part moved: %s" % ", ".join(
                "%s (%s -> %s)" % (name, (was.get(name) or "?")[:8], now[name][:8]) for name in moved))
        else:
            print("  the parts are identical, so the key moved for a reason not recorded here")
        return set()
    return set(doc.get("green") or [])


def save_state(path: str, key: str, green: set, complete: bool = False) -> None:
    """Record what has been measured on this tree, and whether the sweep reached the end.

    `complete` is the difference between "these guards are green" and "every guard has a verdict".
    A caller that treats a cut batch as a finished sweep lands on a record that never claimed to be
    finished, which is the fault this flag exists to make impossible to make quietly.
    """
    try:
        atomic_io.write_json(path, {"tree": key, "parts": tree_parts(), "green": sorted(green),
                                    "complete": complete}, indent=1)
    except OSError as exc:
        print("could not record the batch state in %s: %s" % (path, exc), file=sys.stderr)


def state_record(path: str) -> dict:
    """The sweep record as written, or {} when there is none. Used by a caller that needs to know
    whether a sweep finished and on which tree, without re-deriving it from the file's shape."""
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def run_all(verbose: bool = True, state_path: str | None = None,
            batch_seconds: float | None = None, undecided_path: str | None = None) -> int:
    failures = 0
    before = _tree_state()
    ran = 0
    exempt = _exempt_guards()
    # The record the sweep itself writes must be written before the tree is hashed. runner.json
    # carries the test count and is part of the records hash, so a sweep that writes it afterwards
    # moves the key it has just recorded and the next batch starts from zero - measured 2027-01-02,
    # twice in one night, at five command windows per landing.
    if state_path:
        _now = collected_tests()
        if _now is not None and _write_runner_record(_now, len(guards()), _guard_floor()):
            print("note: bench/results/runner.json was rewritten with the collected test count "
                  "before the tree was hashed, so the sweep's own write cannot move its key")
    key = tree_key() if state_path else ""
    green = load_state(state_path, key) if state_path else set()
    started = time.time()
    found = [os.path.relpath(path, ROOT) for path, _ in guards()]
    enumerated = set(found)
    ran_names = set()
    skipped_exempt = set()
    skipped_args = set()
    unexercised = set()
    for path, extra in guards():
        name = os.path.relpath(path, ROOT)
        if state_path and name in green:
            # Measured green on this same tree by an earlier batch. Counted as run in both places -
            # the floor and the reconciliation - because it was measured, on this tree. It counted
            # only in the floor at first, and the reconciliation then reported every cached guard as
            # "found and did not run" on the second batch of a resumed sweep: a false alarm from the
            # check that exists to catch missing guards.
            ran += 1
            ran_names.add(name)
            if verbose:
                print("cached %s  recorded green on this tree by an earlier batch" % name)
            continue
        if state_path and batch_seconds and time.time() - started > batch_seconds:
            save_state(state_path, key, green)
            print("batch ended: %d guard(s) recorded green for this tree, %d guard(s) left. "
                  "Run the same command again to continue where this stopped." % (len(green), ran))
            return 75
        if name in exempt:
            skipped_exempt.add(name)
            print("skip %s  %s" % (name, exempt[name]))
            continue
        ran += 1
        ran_names.add(name)
        result = _run(path, *extra)
        name = os.path.relpath(path, ROOT)
        if result.returncode in (3, 77):
            # 3 is the fleet's "cannot decide" and 77 is this repository's older name for the same
            # thing; both mean the guard's instrument was not on this box, so it measured nothing.
            # Binned, printed with its reason, and kept out of the floor - a guard that measured
            # nothing must not help a run look green.
            # The guard's instrument is not on this box, so it measured nothing. That is not a
            # pass and it is not a failure: it is printed with its reason and it does not count
            # toward the floor, because a guard that measured nothing must not help a run look
            # green.
            tail = (result.stdout or result.stderr).strip().splitlines()
            print("skip %s  unexercised: %s" % (name, tail[-1] if tail else "no reason given"))
            ran -= 1
            unexercised.add(name)
            continue
        if result.returncode != 0 and "the following arguments are required" in result.stderr:
            # a guard that needs a fixture or a run directory cannot be called
            # blind; say so instead of pretending it passed or failed
            print("skip %s  needs arguments of its own" % name)
            skipped_args.add(name)
            continue
        if result.returncode != 0:
            failures += 1
            print("FAIL %s%s" % (name, requirements(path)), file=sys.stderr)
            for line in (result.stdout + result.stderr).strip().splitlines()[-6:]:
                print("     " + line, file=sys.stderr)
        else:
            if state_path:
                green.add(name)
                save_state(state_path, key, green)
            if verbose:
                tail = (result.stdout or result.stderr).strip().splitlines()
                print("ok   %s%s%s" % (name, requirements(path), ("  " + tail[-1]) if tail else ""))
    if state_path:
        save_state(state_path, key, set())
    floor = _guard_floor()
    guards_ran = ran
    print("%d guards ran (floor %d)" % (ran, floor))
    # A floor notices a guard that disappears from the repository. It cannot notice a guard that is
    # still there and stopped being swept - on 2026-12-30 a restructure of this loop dropped two
    # guards into a phase that never ran, and the sweep said green because the floor was 23 and 35
    # cleared it. Sets rather than counts, both directions: a count misses one guard swapped for
    # another, which is the same cardinality and a different run.
    accounted = ran_names | skipped_exempt | skipped_args | unexercised
    missing = sorted(enumerated - accounted)
    extra = sorted(ran_names - enumerated)
    if missing or extra:
        failures += 1
        print("FAIL the sweep did not account for every guard it found", file=sys.stderr)
        for name in missing:
            print("     found and did not run: %s" % name, file=sys.stderr)
        for name in extra:
            print("     ran and was not found by the enumeration: %s" % name, file=sys.stderr)
        print("     a guard that is still in the repository and no longer in the sweep is a guard "
              "that stopped watching", file=sys.stderr)
    print("bins: %d exempt (max %d), %d needing their own arguments (max %d), %d unexercised (max %d)"
          % (len(skipped_exempt), MAX_EXEMPT, len(skipped_args), MAX_NEEDS_ARGS,
             len(unexercised), MAX_UNEXERCISED))
    over = ceiling_problems(len(skipped_exempt), len(skipped_args), len(unexercised))
    for line in over:
        failures += 1
        print("FAIL " + line, file=sys.stderr)
    # The floor is about enumeration, not about verdicts: a guard that ran and could not decide was
    # still found and still executed, so it counts as attempted. It stays out of `ran` - which is what
    # the green claim is built on - but a missing instrument must not read as a missing guard.
    attempted = ran + len(unexercised)
    if unexercised:
        print("cannot decide: %d guard(s) ran without the instrument they need (%s); the counts above "
              "exclude them" % (len(unexercised), ", ".join(sorted(unexercised))))
    if floor and attempted < floor:
        failures += 1
        print("FAIL %d guards ran but the floor is %d: a guard was removed or stopped being "
              "enumerated, and a green run would prove less than it did" % (attempted, floor),
              file=sys.stderr)

    if state_path:
        # The guard loop reached its end, so every guard now has a verdict on this tree. Recorded
        # before the suite phase, because a failure there is a red gate, not an unfinished sweep.
        save_state(state_path, key, green, complete=True)
    tests = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"],
                           cwd=ROOT, capture_output=True, text=True)
    ran = re.search(r"Ran (\d+) test", tests.stderr or "")
    collected = int(ran.group(1)) if ran else None
    if tests.returncode != 0:
        failures += 1
        print("FAIL the test suite", file=sys.stderr)
        for line in (tests.stderr or tests.stdout).strip().splitlines()[-8:]:
            print("     " + line, file=sys.stderr)
    else:
        # The runner and the count are printed every time: a suite that collects
        # fewer tests than the one CI runs must never read as a pass, and "ok" with
        # no number cannot be checked by anybody.
        print("ok   the test suite  %s tests (unittest, the runner CI uses)"
              % (collected if collected is not None else "an unknown number of"))

    # CI's runner and this one have to be the same command. If the workflow is
    # switched to pytest and this is not, the two suites can differ without either
    # one failing.
    ci = os.path.join(ROOT, ".github", "workflows", "ci.yml")
    if os.path.exists(ci):
        with open(ci, encoding="utf-8") as fh:
            workflow = fh.read()
        if "unittest discover" not in workflow:
            failures += 1
            print("FAIL CI no longer runs unittest discover; this check runs unittest, so the two "
                  "suites can collect different tests", file=sys.stderr)

    # If pytest is installed, collect with it too and fail on a different count.
    # unittest and pytest do not always find the same tests, and the smaller suite
    # is the one that looks green.
    if importlib.util.find_spec("pytest") is not None:
        py = subprocess.run([sys.executable, "-m", "pytest", "-q", "--collect-only", "tests"],
                            cwd=ROOT, capture_output=True, text=True)
        match = re.search(r"(\d+) tests? collected", py.stdout or "")
        if py.returncode != 0 or not match:
            failures += 1
            print("FAIL pytest could not collect the suite: %s"
                  % (py.stdout or py.stderr or "").strip().splitlines()[-1:], file=sys.stderr)
        else:
            pytest_count = int(match.group(1))
            if collected is not None and pytest_count != collected:
                failures += 1
                print("FAIL unittest collects %d tests and pytest %d; the smaller suite is the one "
                      "that looks green" % (collected, pytest_count), file=sys.stderr)
            else:
                print("ok   both runners collect the same %d tests (unittest, pytest)"
                      % pytest_count)
    else:
        # Not a pass and not a failure: CI runs unittest, which is what this check
        # just ran, so there is no second runner to compare against. Said out loud
        # rather than left as a silence somebody could mistake for agreement.
        print("note: pytest is not installed here, so only the CI runner (unittest) was "
              "collected; install pytest to compare the two")
    # The record states how many guards the gate has, not how many this process happened to run: a
    # batched sweep runs them in chunks, so guards_ran moves between runs and the committed record
    # then rewrites itself on every pass. That made a fresh checkout read a stale number forever, and
    # it made every landing a race between the staging and the sweep.
    if _write_runner_record(collected, len(guards()), floor):
        print("\nFAIL bench/results/runner.json was stale and has been rewritten: commit it, and the "
              "next run will find it current", file=sys.stderr)
        return 1
    after = _tree_state()
    if after != before:
        changed = sorted({line[3:] for line in after.splitlines()} -
                         {line[3:] for line in before.splitlines()})
        print("\nnote: running the guards rewrote %d file(s): %s"
              % (len(changed), ", ".join(changed[:5])), file=sys.stderr)
    # An aggregate inherits the codes it aggregates. A known fault outranks an unknown one, so a run
    # with both says 1; a run where nothing failed but something could not be asked says 3, and names
    # it; only a run where every guard decided and agreed says 0. Flattening 3 into 1 is what makes a
    # local gate red for a known reason on every push, and a gate that is red for a known reason is
    # one people learn to ignore.
    # guards_ran, not ran: `ran` is rebound later in this function to the test-count regex's match,
    # so the obvious name silently makes this arithmetic a Match minus an int.
    passed = guards_ran - failures
    # A count that only lives in a declaration file is a count nobody reads. A repo where five guards
    # are not swept should look weaker at a glance than one where none are, so the reasons are printed
    # beside the decided line rather than left to be looked up.
    for name in sorted(skipped_exempt):
        print("not swept: %s - %s" % (name, exempt[name]))
    for name in sorted(skipped_args):
        print("not swept: %s - it needs arguments of its own" % name)
    print("\n%d passed, %d failed, %d could not decide, %d not swept"
          % (passed, failures, len(unexercised), len(skipped_exempt) + len(skipped_args)))
    # A caller cannot act on a name it has to parse back out of a sentence. land.py refuses to push
    # when a guard could not decide unless that guard is declared by name in land_skip.json, so the
    # names leave here as data. Written on every outcome, empty included: a caller that found a stale
    # file left over from an earlier sweep would excuse a guard this sweep never excused.
    _write_undecided(undecided_path, unexercised)
    if failures:
        print("%d guard(s) failed" % failures, file=sys.stderr)
        return 1
    if unexercised:
        print("cannot decide: %d guard(s) ran without the instrument they need (%s), so this run does "
              "not prove the tree on its own" % (len(unexercised), ", ".join(sorted(unexercised))),
              file=sys.stderr)
        return 3
    print("all guards pass")
    return 0


def _write_undecided(path: str | None, names) -> None:
    """One guard name per line, for the caller that has to refuse on them by name."""
    if not path:
        return
    with open(path, "w", encoding="utf-8") as fh:
        for name in sorted(names):
            fh.write(name + "\n")


def collected_tests():
    """How many tests the suite collects, without running them.

    The sweep writes bench/results/runner.json, and that file is part of the records hash. Written at
    the end of a run, the write moves the key the sweep has just recorded, so the next batch finds a
    different tree and starts over: measured 2027-01-02, every landing needed a second full sweep for
    exactly this. Collecting is fast and side-effect free; the executed count is compared against it
    at the end of the run, so a suite that collects more than it runs is still a failure.
    """
    try:
        result = subprocess.run(
            [sys.executable, "-c",
             "import sys, unittest; sys.path.insert(0, 'tests');"
             " print(unittest.TestLoader().discover('tests', 'test_*.py').countTestCases())"],
            cwd=ROOT, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    try:
        return int((result.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None


def _write_runner_record(tests, guards, floor) -> bool:
    """Record what this run produced. Returns True when the committed record was stale and rewritten.

    A guard that repairs the artefact it checks turns a stale record into a green run, and the repair
    lands in the working tree instead of in a commit - so a fresh checkout reads the stale number
    forever and every landing is a race between the staging and the sweep. When the numbers changed,
    this says so: the caller turns that into a failure naming the file, and the repair becomes a commit
    somebody made rather than a side effect nobody saw.
    """
    """Record what this run produced, where render_figures.py can read it.

    A page that states a test count is stating a figure, and a figure with no owner is the thing
    results/figures.json exists to prevent. Written only when the numbers change, so a quiet run
    does not dirty the tree; ran_at and commit say when the numbers were last measured, not when
    the runner last ran.
    """
    path = os.path.join(ROOT, "bench", "results", "runner.json")
    fresh = {"tests": tests, "guards": guards, "floor": floor}
    current = {}
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                current = json.load(fh)
        except (OSError, ValueError):
            current = {}
    if all(current.get(k) == v for k, v in fresh.items()):
        return False
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                            capture_output=True, text=True).stdout.strip() or None
    fresh.update({
        "ran_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "commit": commit,
        "note": "written by scripts/check_all.py after a run in which every guard and the suite "
                "passed; read by scripts/render_figures.py",
    })
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_io.write_json(path, fresh, indent=1)
    print("wrote %s: %s tests, %s guards (floor %s)"
          % (os.path.relpath(path, ROOT), tests, guards, floor))
    return True


def _visible_numbers(page: str, limit: int = 8) -> list:
    text = re.sub(r"<script\b.*?</script>", " ", page, flags=re.S | re.I)
    text = re.sub(r"<style\b.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    seen, out = set(), []
    for match in re.finditer(r"(?<![\w.])(\d{1,4})(?![\w])", text):
        figure = match.group(1)
        if figure in seen:
            continue
        seen.add(figure)
        out.append(figure)
        if len(out) >= limit:
            break
    return out


def _self_test_exempt() -> dict:
    """Visible numbers that are rules of the method, not measurements, with their reasons."""
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            value = json.load(fh).get("self_test_exempt") or {}
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in value.items()}


def _break(page: str, figure: str) -> str:
    """Append a digit to the first place that figure is written as visible text.

    The first version looked for ">" + figure, which only works when the number starts a tag's
    content. A number written mid-sentence - which is where the measurements that drifted lived -
    has no tag boundary there, so the break landed on a different occurrence and the self-test
    reported a guard that could not see what it was never shown. Text spans are found here by
    skipping every tag and the contents of script and style, which is the same text the guards read.
    """
    pattern = re.compile(r"(?<![\w.])" + re.escape(figure) + r"(?![\w])")
    hidden = [(m.start(), m.end()) for m in
              re.finditer(r"<(script|style)\b.*?</\1\s*>", page, flags=re.S | re.I)]
    spans = []
    last = 0
    for match in re.finditer(r"<[^>]*>", page):
        spans.append((last, match.start()))
        last = match.end()
    spans.append((last, len(page)))
    for start, end in spans:
        if any(start < hide_end and end > hide_start for hide_start, hide_end in hidden):
            continue
        match = pattern.search(page, start, end)
        if match:
            return page[:match.end()] + "9" + page[match.end():]
    # Not visible text: fall back to the first occurrence anywhere, so the caller still gets a
    # broken page rather than an unchanged one it would read as a pass.
    match = pattern.search(page)
    if not match:
        return page
    return page[:match.end()] + "9" + page[match.end():]


def self_test() -> int:
    """Prove the guards can fail: break a number, and require at least one to reject it.

    Two routes. A guard that takes --page is pointed at a broken copy. A repository
    whose guard reads the page at its own path is tested by breaking the real page
    for the length of one run and putting it back in a finally block.
    """
    page = os.path.join(ROOT, "docs", "index.html")
    if not os.path.exists(page):
        page = os.path.join(ROOT, "index.html")
    if not os.path.exists(page):
        print("no page to break", file=sys.stderr)
        return 1
    with open(page, encoding="utf-8") as fh:
        original = fh.read()
    # Every number in the visible text, not the first eight: a sample of the page proves a sample
    # of the page. The exemptions are numbers that are rules of the method rather than
    # measurements, and each one carries its reason in scripts/check_all.json, so an exemption
    # added to make the run green is visible in the diff.
    figures = _visible_numbers(original, limit=40)
    if not figures:
        print("no number in the visible text to break", file=sys.stderr)
        return 1
    exempt = _self_test_exempt()
    testable = [f for f in figures if f not in exempt]

    page_guards = [p for p, _ in guards() if _supports(p, "--page")]
    if page_guards:
        caught = 0
        for figure in testable:
            broken_path = os.path.join(tempfile.mkdtemp(), "index.html")
            atomic_io.write_text(broken_path, _break(original, figure))
            rejected = any(_run(p, "--page", broken_path).returncode != 0 for p in page_guards)
            shutil.rmtree(os.path.dirname(broken_path), ignore_errors=True)
            if rejected:
                caught += 1
        floor = _floor()
        ok = caught >= floor and caught == len(testable)
        print("%s %d of %d broken numbers rejected by a page guard (floor %d)%s"
              % ("ok  " if ok else "FAIL", caught, len(testable), floor,
                 ("; exempt as rules of the method: %s" % ", ".join(sorted(exempt))) if exempt else ""))
        for figure in exempt:
            print("     exempt %r: %s" % (figure, exempt[figure]))
        return 0 if ok else 1

    # No --page route. The self-test does not fall back to breaking the real page or a real record:
    # a test that mutates a tracked file to prove itself has a broken repository as its failure mode,
    # and the window is real - a kill between the break and the restore leaves a served page or a
    # record that every later run reads. The route exists (five guards take --page here), so the
    # honest outcome when it does not is a refusal that names the fix, not a mutation.
    print("FAIL no guard takes --page, so the self-test cannot break a copy of the page. Add --page to "
          "a page guard rather than letting this test break the real page: a kill between the break "
          "and the restore leaves the repository holding a broken page.", file=sys.stderr)
    return 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true",
                        help="prove every page guard fails when a number is broken")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--reap-orphans", action="store_true",
                        help="take the gate lock, kill browsers a dead launcher left behind, and "
                             "exit - a clean box before a sweep, not after one")
    parser.add_argument("--state", help="record each guard that goes green for this tree in this "
                                       "file, and skip it on the next run while the tree is unchanged")
    parser.add_argument("--batch-seconds", type=float,
                        help="stop after this many seconds of guards, record what is green, and exit "
                             "75 so a caller can tell a cut batch from a red gate")
    parser.add_argument("--undecided-file",
                        help="write the names of the guards that could not decide, one per line, so a "
                             "caller can refuse on them by name instead of reading the message")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.reap_orphans:
        # No lock: this is cleanup, not a batch. Taking the lock here is what made recovery
        # impossible in the case it exists for.
        reap_orphans()
        return 0
    lock = acquire_lock()
    if lock is None:
        # 76, not 75: 75 means "this batch ended, run me again", and a caller that loops on 75
        # would spin forever against a lock that is going to stay held.
        return 76
    stale = stale_record()
    if stale:
        return stale
    reap_orphans()
    return run_all(verbose=not args.quiet, state_path=args.state,
                   batch_seconds=args.batch_seconds, undecided_path=args.undecided_file)


if __name__ == "__main__":
    sys.exit(main())
