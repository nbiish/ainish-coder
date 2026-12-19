---
plan_format: ainish/plan/v1
slug: deterministic-context
date: 2026-12-19
status: done
branch: refactor/deterministic-context
worktree: /Users/nbiish/code/ainish-coder-wt-det-context
task_record: .agents/tasks/2026-12-19-02-deterministic-context.md
operator: operator
---

# Plan: Replace Hermes Context Tooling with Deterministic Rollup & Single-Agent `.agents/` Guidance

## 1. Problem

The Hermes/`pi` multi-agent context stack is excessive and unreliable in practice (`.agents/rag/consolidate-last-run.json`: 52 calls / 31m partial; `.agents/rag/wiki-review-last-run.json`: 36 calls / 16m, 0/6 pages updated). Agents read `AGENTS.md`, run `--context` once, and work directly from `.agents/`.

## 2. Anchor Facts

- `src/context/engine.py` already provides deterministic orientation, wiki graph retrieval, folder census, and digest review/prune — established from reading `src/context/engine.py`.
- `AGENTS.md` is capped at 160 lines and deployed as a plain tracked copy by `src/deploy_agents.sh` — established from `llms.txt` and `src/deploy_agents.sh`.
- `.agents/federation/`, `.agents/canonical/`, `.agents/audit/`, Eighth Fire ceremony docs, and `.scrolls*` are out of scope for consolidation — established from `.agents/llms.txt` and operator instruction.

## 3. Plan

### Goals

- Replace the Hermes/`pi` prime pair, 4-profile consolidation panel, and background `spawn_autolearn` with a zero-LLM deterministic rollup engine.
- Keep `ainish-coder --context "<task>"` fast (< 2s), returning orientation, wiki graph retrieval pointers, and folder census.
- Rewrite `AGENTS.md` (<= 160 lines) so a single agent works directly from `.agents/`.
- Remove `config/context-agents/` and clean up stale Hermes references across CLI, help, scripts, docs, and tests.

### Non-goals

- Do not touch Eighth Fire Council ceremony docs or `.scrolls*` content.
- Do not modify `.agents/federation/` PQC exchange, `.agents/canonical/` signing, or `.agents/audit/`.

## 4. Clarifications

### 4.1 Consolidation strategy

- **Selected:** Deterministic structured rollup (zero LLM calls) with fail-closed source verification before unlinking originals.
- **asked:** operator

### 4.2 Hermes removal scope

- **Selected:** Remove Hermes/`pi`/autolearn from context tooling completely.
- **asked:** operator

## 5. Todos

- [x] **T1** Create worktree off `origin/main` and record plan + task.
- [x] **T2** Implement deterministic per-folder structured rollup and fail-closed verification in `src/context/engine.py`; remove Hermes/`pi`/prime-pair/autolearn runtime code.
- [x] **T3** Simplify `run_context_command` to zero-LLM orientation + wiki graph retrieval + folder census; switch `--refresh-wiki`/`--context-wiki-review` to deterministic `generate_wiki()`.
- [x] **T4** Reconfigure root `AGENTS.md` (`<= 160` lines) with single-agent `.agents/` workflow guidance.
- [x] **T5** Delete `config/context-agents/` and clean up Hermes references in `bin/ainish-coder`, `src/help.sh`, `src/machine_sync.sh`, `src/deploy_rules_sync.sh`, `llms.txt`, `.agents/llms.txt`, and `.agents/jobs/`.
- [x] **T6** Update `src/context/tests/test_context_injection.py` and run full verification gates.

## 6. Verification

- `python3 -m unittest src/context/tests/test_context_injection.py src/context/tests/test_wiki_graph.py src/context/tests/test_gate_ready.py src/context/tests/test_federation_pqc.py src/context/tests/test_redact_check.py src/context/tests/test_jev_decisions.py`
- `wc -l AGENTS.md` (`<= 160`)
- `bash -n bin/ainish-coder src/help.sh src/machine_sync.sh src/deploy_rules_sync.sh`
- `bash scripts/test-pqc-dist.sh`
- `bin/ainish-coder --context "verify deterministic context"` and `bin/ainish-coder --context-consolidate --dry-run`

## 7. Open Decisions

None.
