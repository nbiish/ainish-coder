---
plan_format: ainish/plan/v1
slug: single-source-iteration-and-sprawl-guards
date: 2027-01-02
status: done
branch: chore/single-source-iteration-and-sprawl-guards
merged_pr: https://github.com/nbiish/ainish-coder/pull/102
merge_commit: 28e2d9502
worktree: ~/.local/state/ainish-coder/worktrees/ainish-coder-3375a3ff/single-source-iteration
task_record: .agents/tasks/2027-01-02-05-single-source-iteration-and-sprawl-guards.md
operator: nbiish
---

# Plan: Single-Source Step-by-Step Iteration, Masters Council Sprawl Guards & System Cleanup

## 1. Problem

Even after PR #97 (`SIM P4`) updated `AGENTS.md`, the repository and host accumulated 62 stale local branches, 53 stale `origin` branches (including 33 `license-sync/*`), 9 dead worktrees in `targets.txt`, 16 missing temp/test paths in `skills-selection.json`, 694 unbounded hourly `AGENTS.md` backups, and stale `in_progress`/`implementing` `.agents/` records. We need deterministic single-source step-by-step iteration with zero parent-directory sprawl, zero harness auto-discovery hazards, and zero zombie branch resurrection.

## 2. Anchor Facts

- `AGENTS.md` sits at the exact 160-line ceiling (`scripts/test-pqc-dist.sh:767-768,940-941`) and references `templates/worktree-merge.md`, which `bin/ainish-coder:305` omits from fleet deployment.
- `src/context/invariants.py:243` hardcodes sibling parent-dir `../<wt>`, while `llms.txt:142` documents third-party harness auto-discovery of `**/.agents/skills`, falsifying repo-local nested `.worktrees/`.
- `src/machine_watch.sh:240,261` and `src/machine_link.sh:243` pass `--branches` unconditionally while `src/machine_sync.sh:214-376,787-792` fetches without pruning and recreates any absent peer branch locally.
- `src/deploy_rules_sync.sh:706-712` and `src/skills_selection.sh:298-460` enroll linked worktrees and temp directories; `src/deploy_agents.sh:18-34,163-167` writes `AGENTS.md` backups with no dedup or retention cap.
- `.github/workflows/license-sync.yml:113-123` spawns a timestamped branch per run without `concurrency:`, `timeout-minutes:`, or safe `env:` variable passing.
- `src/context/engine.py:2705-2749` (`run_cleanup`) swallows errors via `except Exception: pass` and does not unlock/remove merged worktrees; `src/context/verify.py` has no `worktree_hygiene` check.
- `.agents/tasks/2026-12-30-21-windows-rules-sync-and-fleet-enrollment.md` and `.agents/plans/2026-12-30-21-windows-rules-sync-and-fleet-enrollment.md` remain `in_progress`/`implementing` after PR #101 merged at `7f0d75c58`.

## 3. Plan

### Goals

- Enforce single-source step-by-step iteration (`Step N -> merge/close -> sweep -> Step N+1`) in `AGENTS.md` (`<=160` lines), `.agents/templates/worktree-merge.md` (deployed fleet-wide), and deterministic code (`invariants.py`, `verify.py`, `engine.py`, `collective.py`).
- Move managed task worktrees to an isolated external state container (`~/.local/state/ainish-coder/worktrees/<repo>-<hash8>/<slug>` on POSIX, `%LOCALAPPDATA%\ainish-coder\worktrees\<repo>-<hash8>\<slug>` on Windows) while adding defense-in-depth `/.worktrees/` exclusions to `.gitignore` and all 4 internal walkers.
- Eliminate zombie branch resurrection in `machine_sync.sh`/`machine_watch.sh`/`machine_link.sh`, block linked-worktree and temp enrollment in `deploy_rules_sync.sh`/`skills_selection.sh`, bound `deploy_agents.sh` backups, and convert `.github/workflows/license-sync.yml` to a single hardened rolling branch.
- Close stale `.agents/` records, consolidate aged context folders, and pass all unit, dist, benchmark, security, OpSec, and signed SIM gates.

### Non-goals

- Do not bundle changes to the separate `nbiish/license-for-all-works` repo into this single-repo PR (tracked as a follow-up suggestion).
- Do not delete the external-drive parent cleanup archive (`2027-01-02-code-parent-cleanup.tar.gz`) or AI harness project/session caches (explicitly preserved by operator).

### Constraints and invariants

- `wc -l < AGENTS.md <= 160` and all required contract assertions in `scripts/test-pqc-dist.sh` remain green.
- Place new helpers in `src/deploy_rules_sync.sh` below line 750 so `scripts/bench-context.py:101` (`expected_line_range: (250, 750)`) remains unaffected.
- `compat:` window + rollback and `budget:` line recorded in the task record per `.agents/templates/masters.md`.

### Files and symbols

- `AGENTS.md`, `llms.txt`, `.agents/llms.txt`, `.agents/templates/{worktree-merge.md,plan.md,llms.txt}`, `.agents/context-harness/EXPERIENCE.md`, `.gitignore`, `bin/ainish-coder`
- `src/context/{index.py,scaffold.py,invariants.py,verify.py,collective.py,engine.py}` and `bin/security_gate.py`
- `src/{machine_sync.sh,machine_watch.sh,machine_link.sh,deploy_rules_sync.sh,skills_selection.sh,deploy_agents.sh}`
- `.github/workflows/license-sync.yml`
- `src/context/tests/{test_index.py,test_invariants.py,test_verify.py}`, `scripts/{test-machine-sync.sh,test-pqc-dist.sh}`

## 4. Clarifications

### 4.1 Worktree container and governance scope (Masters Council 5-0 Vote)

- **Question:** How should worktree containment, single-lane iteration, non-resurrection, registry guards, and CI rolling branches be implemented?
- **Selected:** Unanimous 5-0 Masters Council ruling — Option A external managed state dir (`~/.local/state/ainish-coder/worktrees/<repo>-<hash8>/<slug>`) + defense-in-depth `/.worktrees/` skip-lists; `AGENTS.md` `<=160` lines single-lane rule + deploy `worktree-merge.md`; fail-closed `cleanup --sweep` + `WORKTREE_HYGIENE`/`STALE_MERGED_RECORD` checks; drop `--branches` from watcher/link + two-stage merge/squash guard; fail-closed `--rules <linked-wt>` + hook no-op + backup dedup/cap; hardened rolling `license-sync/canonical` workflow.
- **Trade-off accepted:** Manual `--pull --branches` still fails closed on unmerged abandoned peer branches (no distributed tombstones), and `license-for-all-works` upstreaming stays a separate repo step.
- **asked:** operator + 5-Master Council (2-round cross-examination)

## 5. Todos

- [x] **T1** Update `AGENTS.md` (`<=160` lines), `bin/ainish-coder:305` (`worktree-merge.md` deploy), `.agents/` templates/docs/PR #101 closure, `llms.txt`, `EXPERIENCE.md`, and `.gitignore` + 4 internal walkers (`index.py`, `scaffold.py`, `engine.py`, `security_gate.py`).
  - from: §3 | done when: `wc -l < AGENTS.md <= 160` and all `.worktrees/` skip-lists present | verify: `bash scripts/test-pqc-dist.sh`
- [x] **T2** Harden `invariants.py`, `verify.py`, `collective.py`, and `engine.py` (Option A path helper, `WORKTREE_HYGIENE`, `STALE_MERGED_RECORD`, fail-closed `cleanup --sweep`, `folder_census` resolved suggestion rollup).
  - from: §3 | done when: all unit + negative tests pass | verify: `python3 -m unittest discover -s src/context/tests -p 'test_*.py'`
- [x] **T3** Fix `machine_sync.sh`, `machine_watch.sh`, `machine_link.sh`, `deploy_rules_sync.sh`, `skills_selection.sh`, `deploy_agents.sh`, and `.github/workflows/license-sync.yml`.
  - from: §3 | done when: two-peer non-resurrection, worktree refusal, backup cap, and rolling-branch tests pass | verify: `bash scripts/test-machine-sync.sh && bash scripts/test-machine-watch.sh && bash scripts/test-pqc-dist.sh`
- [x] **T4** Run `--context-consolidate`, re-seal `.agents/canonical/`, record SIM + task/COMMS/memory/suggestions, pass Pareto benchmark + security/OpSec/verify/drift gates, and open PR.
  - from: §3 | done when: all local and GitHub CI gates green | verify: `python3 scripts/bench-context.py --compare-baseline .agents/rag/bench-baseline.json`

## 6. Verification

- `bash scripts/test-pqc-dist.sh` — 100% PASS (including 160-line gate, `worktree-merge.md` deploy, worktree refusal, backup cap, rolling `license-sync.yml`).
- `bash scripts/test-machine-sync.sh && bash scripts/test-machine-watch.sh` — 100% PASS (including two-peer non-resurrection).
- `python3 -m unittest discover -s src/context/tests -p 'test_*.py'` — 100% PASS.
- `python3 scripts/bench-context.py --compare-baseline .agents/rag/bench-baseline.json` — `verdict=pass`.
- `ainish-coder --context-verify --base origin/main --json` and `ainish-coder --context-drift --json` — 0 blocking.
- `python3 bin/security_gate.py .` and `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD` — PASS.
- `./bin/ainish-context sim-validate --require-signed --json` and `python3 scripts/opsec/sim-gate.py --require-signed` — PASS.

## 7. Open Decisions

- None.
