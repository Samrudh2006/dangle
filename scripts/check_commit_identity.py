"""Every commit on this repository carries his identity and nothing else.

The rule is his: author *and* committer are Venkata Satya Samrudh Dwivedula
<samrudhdwivedula12@gmail.com>, with no agent, bot or tool name in either field.
It was broken twice by accident - once by a clone with no identity configured,
once by a co-author trailer - and both times it was caught by reading the commit
back rather than by anything in the repository.

This is that reading, in three places: a test that runs on every `python -m
unittest`, a CI step that runs on every push, and a pre-commit hook for a clone
that has `git config core.hooksPath .githooks`.

    python scripts/check_commit_identity.py                  # the last 50 commits
    python scripts/check_commit_identity.py --limit 500      # a longer history
    python scripts/check_commit_identity.py --staged-identity # what a commit would use now
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from typing import List, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

NAME = "Venkata Satya Samrudh Dwivedula"
EMAIL = "samrudhdwivedula12@gmail.com"

# Other names that are still him, each valid only with EMAIL below - the name check
# is separate from the email check, and the email check is unconditional, so a
# commit that uses one of these with any other address still fails.
#   Samrudh2006  the GitHub handle, which the web editor writes as the author name
#   Samrudh      his first name alone; seven commits on 25 Dec between 01:27 and
#                02:08 used it as the committer, in the same hours the sandbox was
#                committing under an identity nobody had set. It is his name and his
#                address, so it passes; it is here rather than widened further,
#                because the next variant after a first name is somebody else.
ALSO_HIS_NAMES = ("Samrudh2006", "Samrudh")

# GitHub's own web-flow identity, which is the committer on every pull-request
# merge made in the browser. It is the forge recording a merge, not a person or
# a tool taking credit for the work, and rewriting merge history to remove it
# would be a worse change than allowing it. Allowed as a committer only: an
# author line with this identity is still refused.
MERGE_COMMITTER = ("GitHub", "noreply@github.com")

# Names that mean something other than him wrote the commit. A word-boundary
# match, so "agent" in a subject line is fine and "Instinct Agent" is not.
FORBIDDEN_NAME = re.compile(r"\b(instinct|agent|claude|copilot|openai|anthropic|bot|gpt|llm)\b", re.I)


def identity_problems(name: str, email: str, role: str, ref: str = "") -> List[str]:
    """Everything wrong with one identity, as sentences a person can act on."""
    problems = []
    where = (" (%s)" % ref) if ref else ""
    if role == "committer" and (name.strip(), email.strip().lower()) == MERGE_COMMITTER:
        return problems
    if email.strip().lower() != EMAIL:
        problems.append(
            "%s email%s is %r, and every commit on this repository must be %s"
            % (role, where, email, EMAIL)
        )
    if FORBIDDEN_NAME.search(name or ""):
        problems.append(
            "%s name%s is %r, which names an agent or a bot; it must be %r"
            % (role, where, name, NAME)
        )
    if (name or "").strip() not in (NAME,) + ALSO_HIS_NAMES and not FORBIDDEN_NAME.search(name or ""):
        problems.append(
            "%s name%s is %r, and every commit on this repository must be %r or %s"
            % (role, where, name, NAME, " or ".join(repr(n) for n in ALSO_HIS_NAMES))
        )
    return problems


def history(limit: int = 0) -> List[Tuple[str, str, str, str, str]]:
    """(ref, author name, author email, committer name, committer email) per commit.

    limit=0 reads the whole history. The window this used to have - fifty commits -
    was exactly wrong for a long session: the commits that matter most are the ones
    a window stops reading. Three other lanes found older commits outside their
    windows on the same night.
    """
    args = ["git", "-C", ROOT, "log"] + (["-n", str(limit)] if limit else []) + \
        ["--format=%h%x00%an%x00%ae%x00%cn%x00%ce"]
    out = subprocess.run(args, capture_output=True, text=True)
    if out.returncode != 0:
        return []
    commits = []
    for line in out.stdout.splitlines():
        parts = line.split("\x00")
        if len(parts) == 5:
            commits.append(tuple(parts))
    return commits


class CannotCheck(Exception):
    """The history this check reads is not here, so it measured nothing.

    A refusal is not a verdict. Exit 1 says "a commit is wrong", which a harness acts on by
    reverting; exit 3 says "this check could not read what it needs", which a harness acts on by
    fetching. Measured 2026-12-31: in a --depth 1 clone this refused with exit 1 and a FAIL: prefix,
    so a sweep could not tell it from a red guard.
    """


def check_history(limit: int = 0) -> List[str]:
    problems: List[str] = []
    shallow = subprocess.run(["git", "-C", ROOT, "rev-parse", "--is-shallow-repository"],
                             capture_output=True, text=True)
    if shallow.stdout.strip() == "true" and not limit:
        raise CannotCheck("this is a shallow clone, so the whole history cannot be read. Fetch it "
                          "with --unshallow (CI sets fetch-depth: 0), or pass --limit to say which "
                          "commits you meant")
    commits = history(limit)
    if not commits:
        # No commits read is not a pass: it is a check that measured nothing, and saying "0 commits
        # read, every one is his" would be a right refusal carrying a nonsense number.
        raise CannotCheck("no commits could be read from this repository, so nothing was proved "
                          "about who wrote them")
    for ref, an, ae, cn, ce in commits:
        problems += identity_problems(an, ae, "author", ref)
        problems += identity_problems(cn, ce, "committer", ref)
    # A commit's author and committer are not the only places a name is stamped. A trailer is in the
    # message every `git log` prints, and an annotated tag carries a tagger that no commit check sees.
    problems += trailer_problems(ROOT, limit)
    problems += tag_problems(ROOT)
    return problems


# Trailers are part of the commit message and carry an identity of their own. The fleet rule of
# 2026-12-31: none at all, because a co-author line names somebody who did not commit and `git log`
# shows it to everyone who reads the history.
TRAILER = re.compile(r"^[ \t]*(co-authored-by|signed-off-by|co-developed-by|authored-by|"
                     r"reviewed-by|tested-by)[ \t]*:[ \t]*(.+)$", re.I | re.M)


def trailer_problems(repo: str, limit: int = 0) -> List[str]:
    """Any trailer on any commit, named by the commit it is on."""
    args = ["git", "-C", repo, "log"] + (["-n", str(limit)] if limit else []) + \
        ["--format=%h%x00%B%x01"]
    out = subprocess.run(args, capture_output=True, text=True)
    if out.returncode != 0:
        return []
    problems = []
    for block in out.stdout.split("\x01"):
        if not block.strip():
            continue
        ref, _, body = block.partition("\x00")
        ref = ref.strip().splitlines()[-1] if ref.strip() else "?"
        for match in TRAILER.finditer(body):
            who = match.group(2).strip()
            identity = re.match(r"^(.*?)\s*<([^>]*)>", who)
            name, email = (identity.group(1), identity.group(2)) if identity else (who, "")
            problems.append("commit %s carries a %s trailer naming %r: this history carries no "
                            "trailers at all, so nobody but him is credited on a commit"
                            % (ref, match.group(1), who))
            if email and identity_problems(name, email, "trailer", ref):
                pass  # already reported above with the trailer's own words
    return problems


def tag_problems(repo: str) -> List[str]:
    """Every annotated tag's tagger. A lightweight tag has none and needs nothing."""
    out = subprocess.run(["git", "-C", repo, "for-each-ref", "refs/tags",
                          "--format=%(refname:short)%00%(objecttype)%00%(taggername)%00%(taggeremail)"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        return []
    problems = []
    for line in out.stdout.splitlines():
        parts = line.split("\x00")
        if len(parts) != 4:
            continue
        name, kind, tagger, email = parts
        if kind != "tag":
            continue  # lightweight: the ref points straight at a commit, which is checked above
        problems += identity_problems(tagger, email.strip().strip("<>"), "tagger", "tag %s" % name)
    return problems


def staged_identity() -> List[str]:
    """What the next commit would record, before it is made.

    A clone where git cannot resolve an identity at all is the case that produced
    the first bad commit, so it is a problem rather than a reason to skip: git
    falls back to whatever the environment offers, and that fallback is what put
    a tool name on the author line. CI therefore sets the identity before it runs
    this, instead of this passing because nothing could be read.
    """
    problems = []
    for role, var in (("author", "GIT_AUTHOR_IDENT"), ("committer", "GIT_COMMITTER_IDENT")):
        out = subprocess.run(["git", "-C", ROOT, "var", var], capture_output=True, text=True)
        if out.returncode != 0:
            problems.append(
                "%s identity: git cannot resolve one in this clone, so a commit here would "
                "record whatever the environment falls back to. Set user.name and user.email "
                "to %s <%s>." % (role, NAME, EMAIL))
            continue
        # "Name <email> 1700000000 +0000"
        text = out.stdout.strip()
        match = re.match(r"^(.*?)\s*<([^>]*)>", text)
        if not match:
            continue
        problems += identity_problems(match.group(1), match.group(2), role, "about to be committed")
    return problems


def main(argv=None) -> int:
    global ROOT
    parser = argparse.ArgumentParser(description="fail when a commit is not his")
    parser.add_argument("--limit", type=int, default=0,
                        help="commits to read; 0 (the default) is the whole history")
    parser.add_argument("--repo", default=ROOT,
                        help="the repository to read (a case builds its own, with its own history)")
    parser.add_argument("--staged-identity", action="store_true")
    args = parser.parse_args(argv)
    ROOT = args.repo

    try:
        problems = staged_identity() if args.staged_identity else check_history(args.limit)
    except CannotCheck as exc:
        # Exit 3, no FAIL: prefix: this is not a verdict about a commit, it is a statement that the
        # check could not read what it needs.
        print("cannot check: %s" % exc, file=sys.stderr)
        return 3
    if problems:
        for problem in problems:
            print("FAIL: %s" % problem, file=sys.stderr)
        if args.staged_identity:
            print("\nSet it before committing:\n  git config user.name \"%s\"\n  git config user.email %s"
                  % (NAME, EMAIL), file=sys.stderr)
        return 1
    if args.staged_identity:
        print("identity ok: %s <%s>" % (NAME, EMAIL))
    else:
        commits = history(args.limit)
        scope = "the whole history" if not args.limit else "the last %d commits" % args.limit
        # The sentence says what was measured, not what was hoped for: GitHub's web-flow committer is
        # allowed on a merge, so a line claiming every committer is his would be false on four commits
        # here - and a false sentence beside a true check is how a reader learns to stop reading.
        web = [ref for ref, _an, _ae, cn, ce in commits
               if (cn.strip(), ce.strip().lower()) == MERGE_COMMITTER]
        tags = subprocess.run(["git", "-C", ROOT, "tag", "-l"], capture_output=True, text=True).stdout.split()
        print("%d commits read, %s: %s <%s> as author on every one, and as committer on every one "
              "except %d browser-made merge(s) GitHub stamped; %d trailer(s) anywhere; %d tag(s), "
              "and every annotated one carries his tagger"
              % (len(commits), scope, NAME, EMAIL, len(web), len(trailer_problems(ROOT, args.limit)),
                 len(tags)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
