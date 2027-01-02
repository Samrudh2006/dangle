#!/usr/bin/env python3
"""Run every guard's own self-test, because none of them ran unless a person typed the flag.

Five guards carry a --self-test that proves the guard can fail: a tampered page for
check_build_identity, a decimal counted twice for check_landing_numbers, a limit naming a test that
does not exist for check_limits_backed, a sentence crediting an agent for check_no_agent_names, and
46 and 28 offered as a partition of 66 for check_page_prose. check_all.py --self-test breaks a figure
and requires a page guard to reject it, which proves the page guards can fail; it does not run any of
these, so the self-tests were a mechanism nobody ran - decoration, one level down.

Two things make this an equality rather than a count:

  * a scripts/check_*.py that advertises --self-test and is not declared here fails the run, so a new
    guard cannot be added and quietly skipped;
  * a declared entry whose flag has disappeared fails the run, so the table cannot grow stale in the
    other direction either.

And the declaration is more than a list of names: each entry records the fault that self-test was
seen to fail on. This script can only prove exit 0 - whether a self-test is capable of failing is
proven when it is written, and a table that only said "exit 0" would move the decoration one level
up rather than remove it.

    python3 scripts/check_self_tests.py
    python3 scripts/check_self_tests.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import os
import subprocess
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

FLAG = "--self-test"

# Guards in the gate whose failure branch nothing in this repository has ever taken. A guard that runs
# and passes has never executed the code that prints FAIL, so its green means "no fault found", not
# "this can find one". The number is the honest state on 2026-12-30 and the only acceptable change is a
# smaller one: adding a guard with no case raises it and fails this run.
ACCEPTANCE_ONLY_MAX = 0  # 2027-01-01: 14 measured. Guards whose chosen case asserts only that the
# guard accepts a good input. They are exercised - the case runs and passes - but nothing has shown them
# refuse, and the census used to print them as "proved able to fail by a unit test that ran here", which
# was a stronger claim than the measurement. This number only goes down: writing a case that asserts a
# refusal, or teaching the census to recognise the assertion style it cannot read yet.
NO_CASE_MAX = 0  # 2027-01-01: 0 measured. check_section_visuals was the last one; its case is 12 cases in tests/test_section_visuals_case.py, and 7 of them fail against the guard as it stood before that landing, so the case found the fault rather than agreeing with the guard.

# Guards with no case that has made them fail, each with the instrument that makes the case expensive.
# A declaration is a claim and the instrument has to be on the box for the claim to mean anything: the
# browser the guard drives is looked for, and an exemption whose browser is missing fails the run rather
# than excusing the guard. A false exemption is worse than a broken guard, because a broken guard fails
# and a false exemption protects nothing while reading as honest.
#
# Corrected 2027-01-01. The comment here used to say these guards are excused "because this environment
# cannot run what they need", and that was not true: all three ran green here in about 15 s each
# (check_console_offline 3 scenarios, check_grid_display 40 grids, check_theme_control 20 behaviours), and
# they found Chrome with /usr/bin stripped from PATH and CHROME_BIN pointed at nothing. What the rule
# actually tests is that the browser exists, and what the exemption actually says is that a case for
# these has to drive one - which is a worklist item, not an impossibility.
EXEMPT = {}
EXEMPT_MAX = 0  # 2027-01-01: the three browser guards have cases now - the layout and offline
               # decisions are functions of the measurement, and the theme guard is driven against
               # a palette with no control on it. Nothing is exempt from having a case.
MARKER = "seen to fail on"
# A case that asserts a refusal. The census prints "proved able to fail by a unit test", and a case
# that only asserts the guard accepts a good page has not proved that. This is a text match, so it is
# a floor rather than a proof: a case can assert a refusal and still be wrong, but a case with none of
# these cannot have seen the guard refuse anything.
# The styles this repository actually uses to assert a refusal, measured 2027-01-01 by reading the
# cases the first version could not see: assertEqual(code, 1, "...guard accepted..."), assertTrue(found,
# "...was accepted"), assertNotEqual(code, 0), assertIn("FAIL", printed), assertRaises. A pattern set
# that misses a style does not make the case weaker - it makes this number wrong, and wrong in the
# direction that invents work.
REFUSAL_ASSERT = re.compile(r"assertNotEqual\s*\(\s*[^)]*,\s*0|assertNotIn|assertRaises|"
                            r"assertIn\s*\(\s*[\"']FAIL|assertGreater|assertTrue\s*\(\s*"
                            r"(?:problems|failures|out|printed|lines|found|code\s*!=\s*0)|"
                            r"assertEqual\s*\(\s*[^,]+,\s*[1-9]|assertNotEqual\s*\(\s*\w+\s*,\s*0|"
                            r"expect_refusal")
# Names that say the case expects a refusal. "no_" and "never" were here and were wrong: they match
# "test_no_declarations_is_accepted", a control case, which then outranked the refusal cases in the same
# file by sort order. Measured 2027-01-01 - check_land_skips was reported as acceptance-only while it
# held nine cases, six of them refusals.
REFUSAL_NAME = re.compile(r"refus|reject|fail|broken|stale|missing|wrong|absent|over_|under_|"
                          r"too_|not_|without|is_red", re.I)

# script -> the fault its self-test was seen to fail on. Every entry is a proof that was watched,
# not a hope: the fault is named, and the guard's own output names it too.
DECLARED = {
    "scripts/check_build_identity.py":
        "seen to fail on a page edited without regenerating docs/build.json, which reports STALE",
    "scripts/check_landing_numbers.py":
        "seen to fail on a decimal counted twice (25 and 25.8 for one rate) and on a record whose "
        "buckets no longer add up to its total",
    "scripts/check_limits_backed.py":
        "seen to fail on a limit naming a test that does not exist",
    "scripts/check_page_complete.py":
        "seen to fail on a page whose closing </html> was cut off, a page under its size floor, a page "
        "with no floor recorded, and a writer that opens its target with a plain \"w\"",
    "scripts/check_no_agent_names.py":
        "seen to fail on a sentence that credits a task agent with producing a record",
    "scripts/check_page_stamp.py":
        "seen to fail on a header that states a 1.2 s delay, the delay's number written a second time, the "
        "net scheduled twice, a second route to the same timer, a net that reveals without asking what is "
        "on screen, a class no stylesheet reads, and the old name finishAll left in the file",
    "scripts/check_page_prose.py":
        "seen to fail on 46 and 28 offered as a partition of 66 hosts, and on a sentence whose "
        "record moved",
}


def advertising() -> list:
    """Every guard script that offers the flag, found rather than listed."""
    out = []
    for path in sorted(glob.glob(os.path.join(ROOT, "scripts", "check_*.py"))):
        name = os.path.relpath(path, ROOT).replace(os.sep, "/")
        if name in ("scripts/check_all.py", "scripts/check_self_tests.py"):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                source = fh.read()
        except OSError:
            continue
        # The flag as argparse registers it, not as prose mentions it: check_chart_numbers.py names
        # "--self-test" in a docstring line about check_all, and a substring search demanded a
        # declaration for a guard that has no self-test at all. Quoted, and followed by a comma,
        # means it is an option rather than a sentence.
        if re.search(r"[\"']%s[\"']\s*[,)]" % re.escape(FLAG), source):
            out.append(name)
    return out


def declaration_problems(found: list, declared: dict) -> list:
    out = []
    for name in found:
        if name not in declared:
            out.append("%s offers %s and is not declared here, so its self-test would never run"
                       % (name, FLAG))
    for name, note in declared.items():
        if name not in found:
            out.append("%s is declared here but no longer offers %s - the flag was removed and this "
                       "table still claims the proof" % (name, FLAG))
        if not note.strip() or MARKER not in note:
            out.append("%s is declared with no fault recorded beside it; every entry says what it "
                       "was %s" % (name, MARKER))
    return out


def buckets_add_up(gate: int, *buckets: int) -> bool:
    """A census must add up to its denominator, or its total is a number nobody can act on."""
    return sum(buckets) == gate


def guard_census() -> tuple:
    """(proved by a self-test that ran, named by a unit test, no case at all) for every guard in the gate.

    The three groups are different claims and are printed as such. "Proved" means a self-test ran in this
    sweep and the guard refused its planted fault. "Named" means a test exists that mentions the guard -
    it is a case, and it is not run here, so it is reported as existing rather than as proved. "No case"
    is the group that matters: nothing anywhere has ever made those guards fail.

    Where this looks, and the one shape that hides a case from it.

    It reads every tests/*.py, keeps the files whose text names the guard's module (import, attribute
    use, or the script's path), and then requires the same name inside the class body that holds the
    test method. A case that imports the guard under an alias - `import check_x as guard` - names
    nothing the census can see, and was reported as "no case" on 2027-01-02 while sitting in the tree
    passing five cases. Import the module under its own name.
    """
    import check_all
    tests = {path: open(path, encoding="utf-8").read()
             for path in glob.glob(os.path.join(ROOT, "tests", "*.py"))}
    proved, named, nocase, exempt, accepts_only = [], [], [], [], []
    for guard, _extra in check_all.guards():
        name = os.path.basename(guard)
        with open(guard, encoding="utf-8") as fh:
            source = fh.read()
        if re.search(r"[\"']%s[\"']\s*[,)]" % re.escape(FLAG), source):
            proved.append(name)
            continue
        # The guard is named by its module or by its file: a case that says `import check_live` and
        # calls check_live.compare has named the guard as surely as one that writes "check_live.py".
        # Matching only the file name made a case that imports the module invisible - measured
        # 2026-12-31, when check_checkout_bytes had five passing cases and the census still counted it
        # as unproved. A word boundary keeps check_live from matching check_live_something.
        stem = name[:-3] if name.endswith(".py") else name
        # Names it, and then uses it. A bare mention is not a case: measured 2027-01-01, the census
        # counted a land-gate case as proof for check_nightly_freshness and for check_live because the
        # guard's name appeared in a declaration string it passed around. The block has to import the
        # module, call something on it, or name the script's path.
        # Four shapes, all of them a case using the guard rather than naming it: importing the
        # module, calling something on it, passing the module to a helper, or handing its path to a
        # subprocess. A quoted "check_x.py" in a list of example names matches none of them, which is
        # the false positive this replaced.
        escaped = re.escape(stem)
        # The shapes that use the guard: importing the module, calling something on it, passing the
        # module to a helper, or handing a quoted bare module name to a function - the loader idiom,
        # load("check_a11y"). Measured 2027-01-01, when six real cases in test_guard_fail_cases.py
        # were invisible to the census.
        #
        # `check_x\.(?!py\b)` is not decoration. Without it the call shape matched the file name:
        # check_nightly_freshness.py contains check_nightly_freshness followed by a dot, so any prose
        # that mentioned the script counted as a call on the module.
        use_shapes = (
            r"\bimport\s+" + escaped + r"\b"
            r"|(?<![\"'])\b" + escaped + r"\.(?!py\b)"
            r"|(?<![\"'])\b" + escaped + r"\s*[,)]"
            r"|[\"']" + escaped + r"[\"']\s*\)")
        # A fifth shape, naming the script's path, discovers cases but does not prove one. It cannot
        # tell a subprocess from data: the land-gate case holds {"scripts/check_nightly_freshness.py"}
        # and hands the same string to land.canon, which names the guard without ever running it, and
        # it outranked the guard's own three cases. A path-shaped case is used only when no case uses
        # the module itself.
        # Composed rather than sliced: the first draft cut two characters off the end of use_shapes to
        # splice the fifth shape in, which left the closing bracket escaped and made the whole pattern
        # match nothing but an import - ten guards whose cases use the loader idiom lost their case.
        # Measured 2027-01-01, and the census said "no case" for all ten.
        strong_use = re.compile("(?:" + use_shapes + ")")
        names_it = re.compile("(?:" + use_shapes + r"|scripts[/\\\"',\s]+" + escaped + r"\.py)")
        # Every case that names the guard, not the first one found. Taking the first was a defect of
        # its own: files open with a control case, so the census ran `test_the_real_page_is_accepted`
        # for check_section_visuals and called the guard proved by a case that only shows it accepts a
        # good page. Measured 2027-01-01.
        blocks = []
        for path, text in tests.items():
            if not names_it.search(text):
                continue
            # A test method's id carries its class: "test_figures.py::Figures::test_..." is a case,
            # "test_figures.py::test_..." is a path pytest cannot find. The class is the last one
            # declared before the method.
            for match in re.finditer(r"\n    def (test_\w+)", text):
                block_start = match.start()
                block_end = text.find("\n    def ", block_start + 1)
                block = text[block_start:block_end if block_end != -1 else len(text)]
                before = text[:block_start]
                classes = list(re.finditer(r"\nclass (\w+)", before))
                cls = classes[-1].group(1) if classes else ""
                # The class counts as part of the case. A test class loads its guard in setUp and
                # hands it to a helper, so the method body names nothing: measured 2027-01-01, the two
                # page-weight refusal cases in tests/test_guard_fail_cases.py were invisible while the
                # class docstring said which guard they were about. Assertions are still read from the
                # method alone, so a sibling method's refusal cannot stand in for this one.
                # The class body, and only the class body: running to the end of the file made every
                # class in a shared test module look like every other one, so the census attributed
                # test_a_flattened_grid_is_refused (a layout case) to check_console_offline, because
                # the module imports both guards. Measured 2027-01-01, from the probe naming the wrong
                # case for a guard.
                context = block
                if classes:
                    class_start = classes[-1].start()
                    next_class = text.find("\nclass ", class_start + 1)
                    context = text[class_start:next_class if next_class != -1 else len(text)]
                if not names_it.search(context):
                    continue
                rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
                title = match.group(1)
                case = "%s::%s::%s" % (rel, cls, title) if cls else "%s::%s" % (rel, title)
                blocks.append((case, title, block, bool(strong_use.search(context))))
        hit = ""
        if blocks:
            # The case that has to run is the one that asserts a refusal: a control case proves the
            # guard accepts a good input, which is not the claim the census prints. Refusal first,
            # by name and by assertion, and the control case only when there is nothing else.
            # A case that uses the module outranks one that only names its path, and within each
            # group a refusal beats a control case. Measured 2027-01-01: the path-only land-gate case
            # was chosen for check_nightly_freshness over the guard's own three cases, and the probe
            # could not make the guard fail through it.
            scored = sorted(blocks, key=lambda b: (not b[3],
                                                  not REFUSAL_NAME.search(b[1]),
                                                  not REFUSAL_ASSERT.search(b[2])))
            hit = scored[0][0]
            if not REFUSAL_ASSERT.search(scored[0][2]):
                accepts_only.append((name, hit))
        if name in EXEMPT:
            exempt.append((name, hit))
        else:
            (named if hit else nocase).append((name, hit))
    # The named group is run, not read: an assertion inside a helper is invisible to a text search, and
    # a case that exists but was never executed is the same decoration one level up. A case that fails
    # is reported as a failure rather than as a case.
    proved_by_test, failing, acceptance_only = [], [], []
    for name, case in named:
        path, _, rest = case.partition("::")
        done = subprocess.run([sys.executable, "-m", "pytest", "%s::%s" % (path, rest), "-q"],
                              capture_output=True, text=True, cwd=ROOT, timeout=120)
        (proved_by_test if done.returncode == 0 else failing).append((name, case))
    acceptance_only = [(name, case) for name, case in proved_by_test
                       if any(n == name for n, _ in accepts_only)]
    return proved, named, nocase, proved_by_test, failing, exempt, acceptance_only


def run_problems(declared: dict) -> list:
    out = []
    for name in sorted(declared):
        path = os.path.join(ROOT, name)
        if not os.path.exists(path):
            continue  # the declaration check reports it
        done = subprocess.run([sys.executable, path, FLAG], capture_output=True, text=True, cwd=ROOT)
        if done.returncode != 0:
            detail = (done.stdout + done.stderr).strip().splitlines()
            out.append("%s %s exited %d: %s" % (name, FLAG, done.returncode,
                                                detail[-1] if detail else "no output"))
    return out


def self_test() -> int:
    """The declaration check has to refuse both directions, or it only proves the list is long."""
    found = ["scripts/check_a.py"]
    if not any("not declared here" in line for line in declaration_problems(found, {})):
        print("self-test: a guard offering the flag and absent from the table was accepted")
        return 1
    if not any("no longer offers" in line
               for line in declaration_problems([], {"scripts/check_b.py": MARKER + " a broken number"})):
        print("self-test: a declared entry whose flag disappeared was accepted")
        return 1
    if not any("no fault recorded" in line
               for line in declaration_problems(["scripts/check_c.py"], {"scripts/check_c.py": ""})):
        print("self-test: an entry with no fault recorded beside it was accepted")
        return 1
    if declaration_problems(["scripts/check_d.py"],
                            {"scripts/check_d.py": MARKER + " a broken number"}):
        print("self-test: a correct declaration was refused: %s"
              % declaration_problems(["scripts/check_d.py"],
                                     {"scripts/check_d.py": MARKER + " a broken number"})[0])
        return 1
    if buckets_add_up(42, 7, 6, 29, 0) is False:
        print("self-test: buckets that add to the gate were refused")
        return 1
    if buckets_add_up(42, 7, 6, 29, 1):
        print("self-test: a census that does not add to the gate was accepted")
        return 1
    print("self-test: a census whose buckets add to the gate is accepted, and one that does not is "
          "refused")
    print("self-test: an undeclared guard, a vanished flag and a note with no fault are refused, and "
          "a correct declaration is accepted")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true",
                    help="check that the declaration rule refuses both directions, then run the table")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    found = advertising()
    problems = declaration_problems(found, DECLARED) + run_problems(DECLARED)
    if problems:
        for line in problems:
            print("  FAIL " + line)
        return 1
    print("ok   %d guard(s) offer %s, every one is declared with the fault it was %s, and every one "
          "passes" % (len(found), FLAG, MARKER))
    proved, named, nocase, proved_by_test, failing, exempt, acceptance_only = guard_census()
    import shutil
    for name, (_why, evidence) in EXEMPT.items():
        if not shutil.which(evidence):
            print("  FAIL %s is exempt because it %s, and %r is not on this machine - the exemption "
                  "is a claim with nothing behind it" % (name, _why, evidence))
            return 1
    import check_all
    gate = len(check_all.guards())
    counted = len(proved) + len(proved_by_test) + len(nocase) + len(failing) + len(exempt)
    if not buckets_add_up(gate, len(proved), len(proved_by_test), len(nocase), len(failing),
                          len(exempt)):
    # A census must add up to its denominator. On 2026-12-30 this printed 45 for a gate of 42 - the
    # three guards whose tests assert inside a helper were counted in two buckets - and the fault was
    # visible in every run to anyone who added the numbers, which nobody did. The sum is asserted here
    # so the next version cannot print a total that disagrees with itself.
        print("  FAIL the census counts %d guard(s) and the gate runs %d: %d proved by a self-test, %d "
              "proved by a test, %d with no case, %d failing - the buckets do not add to the gate"
              % (counted, gate, len(proved), len(proved_by_test), len(nocase), len(failing)))
        return 1
    for name, case in failing:
        print("  FAIL %s: the case %s that names it does not pass, so it is not a proof that the guard "
              "can fail" % (name, case))
    print("guards: %d in the gate - %d proved able to fail by a self-test that ran, %d proved by a unit "
          "test that ran here, %d exempt with their evidence checked, %d with no case at all (cap %d)"
          % (len(proved) + len(proved_by_test) + len(nocase) + len(failing) + len(exempt), len(proved),
             len(proved_by_test), len(exempt), len(nocase), NO_CASE_MAX))
    if len(exempt) > EXEMPT_MAX:
        print("  FAIL %d guard(s) are exempt, over the ceiling of %d: an exemption added without "
              "arguing for the ceiling is how a worklist becomes a skip list"
              % (len(exempt), EXEMPT_MAX))
        return 1
    if len(acceptance_only) > ACCEPTANCE_ONLY_MAX:
        print("  FAIL %d guard(s) are proved only by a case that asserts acceptance, over the ceiling "
              "of %d: %s" % (len(acceptance_only), ACCEPTANCE_ONLY_MAX,
                             ", ".join(name for name, _ in acceptance_only[:6])))
        return 1
    if nocase:
        # Named, because a number a person cannot act on is a number they stop reading.
        print("note: %d guard(s) have no case that uses them: %s"
              % (len(nocase), ", ".join(name for name, _ in nocase)))
    if acceptance_only:
        # Named, printed, and not a failure: the case runs and passes, so the guard is exercised; what
        # is missing is a case that asserts it refuses. A number that goes down only by writing those.
        print("note: %d guard(s) are proved by a case that asserts only that the guard accepts a good "
              "input: %s" % (len(acceptance_only),
                             ", ".join(name for name, _ in acceptance_only[:8])))
    if len(nocase) > NO_CASE_MAX:
        print("  FAIL %d guard(s) have no case that has ever made them fail, over the cap of %d: %s"
              % (len(nocase), NO_CASE_MAX, ", ".join(name for name, _ in nocase[:6])))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
