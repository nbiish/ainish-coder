---
plan_format: ainish/plan/v1
slug: context-scaffold-and-benchmark
date: 2026-12-21
status: done
branch: feat/context-scaffold-and-benchmark
worktree: ../ainish-coder-wt-scaffold
task_record: .agents/tasks/2026-12-21-01-context-scaffold-and-benchmark.md
operator: operator
---

# Plan: Deterministic Model-Floor Context Scaffold, Blast-Radius Map, Prompt-Injection Scrubber & Benchmark

## 1. Problem

Lower-capability, fallback-router, and offline local models fail on real engineering tasks not because of syntax, but because of five scaffolding gaps: missed invariants, search thrashing, missing blast-radius/test discovery, weak task decomposition, and indirect prompt-injection susceptibility. Our live audit on `7cf480c87` confirmed four concrete gaps in `ainish-coder --context`: extensionless paths (`bin/ainish-coder`) are missed; direct file matches show lines 1-24 headers instead of matching code/symbols; owning tests and callers are omitted; and `status: resolved` artifacts dominate unrelated prompts.

## 2. Anchor Facts

- `run_context_command()` in `src/context/engine.py` uses `route_local(task)`, runs offline with zero LLM calls, and emits `orientation` + `retrieval` — established from `7cf480c87`.
- On `"Add a new CLI flag --verify-strict to bin/ainish-coder"`, `bin/ainish-coder` was not returned — established from live run on `7cf480c87`.
- On `"Explain how machine_sync.sh handles PQC federation envelopes and how to test it"`, `src/federation_pqc.py`, `scripts/test-machine-sync.sh`, and `src/context/tests/test_federation_pqc.py` were omitted — established from live run on `7cf480c87`.
- `2026-12-19-23-context-tooling-live-audit.md` (`status: resolved`) appeared as a top hit on all 3 unrelated prompts — established from live run on `7cf480c87`.

## 3. Plan

### Goals

- Add a zero-dependency module `src/context/scaffold.py` providing task-mode classification, extensionless + extensioned path lookup, term-density focused snippet extraction with symbol outline, reverse caller + owning test + DOX chain discovery, indirect prompt-injection/bidi scrubbing, task-conditioned execution `scaffold` section, and deterministic `context_sha256` envelope digest.
- Wire `scaffold.py` cleanly into `src/context/engine.py` plus demote `resolved`/`superseded`/`retired` coordination artifacts in `graph_retrieve()`.
- Add `scripts/bench-context.py` producing reproducible JSON + table metrics (before/after baseline on `7cf480c87` vs enhanced harness) suitable for graduate-level context-engineering evaluation.
- Update `generate_wiki()` (`05-research-and-intelligence.md`) so the wiki records the offline model-floor scaffolding architecture and benchmark harness.

### Non-goals

- Zero LLM calls, zero network calls, zero external dependencies in the context path.
- Do not modify `.agents/federation/` PQC exchange, `.agents/canonical/`, `.agents/audit/`, Eighth Fire ceremony docs, or `.scrolls*`.

## 4. Clarifications

### 4.1 Module boundary

- **Selected:** Place new scaffolding/discovery/scrubber/digest logic in `src/context/scaffold.py` (pure stdlib) with minimal wiring in `src/context/engine.py`.
- **asked:** resolved from code (keeps `engine.py` clean and unit-testable in isolation)

## 5. Todos

- [x] **T1** Create `scripts/bench-context.py` and capture baseline metrics on `origin/main` (`7cf480c87`).
- [x] **T2** Implement `src/context/scaffold.py` (task mode, path resolver, focused snippets + symbols, callers/tests/DOX discovery, injection/bidi scrubber, execution scaffold, `context_sha256`).
- [x] **T3** Wire `scaffold.py` and `resolved` status demotion into `src/context/engine.py` and update `generate_wiki()`.
- [x] **T4** Add `src/context/tests/test_scaffold.py`, run full Python suite + `scripts/test-pqc-dist.sh` + `scripts/bench-context.py` + `opsec-gate.mjs`.
- [x] **T5** Commit, push, open PR, verify green CI, merge, and sync `windows-128gb`.

## 6. Verification

- `python3 -m unittest src/context/tests/test_scaffold.py src/context/tests/test_context_injection.py src/context/tests/test_wiki_graph.py src/context/tests/test_gate_ready.py src/context/tests/test_federation_pqc.py src/context/tests/test_redact_check.py src/context/tests/test_jev_decisions.py src/context/tests/test_automation_enum.py`
- `python3 scripts/bench-context.py --json` (before vs after comparison)
- `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`
- `bash scripts/test-pqc-dist.sh`

## 7. Open Decisions

None.
