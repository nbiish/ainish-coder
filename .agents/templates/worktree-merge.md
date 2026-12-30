# Worktree merge and cleanup

The procedure behind *Worktrees & Single-Main Iteration* in `AGENTS.md`. Work happens on one active
sibling worktree per iterative topic or chat; nothing is done until the PR either merges (with its
worktree and branches cleaned up and local `main` fast-forwarded) or is explicitly closed/abandoned
with a recorded reason.

## 1. Inventory before you touch anything

```bash
git worktree list --porcelain                       # every worktree and its branch
git for-each-ref --sort=committerdate --format='%(committerdate:iso8601) %(refname:short) %(objectname:short)' refs/heads/
git branch -vv --no-merged main                     # what main does not contain
gh pr list --state open                             # open PRs on origin
```

Record the list in the task record before merging or sweeping. A worktree that is not on it did not
get cleaned.

**Same-chat rule:** if you already have an open PR/worktree for the current topic or chat, push
follow-up commits to that SAME branch and PR — never cut a duplicate PR off `main` for iterative
work while the active PR is still open. Before cutting a *new* worktree for a new topic, sweep any
already-merged worktrees first.

## 2. Decide per worktree, by evidence — never by branch name

For each branch, gather four facts and write them down:

| Fact | Command | What it tells you |
|---|---|---|
| Commits main lacks | `git log --oneline main..<branch>` | empty = already absorbed; the branch is dead weight |
| Content diff | `git diff --stat main..<branch>` | what merging would actually change |
| Branch point | `git merge-base main <branch>` | how far behind the branch was cut |
| Activity dates | `git log -1 --format='%cI %aI' <branch>` and `git log -1 --format='%cI' main` | whether the work is newer than what `main` already has |

**The dating rule.** Compare the branch's newest commit date against the branch point, not against
today. If `<branch>`'s newest commit predates `main`'s tip *and* `main` has touched the same files since
the branch point, the branch is **stale**: its author has not seen the newer work. Merge `origin/main`
into `<branch>` (or rebase on a private solo branch), re-run all tests, push, wait for green CI, and
only then merge. Merging stale work over newer work silently reverts the newer side, and a green test
run on the stale tree proves nothing about the merged result.

Also check `git status -sb` inside each worktree for uncommitted work before removing it.

## 3. Order & operator-authorized PR merge close-out

Merge **oldest-first** (or dependency-first when a hotfix unblocks a feature PR). Never merge a PR
without green CI and explicit operator approval.

Once CI is green and the operator explicitly approves merging `<PR>`:

1. Merge via PR and delete the remote branch:
   ```bash
   gh pr merge <PR> --merge --delete-branch
   gh pr view <PR> --json number,state,mergedAt,mergeCommit   # read-back proof
   ```
2. Fast-forward the canonical `main` checkout and prove parity:
   ```bash
   git -C <main-repo> fetch origin --prune
   git -C <main-repo> pull --ff-only origin main
   git -C <main-repo> rev-parse HEAD origin/main              # must match identically
   ```
3. If another open PR depends on the merge, pull `origin/main` into that PR's branch, resolve
   conflicts by reading both sides (never `-X ours`/`-X theirs`), re-test, push, and wait for green CI
   before merging the next PR.
4. Append the merge receipt to the task record and today's COMMS ledger (branch, commit range,
   diffstat, merge commit, test result).

## 4. Clean up

Check for immutable canonical files before removing a worktree (`test-pqc-dist.sh` / rules protection
locks `.agents/canonical/` with `uchg` on macOS and `+i` on Linux, causing `git worktree remove` to
fail with `Operation not permitted`):

```bash
# macOS (only inside the literal worktree path being removed):
chflags -R nouchg <abs-worktree-path>/.agents/canonical 2>/dev/null || true
# Linux:
chattr -i <abs-worktree-path>/.agents/canonical/* 2>/dev/null || true

git worktree remove <abs-worktree-path>   # refuses if dirty — inspect before cleaning
git branch -d <branch>                    # refuses if unmerged — NEVER -D to get past it
git worktree prune
```

- A `remove` refusal: list what is dirty, decide commit-or-discard, then remove. Never `--force` without
  naming the file you are choosing to lose.
- A `branch -d` refusal: the branch is not merged. Go back to step 2 — do not delete it.
- Abandoning/closing a superseded PR on purpose is legitimate. Close the PR with a pointer to where
  its decisions landed, record `abandoned: <reason>` in the task record, remove the worktree, and
  leave the unmerged local branch untouched (abandoned branches are cheap; stray worktrees are not).
- Finish with `git worktree list` containing only `main` (plus any genuinely active in-progress topic)
  and `git status` clean on `main`.

## 5. Record

One entry per merge in the task record, and one lifecycle line in the daily COMMS ledger:

```
[<ISO8601>] merge | PR #<n> (<branch>) | <merge-sha> | +<ins>/-<del> across <n> files | tests: <result>
```

If two lanes touched the same file and you merged both, say which side won and why. The next agent reads
the record, not the reflog.

## Anti-patterns

- Cutting a brand-new PR off `main` for follow-up edits in the same chat while the prior PR is still open.
- Merging a PR without green CI or without explicit operator approval.
- Bypassing PR review with local `git merge` straight onto `main` when a PR workflow is active.
- Deleting a worktree to "clean up" before verifying its PR merged (or before unlocking `.agents/canonical/`).
- Leaving merged worktrees lying around on disk across sessions.
- Trusting CI on a stale branch instead of the updated branch after `main` moved.
