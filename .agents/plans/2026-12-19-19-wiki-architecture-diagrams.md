---
plan_format: ainish/plan/v1
slug: wiki-architecture-diagrams
date: 2026-12-19
status: done
branch: docs/wiki-architecture-diagrams
worktree: ../ainish-coder-wt-wiki-diagrams
task_record: .agents/tasks/2026-12-19-19-wiki-architecture-diagrams.md
operator: operator
---

# Plan: Embed Factual Context Architecture Diagrams & Authoring Guide in `.agents/wiki/`

## 1. Problem

The `.agents/wiki/` pages describe the deterministic context system in prose only, without Mermaid architecture diagrams, interface/RPC contract tables, or guidance instructing AI agents how to create and maintain accurate diagrams for coordinating repo work.

## 2. Anchor Facts

- `generate_wiki()` in `src/context/engine.py` deterministically renders `.agents/wiki/{README,01..06}.md` and preserves `ledger.md`/`ledger.sig` — established from reading `src/context/engine.py:1375-1505`.
- Edits made only to `.agents/wiki/*.md` would be overwritten on the next `--context-wiki-review`, so diagrams and guidelines belong in `generate_wiki()` — established from `src/context/engine.py`.

## 3. Plan

### Goals

- Add the three factual Mermaid diagrams (single-agent context flow, deterministic maintenance/consolidation flow, fleet `--rules` distribution & CI wiring) to `01-architecture.md` via `generate_wiki()`.
- Add a concise CLI/interface contract table to `02-codebase-connections.md` via `generate_wiki()`.
- Add **Diagram Authoring Guidelines** for users and AI agents to `README.md` via `generate_wiki()`.
- Regenerate `.agents/wiki/` deterministically and verify graph tests + OpSec gate pass.

## 4. Clarifications

### 4.1 Placement

- **Selected:** Place directly inside `generate_wiki()` in `src/context/engine.py` and regenerate `.agents/wiki/` so changes survive refreshes.
- **asked:** resolved from code

## 5. Todos

- [x] **T1** Update `generate_wiki()` in `src/context/engine.py` with Mermaid diagrams, interface contract table, and agent diagramming instructions.
- [x] **T2** Run `./bin/ainish-coder --context-wiki-review` to regenerate `.agents/wiki/`.
- [x] **T3** Run Python context tests, OpSec gate, commit, push, and open PR.

## 6. Verification

- `python3 -m unittest src/context/tests/test_wiki_graph.py src/context/tests/test_context_injection.py`
- `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`

## 7. Open Decisions

None.
