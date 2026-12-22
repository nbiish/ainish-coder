---
plan_format: ainish/plan/v1
slug: consolidate-and-gate-refresh
date: 2026-12-22
status: implementing
branch: chore/consolidate-and-gate-refresh
worktree: ../ainish-coder-wt-consolidate
task_record: .agents/tasks/2026-12-22-00-consolidate-and-gate-refresh.md
operator: operator
---

# Plan: Deterministic Consolidation Sweep & Gate Status Refresh

## 1. Problem

41 aged coordination files across `.agents/{memories,comms,tasks,suggestions,plans}` await consolidation beyond the 3 newest originals per folder, and `.agents/rag/gate-status.json` is stale at `a984b3d`.

## 2. Anchor Facts

- `--context-consolidate --dry-run` on `15fcb413e` verified 3 protected originals per folder and planned deterministic rollups across all 5 folders.
- `.agents/comms/2026-12-19-team.md` on `main` had zero entries below `</PROTOCOL>` and was removed.

## 3. Plan

### Goals

- Run `./bin/ainish-coder --context-consolidate` inside this worktree and inspect all 5 generated `consolidates.*.md` digests.
- Verify fail-closed source provenance, zero OpSec findings, and all Python tests pass.
- Ship via PR, merge, sync `windows-128gb`, and refresh `gate-status.json` on `main`.

## 4. Clarifications

- **Selected:** Execute housekeeping pass requested by operator — **asked:** operator.

## 5. Todos

- [ ] **T1** Run deterministic `./bin/ainish-coder --context-consolidate`.
- [ ] **T2** Inspect digests, verify OpSec gate and Python unit tests.
- [ ] **T3** Commit, push, open PR, merge, sync `windows-128gb`, and refresh `gate-status.json`.

## 6. Verification

- `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`
- `python3 scripts/bench-context.py`
- `./bin/ainish-context gate --summary` (on `main` after merge)

## 7. Open Decisions

None.
