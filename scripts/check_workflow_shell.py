#!/usr/bin/env python3
"""Every `run:` block in the workflows must be something a shell can execute.

A YAML parse accepts a run block that sh cannot run, so a workflow can be valid
YAML, green on the parser, and dead on the runner. On 2026-12-28 a step was written
with a nested heredoc whose terminator was indented; sh ends the heredoc at the
end of the file and runs the body as commands. That is the case this check exists
for: a fault a `bash -n` exit code alone would pass.

Two things this guard learned by being red on 2026-12-31, both of them about asking a
question rather than about the answer:

  * `bash` is not one program. On a Windows runner the first `bash` on PATH is the WSL
    launcher, which is not a shell over the checkout: it exits non-zero on any input and
    says why on the console rather than on the pipe, so the guard reported every block as
    broken with an empty reason. The shell is resolved and probed against a known-good
    script before any block is judged, and every message carries its path and version.
  * bash's own warning is not the evidence. macOS ships bash 3.2, which does not print the
    wording the case was keyed to and exits 0 on the indented terminator, so a guard that
    read bash's message passed the fault on that platform. The terminator is read from the
    script instead, and an appended syntax error proves the end of the block is swallowed.

    python3 scripts/check_workflow_shell.py
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Printed beside this guard's result by check_all, so a red CI leg says what the
# guard needed instead of leaving it to be inferred from which platforms failed.
REQUIRES = ("bash",)

def run_blocks(path):
    """Every `run:` block, read from the text.

    Deliberately not YAML-parsed: PyYAML is not a runtime dependency of the
    package, and a guard that passes when its parser is missing is the same hole
    it was written to close. The blocks in these workflows are literal `run: |`
    scalars or one-line `run:` commands, and both shapes are read here.
    """
    found = []
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    job = "?"
    index = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("- name:"):
            index += 1
        if line.startswith("  ") and not line.startswith("   ") and stripped.endswith(":") \
                and not stripped.startswith("-"):
            job = stripped[:-1]
        if stripped.startswith("run: |") or stripped == "run: |":
            indent = len(line) - len(line.lstrip())
            body = []
            i += 1
            while i < len(lines):
                nxt = lines[i]
                if nxt.strip() and (len(nxt) - len(nxt.lstrip())) <= indent:
                    break
                body.append(nxt)
                i += 1
            found.append((job, "block %d" % index, "\n".join(body) + "\n"))
            continue
        inline = None
        if stripped.startswith("run: ") and not stripped.startswith("run: |"):
            inline = stripped[len("run: "):]
        elif stripped.startswith("- run: ") and not stripped.startswith("- run: |"):
            inline = stripped[len("- run: "):]
        if inline is not None:
            found.append((job, "step %d" % index, inline + "\n"))
        i += 1
    return found


class Undecidable(Exception):
    """The guard could not ask a question it can answer: no bash here parses a known-good script."""


BASH_ENV = "DANGLE_BASH"
_chosen = {}
_usable = {}
_versions = {}


def candidates():
    """Every bash worth asking, in the order it is tried.

    `bash` on PATH is not automatically the shell this guard means. A Windows runner puts the WSL
    launcher (C:\\Windows\\System32\\bash.exe) on PATH, and that program is not a shell over the
    checkout: it exits non-zero on every input and writes its reason to the console, not to the pipe,
    which is how a guard ends up reporting every block as broken with nothing after the colon. The
    shell that runs a Windows `run:` block is Git Bash, so it is named rather than assumed.
    """
    seen = []
    override = os.environ.get(BASH_ENV)
    if override:
        seen.append(override)
    found = shutil.which("bash")
    if found:
        seen.append(found)
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                     os.environ.get("LOCALAPPDATA")):
            if not base:
                continue
            seen.append(os.path.join(base, "Git", "bin", "bash.exe"))
            seen.append(os.path.join(base, "Git", "usr", "bin", "bash.exe"))
            seen.append(os.path.join(base, "Programs", "Git", "bin", "bash.exe"))
    seen.extend(["/bin/bash", "/usr/bin/bash", "/usr/local/bin/bash"])
    ordered = []
    for path in seen:
        if path and path not in ordered:
            ordered.append(path)
    return ordered


def is_wsl_launcher(path):
    parts = [part.lower() for part in path.replace("\\", "/").split("/")]
    return len(parts) >= 2 and parts[-2] == "system32" and parts[-1].startswith("bash")


def write_lf(script):
    """A temp file with the bytes the runner would have: LF, never the platform's newline.

    Text mode on Windows turns every "\\n" into CRLF, and a shell script with CRLF is a different
    program: bash refuses lines that end in a carriage return. The fault looked like a broken guard.
    """
    fh = tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False, encoding="utf-8", newline="")
    try:
        fh.write(script)
    finally:
        fh.close()
    return fh.name


def probe(bash):
    """(usable, note) from asking the program to parse a script no shell can refuse."""
    path = write_lf("echo probe\n")
    try:
        done = subprocess.run([bash, "-n", path], capture_output=True, text=True)
    except (OSError, ValueError) as exc:
        return False, "cannot be executed: %s" % exc
    finally:
        os.unlink(path)
    if done.returncode == 0:
        return True, ""
    detail = (done.stderr or "").strip().splitlines()
    return False, ("exits %d on a script that is valid, and its stderr was %r"
                   % (done.returncode, detail[0] if detail else ""))


def version_of(bash):
    if bash in _versions:
        return _versions[bash]
    try:
        done = subprocess.run([bash, "--version"], capture_output=True, text=True)
        first = (done.stdout or "").strip().splitlines()
        told = first[0] if first else "reports no version"
    except (OSError, ValueError) as exc:
        told = "version unknown (%s)" % exc
    _versions[bash] = told
    return told


def resolve_bash(force=None):
    """(path, version) for a bash that parses a valid script, or Undecidable.

    A guard that judged run blocks with a program it had not identified would report the program's
    fault as the block's, which is a refusal that is not true.
    """
    if force is not None:
        if force not in _usable:
            _usable[force] = probe(force)
        usable, note = _usable[force]
        if not usable:
            raise Undecidable("%s %s" % (force, note))
        return force, version_of(force)
    if "chosen" in _chosen:
        return _chosen["chosen"]
    notes = []
    for path in candidates():
        if is_wsl_launcher(path):
            notes.append("%s is the WSL launcher, not a shell over this checkout" % path)
            continue
        if not os.path.exists(path):
            continue
        if path not in _usable:
            _usable[path] = probe(path)
        usable, note = _usable[path]
        if usable:
            _chosen["chosen"] = (path, version_of(path))
            return _chosen["chosen"]
        notes.append("%s %s" % (path, note))
    raise Undecidable("no bash here can parse a valid script: %s"
                      % ("; ".join(notes) if notes else "no candidate found"))


# A heredoc opener: `<<WORD`, `<<'WORD'`, `<<"WORD"`, `<<\WORD`, and `<<-` for a tab-stripped one.
# A herestring (`<<<`) is not a heredoc, and neither is `<<` inside a quoted string - both are read
# out of the way by code_of() below, because refusing a block that runs is worse than a miss.
HEREDOC = re.compile(r"(?<![<])<<(-?)(?!<)\s*(?:'([^']+)'|\"([^\"]+)\"|\\?([A-Za-z_][A-Za-z0-9_]*))")


def code_of(line):
    """The unquoted, uncommented part of a line."""
    out = []
    quote = None
    for char in line:
        if quote:
            if char == quote:
                quote = None
            continue
        if char in "'\"":
            quote = char
            continue
        if char == "#":
            break
        out.append(char)
    return "".join(out)


def heredoc_problems(script):
    """Every heredoc whose terminator is not a line of its own, read from the script.

    bash accepts an indented terminator, ends the heredoc at the end of the block and runs what
    follows as its body. Its warning text and its exit code both differ by version - bash 3.2 on
    macOS exits 0 and prints nothing this guard can match - so the terminator is read here instead
    of being asked about. The reading is the same on every platform.
    """
    lines = script.splitlines()
    problems = []
    index = 0
    while index < len(lines):
        match = HEREDOC.search(code_of(lines[index]))
        if not match:
            index += 1
            continue
        strip_tabs = bool(match.group(1))
        term = match.group(2) or match.group(3) or match.group(4)
        end = None
        for later in range(index + 1, len(lines)):
            line = lines[later].lstrip("\t") if strip_tabs else lines[later]
            if line == term:
                end = later
                break
        if end is None:
            indented = None
            for later in range(index + 1, len(lines)):
                if lines[later].strip() == term:
                    indented = later
                    break
            if indented is None:
                problems.append("heredoc %r opened on line %d has no terminator line at all, so the "
                                "rest of the block is its body" % (term, index + 1))
            else:
                problems.append("heredoc %r opened on line %d is closed on line %d only after "
                                "indentation, so it ends at the end of the block and what follows "
                                "runs as its body" % (term, index + 1, indented + 1))
            return problems
        index = end + 1
    return problems


def swallows_end(bash, script):
    """True when a syntax error appended to the block does not make bash refuse it.

    This is the version-independent half of the heredoc check. bash exits 0 on a block whose heredoc
    is closed only after indentation, so its exit code cannot see the fault; giving it something it
    must refuse turns the question into one exit status can answer. If bash still exits 0, the
    appended line was never read as code: everything after the heredoc went into its body.
    """
    if not script.endswith("\n"):
        script += "\n"
    path = write_lf(script + ";;\n")
    try:
        done = subprocess.run([bash, "-n", path], capture_output=True, text=True)
    finally:
        os.unlink(path)
    return done.returncode == 0


def check(script, bash=None):
    """Problems with one run block, or [] when bash parses it and its heredocs close."""
    chosen, version = resolve_bash(bash)
    where = "%s at %s" % (version, chosen)
    path = write_lf(script)
    try:
        result = subprocess.run([chosen, "-n", path], capture_output=True, text=True)
    finally:
        os.unlink(path)
    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()
        return ["bash -n failed (exit %d, %s): %s"
                % (result.returncode, where,
                   detail[0] if detail else
                   "and it wrote nothing to stderr; its stdout was %r"
                   % (result.stdout or "")[:200])]
    problems = heredoc_problems(script)
    if problems:
        return problems
    if swallows_end(chosen, script):
        return ["a syntax error appended to the block did not make bash -n fail, so the end of the "
                "block is swallowed: a heredoc whose terminator is not at the start of a line ends "
                "at the end of the block (%s)" % where]
    return []


def job_blocks(path: str):
    """(job name, lines) for each job in a workflow, without a YAML library.

    The guards run on a bare interpreter with no dependencies, so this reads the two levels of
    indentation the workflows actually use rather than pulling in a parser.
    """
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    jobs = []
    in_jobs = False
    current, body = None, []
    for line in lines:
        if line.strip() == "jobs:" and not line.startswith(" "):
            in_jobs = True
            continue
        if not in_jobs:
            continue
        if line and not line.startswith(" ") and line.strip():
            break
        if line.startswith("  ") and not line.startswith("   ") and line.rstrip().endswith(":"):
            if current:
                jobs.append((current, body))
            current, body = line.strip()[:-1], []
            continue
        if current:
            body.append(line)
    if current:
        jobs.append((current, body))
    return jobs


def job_rules(workflows):
    """Two standing rules about CI jobs, checked rather than remembered.

    Every job carries timeout-minutes: an unbounded job is one that hangs the queue rather than
    failing. And the termux job never writes to /tmp, because the container clock and the sandbox
    there are not the runner's.
    """
    problems = []
    for path in workflows:
        rel = os.path.relpath(path, ROOT)
        for name, body in job_blocks(path):
            text = "\n".join(body)
            if "timeout-minutes:" not in text:
                problems.append("%s: job %s has no timeout-minutes" % (rel, name))
            if name == "termux" and "/tmp" in text:
                problems.append("%s: the termux job writes to /tmp, which it must not" % rel)
    return problems


def main() -> int:
    workflows = sorted(glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml")))
    if not workflows:
        print("no workflow files found")
        return 1
    # The shell is resolved and probed before any block is judged. A guard that could not identify
    # its shell would report that shell's fault as the block's, and a refusal that is not true is
    # worse than a pass.
    try:
        bash, version = resolve_bash()
    except Undecidable as exc:
        print("cannot decide: %s" % exc)
        return 3
    total = 0
    # The job rules are failures too, not warnings: a guard that prints FAIL and exits 0 is the
    # shape this file exists to catch in other people's work.
    failures = list(job_rules(workflows))
    for path in workflows:
        for job_name, step_name, script in run_blocks(path):
            total += 1
            for problem in check(script, bash=bash):
                failures.append("%s: job %s, step %r: %s"
                                % (os.path.basename(path), job_name, step_name, problem))
    if failures:
        for line in failures:
            print("FAIL " + line)
        return 1
    print("%d run blocks in %d workflows parse under %s at %s, heredoc terminators included"
          % (total, len(workflows), version, bash))
    return 0


if __name__ == "__main__":
    sys.exit(main())
