---
plan_format: ainish/plan/v1
slug: context-field-review
date: 2026-12-21
status: done
branch: fix/context-field-review
worktree: ../ainish-coder-wt-fieldfix
task_record: .agents/tasks/2026-12-21-18-context-tooling-field-review.md
operator: operator
---

# Plan: Fix Real-World Context Precision Defects Found in Field Review

## 1. Problem

Live field testing of `ainish-coder --context` (`6abf3f3f3`) surfaced 5 real-world precision gaps missed by coarse recall checks: wrong snippet window (`L921` instead of `.agents/jobs/`), false-positive callers on test scripts and prose strings, `task_mode` hijacked by filename substrings (`pqc` in `test-pqc-dist.sh`), `AGENTS.md` self-echo from `rules` in `deploy_rules_sync.sh`, mid-identifier symbol truncation, and `uv run` startup latency overhead.

## 2. Anchor Facts

- All 5 precision defects and wrapper latency reproduced live on `6abf3f3f3` — documented in `.agents/tasks/2026-12-21-18-context-tooling-field-review.md`.

## 3. Plan

### Goals

- Sliding-window IDF snippet centering with boosted `.agents/<dir>/` tokens (`scaffold.py`).
- Real call-site regex matching + skip callers for test files (`scaffold.py`).
- Strip path tokens before `classify_task_mode()` and `wants_contract` (`scaffold.py`, `engine.py`).
- Query/proximity-ranked symbol outlines with whole-symbol truncation (`scaffold.py`, `engine.py`).
- Direct `python3` fast-path for stdlib-only verbs in `bin/ainish-context`.
- Precision assertions (`mode_ok`, `line_ok`, `caller_fp`, `agents_echo`) in `scripts/bench-context.py`.

## 4. Clarifications

- **Selected:** Prioritize real-world precision over coarse recall scores — **asked:** operator.

## 5. Todos

- [x] **T1** Fix snippet centering, caller matching, path-stripped intent, and symbol ranking in `src/context/scaffold.py`.
- [x] **T2** Strip paths in `wants_contract` and stop mid-symbol truncation in `src/context/engine.py`.
- [x] **T3** Add `python3` fast-path in `bin/ainish-context`.
- [x] **T4** Expand `scripts/bench-context.py` with precision checks for both live field-review prompts.
- [x] **T5** Verify 7/7 precision benchmark, 119/119 Python tests, `opsec-gate.mjs`, and ship PR.

## 6. Verification

- `python3 scripts/bench-context.py` — 7/7 `mode_ok=True line_ok=True fp=0 echo=False`.
- `python3 -m unittest` across all 9 suites — 119/119 passed.
- `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD` — PASS.

## 7. Open Decisions

None.
