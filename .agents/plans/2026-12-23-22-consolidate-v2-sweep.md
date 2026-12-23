---
plan_format: ainish/plan/v1
slug: consolidate-v2-sweep
date: 2026-12-23
status: done
branch: chore/consolidate-v2-sweep
worktree: ../ainish-coder-wt-consolidate-v2
task_record: .agents/tasks/2026-12-23-22-consolidate-v2-sweep.md
operator: operator
---

# Plan: Live Evergreen `--context-consolidate` Sweep & Post-v2 Repo Cleanup

## 1. Problem

Following merge of PR #68 (`befc48b16`, Deterministic Context Compiler v2), `.agents/{memories,comms,tasks,plans}` have accumulated originals beyond the 3-newest cap and existing `consolidates.*.md` digests still mix dead-anchor legacy items (`src/rag/src/main.rs`, `src/rag/src/wiki.rs`, `bin/ainish-rag.exe`) inside active Warm sections.

## 2. Anchor Facts

- `src/context/evergreen.py` and `src/context/engine.py` (`consolidate_folder_deterministic`) now enforce 3-tier Hot/Warm/Cold partitioning and `[STALE-REF: missing <path>]` demotion into `## Archived / Stale` — established from `befc48b16`.
- `src/context/index.py` indexes full split `consolidates.*.md` sections/bullet groups and assigns `## Archived / Stale` to Cold Tier — established from `befc48b16`.

## 3. Plan

### Goals

- Run `ainish-coder --context-consolidate --dry-run`, then live `ainish-coder --context-consolidate` across `.agents/` folders to roll up aged records beyond the 3 newest originals per folder and demote dead-anchor entries into `## Archived / Stale`.
- Review every modified/generated digest, verify zero OpSec leaks (no local filesystem paths or secrets), verify `--context-digest --review`, `--context-verify`, Python test suite, benchmark, and `test-pqc-dist.sh`.
- Refresh `gate-status.json` (gitignored local cache), open PR, verify CI, merge cleanly, and remove worktree.

### Non-goals

- Do not alter `LICENSE`, `.agents/federation/` read-only ledgers, or `.agents/wiki/ledger.md`/`ledger.sig`.
- Do not unlink any of the 3 newest chronological originals per folder.

## 4. Clarifications

### 4.1 Operator Approval

- **Selected:** Proceed with cleanup, run live `--context-consolidate`, review the results, and merge.
- **asked:** operator

## 5. Todos

- [x] **T1** Merge PR #68, remove old worktree, clean stale local bundle/rag caches, and create `chore/consolidate-v2-sweep` worktree off `origin/main`.
- [x] **T2** Run `--context-consolidate --dry-run` and live `--context-consolidate`; inspect every written digest and `[STALE-REF]` demotion.
- [x] **T3** Verify `opsec-gate.mjs`, `python3 -m unittest discover -s src/context/tests`, `scripts/bench-context.py`, `scripts/test-pqc-dist.sh`, and `--context-verify`.
- [x] **T4** Commit, push, open PR, verify CI, merge into `main`, remove worktree, and prune merged local branches.

## 6. Verification

- `./bin/ainish-coder --context-consolidate --dry-run` and live `./bin/ainish-coder --context-consolidate`
- `./bin/ainish-coder --context-digest --review`
- `./bin/ainish-coder --context-verify`
- `python3 -m unittest discover -s src/context/tests`
- `python3 scripts/bench-context.py`
- `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`

## 7. Open Decisions

None.
