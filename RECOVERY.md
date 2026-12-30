# When git says an object is corrupt

This workspace pauses and restarts; a git write in flight when it does lands truncated. Three times on
2026-12-29/30 that produced one of these, always mid-push or mid-stash:

```
error: file .git/objects/pack/pack-<id>.pack is not a GIT packfile
fatal: loose object <sha> (stored in .git/objects/xx/...) is corrupt
error: inflate: data stream error (unknown compression method)
error: unable to unpack <sha> header
```

None of them means the history is wrong. One object on disk is short.

## What to do, in this order

1. `git cat-file -e HEAD^{tree}` and confirm the tree is there. `git status` should be clean.
2. `git fetch origin` - this rewrites the truncated object from the remote.
3. `git rebase origin/main` if your branch and the remote have diverged.
4. `git push origin main`.
5. `git fsck --connectivity-only` - it must exit 0 and report **no missing or corrupt object**.

Do **not** `git reset --hard`, do not re-clone over the working tree, and do not force-push. None of
those is needed for a short object, and each one risks work that the fetch would have saved.

`git fsck` after an amend will also print **dangling** commits and blobs. That is normal: nothing
references them and they cost nothing. Dangling is not damage. Do not prune them for tidiness - a prune
is irreversible, and tidiness is not a reason to run one.

## The stale rebase directory

If the truncation lands on `.git/rebase-merge/head-name`, the next `git rebase` refuses to start because
a rebase appears to be in progress, and `git rebase --abort` warns that it cannot read that file and
leaves the directory behind. Confirm the tree is clean and `HEAD` is the commit you already made - then
delete `.git/rebase-merge`, which holds rebase state and never your work, and rebase normally.

The rule behind that: after a corruption, check for leftover state before believing the next git command
failed for its own reasons. A clean tree plus "your branch and origin/main have diverged" plus no
"rebase in progress" line is a stale directory, not a conflict.

## Do not use `git stash` here

Two of the three occurrences were a `git stash pop`. The trigger is the pause and a write in flight, and a
stash is simply another write; the same applies to rebase and to any other command that writes objects.
Copy anything uncommitted to `/tmp` before touching the index instead - it is the copy a stash was making
anyway, and it survives a restart.

## What the guards do about it

`scripts/check_worktree_matches_index.py` names this fault as this fault: when `git cat-file --batch`
cannot read an object, it prints "a git object on disk is corrupt or short" and the recovery above,
rather than reporting a file whose content differs. Two different facts printed as one sends a reader
looking for a changed file while the fault is a short object on disk.
