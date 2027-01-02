# Task — Single-Source Step-by-Step Iteration, Masters Council Sprawl Guards & System Cleanup

- date: 2027-01-02
- hour: 05
- status: done
- branch: chore/single-source-iteration-and-sprawl-guards
- merged_pr: https://github.com/nbiish/ainish-coder/pull/102
- merge_commit: 28e2d9502
- plan: .agents/plans/2027-01-02-05-single-source-iteration-and-sprawl-guards.md
- scope: AGENTS.md, llms.txt, .gitignore, bin/ainish-coder, bin/security_gate.py, .github/workflows/license-sync.yml, .agents/llms.txt, .agents/templates/worktree-merge.md, .agents/templates/plan.md, .agents/templates/llms.txt, .agents/context-harness/EXPERIENCE.md, .agents/context-harness/sim.json, .agents/context-harness/SIM.md, .agents/canonical/, src/context/index.py, src/context/scaffold.py, src/context/invariants.py, src/context/verify.py, src/context/collective.py, src/context/engine.py, src/machine_sync.sh, src/machine_watch.sh, src/machine_link.sh, src/deploy_rules_sync.sh, src/skills_selection.sh, src/deploy_agents.sh, src/context/tests/test_index.py, src/context/tests/test_invariants.py, src/context/tests/test_verify.py, scripts/test-machine-sync.sh, scripts/test-machine-watch.sh, scripts/test-pqc-dist.sh
- compat: Managed worktree state container (`~/.local/state/ainish-coder/worktrees/` on POSIX, `%LOCALAPPDATA%\ainish-coder\worktrees\` on Windows) and `cleanup --sweep` are strictly additive; existing `cleanup --delete-merged` and `--machine-sync --branches` remain supported for 90 days; rollback via `git revert <merge-sha>` restores prior behavior.
- budget: Zero new network or LLM spend; pure-stdlib Python + POSIX shell; frozen Pareto benchmark baseline (`.agents/rag/bench-baseline.json`) preserved within token caps (`utility_per_1k_tokens >= baseline`).

## Objective

Eliminate structural causes of worktree, branch, PR, registry, and backup sprawl identified by a 2-round 5-Master Council deliberation (5-0 unanimous on V1-V7), enforce single-source step-by-step iteration (`Step N -> merge/close -> sweep -> Step N+1`), close stale PR #101 records, and consolidate aged `.agents/` folders.

## Phase 1 Merge Receipts (Dependabot Cargo PRs in `src/pqc-secrets`)

- PR #90 (`chrono` 0.4.44 -> 0.4.46): merged `ce55e32d2` at `2027-01-02T05:49:29Z` (14/14 checks green, remote branch deleted).
- PR #91 (`getrandom` 0.4.2 -> 0.4.4): merged `160c34302` at `2027-01-02T05:50:06Z` (14/14 checks green, remote branch deleted).
- PR #92 (`base64` 0.22.1 -> 0.23.1): merged `2584e3bea` at `2027-01-02T05:50:14Z` (14/14 checks green, remote branch deleted).
- PR #93 (`rpassword` 7.5.4 -> 7.5.5): merged `1e3619827` at `2027-01-02T05:50:19Z` (14/14 checks green, remote branch deleted).
- PR #94 (`serde` 1.0.228 -> 1.0.230): rebased via `@dependabot rebase`, merged `8e0647b50` at `2027-01-02T05:54:46Z` (14/14 checks green, remote branch deleted).
- Local `cargo test --manifest-path src/pqc-secrets/Cargo.toml`: 25/25 PASS.

## Masters Council Summary (5-0 Unanimous; Preserved Dissent Recorded)

- V1 (5-0 Option A): External managed state directory (`~/.local/state/ainish-coder/worktrees/<repo>-<hash8>/<slug>`) + `fswatch` active-worktree registration + defense-in-depth `/.worktrees/` in `.gitignore` and all 4 walkers (`index.py`, `scaffold.py`, `engine.py`, `security_gate.py`).
- V2 (5-0 PASS): `AGENTS.md` tightened in-place (`160/160` lines) to single-lane `Step N -> merge/close -> sweep -> Step N+1` (operator `parallel: true` opt-in); `bin/ainish-coder` now deploys `.agents/templates/worktree-merge.md`; replaced `chflags -R nouchg` with non-recursive 4-file canonical unlock.
- V3 (5-0 PASS): Option A recovery + `WORKTREE_HYGIENE` & `NO_STALE_MERGED_RECORDS` guards on `pr_merge` (never self-blocking `edit`), staged `.worktrees/` gitlink block, `STALE_MERGED_RECORD` in `orientation`/`verify`/`drift`, and fail-closed `ainish-context cleanup --sweep [--dry-run] [--json]`.
- V4 (5-0 PASS): Dropped unconditional `--branches` from `machine_watch.sh` and `machine_link.sh`; pruned stale `refs/remotes/<peer>/*`; gated explicit `--branches` with Stage 1 ancestry + Stage 2 offline squash-absorption (`commit-tree` + `git cherry`).
- V5 (5-0 PASS): Fail-closed `--rules <linked-worktree>` + hook no-op in `ainish-rules-sync`, worktree/temp pruning in `deploy_rules_sync.sh` (helpers placed below line 750) and `skills_selection.sh`, `cmp -s` dedup + ring cap (`5` per slug, `50` global) in `deploy_agents.sh`.
- V6 (5-0 PASS): Rolling `license-sync/canonical` branch + PR upsert + `concurrency:` + `timeout-minutes: 10` + `--force-with-lease` + static file allowlist eliminating shell interpolation.
- V7 (5-0 PASS): Closed stale PR #101 records, consolidated `.agents/` folders, refreshed `EXPERIENCE.md`/`llms.txt`/templates, added falsifying regression tests across all suites, and recorded signed SIM `P10`.
- Preserved Dissent: (1) Manual `--pull --branches` stays fail-closed on unmerged abandoned peer branches without distributed tombstones, and `cleanup --sweep` never auto-runs `-D` on unproven squash branches (Masters 5 & 7); (2) upstreaming `license-sync.yml` to `nbiish/license-for-all-works` stays a separate operator-approved repo step (Master 8).

## Rebuild Verdict

- rebuild_verdict: no-rebuild-needed
