# Worktree Merge, Single-Lane Iteration, and Cleanup

The procedure behind *Worktrees & Single-Main Iteration* in `AGENTS.md`. Work happens **step-by-step from a single source**: **one active worktree and one open PR per repository** (`Step N -> merge/close -> sweep -> Step N+1`). Never open a concurrent lane while an agent PR or worktree is still open unless the operator explicitly authorizes a parallel lane (`parallel: true` and `parallel_reason:` in `.agents/plans/{date}-{HH}-{slug}.md`).

## 0. Containment Location (Zero Parent-Dir Sprawl & Zero Nested Discovery)

Place temporary task worktrees inside the managed external state directory — **never** in sibling `../<wt>` (pollutes parent directories) and **never** nested inside `${PWD}/.worktrees/` (third-party harnesses auto-discover `**/.agents/skills` and `**/AGENTS.md`):

- **macOS / Linux / WSL:** `${XDG_STATE_HOME:-$HOME/.local/state}/ainish-coder/worktrees/<repo>-<hash8>/<slug>`
- **Windows:** `%LOCALAPPDATA%\ainish-coder\worktrees\<repo>-<hash8>\<slug>`

Compute `<hash8>` as the first 8 hex chars of `sha256(<canonical-repo-abs-path>)` so two clones with the same basename never collide. Before cutting Step N+1, run `ainish-context cleanup --sweep` and `git fetch origin --prune`.

## 1. Inventory before you touch anything

```bash
git worktree list --porcelain                       # every worktree and its branch
git for-each-ref --sort=committerdate --format='%(committerdate:iso8601) %(refname:short) %(objectname:short)' refs/heads/
git branch -vv --no-merged origin/main              # what origin/main does not contain
gh pr list --state open                             # open PRs on origin
```

Record the list in the task record before merging or sweeping. A worktree that is not on it did not get cleaned.

**Same-lane rule:** if an active worktree/PR is open for this repository, push follow-up commits to that SAME branch and PR — never cut a duplicate PR off `main`. Before cutting a *new* worktree for Step N+1, finish or close Step N and sweep its worktree and branch first.

## 2. Decide per worktree, by evidence — never by branch name

For each branch, gather four facts and write them down:

| Fact | Command | What it tells you |
|---|---|---|
| Commits main lacks | `git log --oneline origin/main..<branch>` | empty = already absorbed; the branch is dead weight |
| Content diff | `git diff --stat origin/main..<branch>` | what merging would actually change |
| Branch point | `git merge-base origin/main <branch>` | how far behind the branch was cut |
| Activity dates | `git log -1 --format='%cI %aI' <branch>` and `git log -1 --format='%cI' origin/main` | whether the work is newer than what `main` already has |

**The dating rule.** Compare the branch's newest commit date against the branch point, not against today. If `<branch>`'s newest commit predates `main`'s tip *and* `main` has touched the same files since the branch point, the branch is **stale**: its author has not seen the newer work. Merge `origin/main` into `<branch>` (or rebase on a private solo branch), re-run all tests, push, wait for green CI, and only then merge.

Also check `git status -sb` inside each worktree for uncommitted work before removing it.

## 3. Order & operator-authorized PR merge close-out

Merge **oldest-first** (or dependency-first when a hotfix unblocks a feature PR). Never merge a PR without green CI and explicit operator approval.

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
3. Update the task record and plan frontmatter (`status: done` with merge SHA) and append the merge receipt to today's COMMS ledger before starting Step N+1.

## 4. Clean up (Fail-Closed & Non-Recursive)

Prefer the deterministic sweeper first:

```bash
ainish-context cleanup --sweep --dry-run    # preview merged worktrees & branches
ainish-context cleanup --sweep              # unlock canonical files, remove clean merged worktrees, delete strictly-merged branches (-d), prune
```

If sweeping manually, **never** run recursive `chflags -R` (a symlink inside a worktree can escape `-R`). Unlock only the 4 regular canonical files inside the literal worktree path, rejecting symlinks:

```bash
for f in AGENTS.md AGENTS.md.sha256 AGENTS.sig AGENTS.threshold.sig; do
  p="<abs-worktree-path>/.agents/canonical/$f"
  [ -f "$p" ] && [ ! -L "$p" ] && { chflags nouchg "$p" 2>/dev/null || chattr -i "$p" 2>/dev/null || true; }
done

git worktree remove <abs-worktree-path>   # refuses if dirty — inspect before cleaning
git branch -d <branch>                    # refuses if unmerged — NEVER auto-`-D`
git worktree prune
```

- A `remove` refusal: list what is dirty, decide commit-or-discard, then remove. Never `--force` without naming the file you are choosing to lose.
- A `branch -d` refusal: verify whether the branch was squash-merged (`mb=$(git merge-base origin/main <branch>); sq=$(git commit-tree <branch>^{tree} -p "$mb" -m _); git cherry origin/main "$sq"` -> leading `- ` proves exact net-patch absorption). Never run `-D` automatically; report unproven/conflict-edited branches for explicit operator approval.
- Abandoning/closing a superseded PR on purpose is legitimate: close the PR with a pointer to where its decisions landed, record `abandoned: <reason>` in the task record, remove the worktree, and delete the branch only on operator confirmation.
- Finish with `git worktree list` containing only `main` (unless the operator authorized a named parallel lane) and `git status` clean on `main`.

## 5. Record

One entry per merge in the task record, and one lifecycle line in the daily COMMS ledger:

```
[<ISO8601>] merge | PR #<n> (<branch>) | <merge-sha> | +<ins>/-<del> across <n> files | tests: <result>
```

## Anti-patterns

- Cutting a new worktree/PR for Step N+1 while an agent PR/worktree is still open without explicit operator `parallel: true` opt-in.
- Creating worktrees in `../` (parent-directory clutter) or nested inside `${PWD}/.worktrees/` (third-party harness `**/.agents/skills` auto-discovery).
- Running `chflags -R` across a worktree path or running `git branch -D` unattended.
- Running `ainish-coder --rules` inside a disposable linked worktree (refused by `deploy_rules_sync.sh`).
- Merging a PR without green CI or explicit operator approval, or leaving merged worktrees/branches behind across sessions.
