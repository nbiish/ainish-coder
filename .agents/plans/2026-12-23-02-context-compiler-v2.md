---
plan_format: ainish/plan/v1
slug: context-compiler-v2
date: 2026-12-23
status: done
branch: feat/context-compiler-v2
worktree: ../ainish-coder-wt-ctxv2
task_record: .agents/tasks/2026-12-23-02-context-compiler-v2.md
operator: operator
---

# Plan: Deterministic Context Compiler v2 (Local-Model & Long-Horizon Architecture)

## 1. Problem

Audit of `ainish-coder --context` (`f4e50fe88`) revealed six structural defects that degrade local models and long-lived repositories:
1. `build_wiki_graph()` truncates all coordination folders at `text[:1400]`, leaving 89–98% of every `consolidates.*.md` digest (only YAML `sources:` indexed) and 100% of `.agents/federation/*.md` entries (only `<PROTOCOL>` headers indexed) invisible to retrieval.
2. `run_context_consolidate()` merges all history into one ever-growing file per folder without separating active invariants/gotchas from retired/stale facts referencing deleted files (`src/rag/src/main.rs`, `ainish-rag.exe`, LanceDB, Hermes profiles).
3. `CONTEXT_SECTION_CAPS` allocates 34% of token budget to retired `elephant`/`goldfish` sections; `assemble_injection()` ignores `scaffold`; `run_context_command()` never wires `context_harness.settings_for()` or `render_staged_skills()`; `build_wiki_graph()` reads `recency` 34 lines before computing it and sorts by `mtime` instead of filename date.
4. `src/context/scaffold.py` hardcodes `ainish-coder` tokens (`machine_sync`, `deploy_opsec_ci`, `ainish-coder`), restricts paths to `(bin|src|scripts|config|.agents|.github)`, caps repo scan at 600 files, and emits empty `primary_files`/`callers`/`owning_tests`/`verify` on file-less conceptual queries.
5. `llms.txt` lines 215–269 contradict line 281 by documenting the retired Hermes/`pi` EGM runtime; `--context` has no `--read-only` mode; `scripts/bench-context.py` pollutes `.agents/context-log/` and only benchmarks path-literal prompts.
6. Retiring Hermes EGM left no deterministic offline Goldfish pre-PR verification gate or stateless harness-agnostic review packet for local models.

## 2. Anchor Facts

- Live inspection of `.agents/rag/wiki-graph.json` (`1,259,401` bytes, `396` nodes, `3,978` edges) confirmed `tasks/consolidates.2026-11-02.md` indexed `1,400/87,301` bytes (`98.4%` unindexed), `memories/consolidates.2026-11-02.md` indexed `1,400/31,266` bytes (`95.5%` unindexed), and all 29 federation nodes indexed `<PROTOCOL>` only — established from `.agents/rag/wiki-graph.json` and `src/context/engine.py:4179-4297`.
- Standard-library Python `sqlite3` `3.55.0` with `FTS5` is verified available on this host with zero third-party packages — established from `python3 -c 'import sqlite3; ...'`.
- `.agents/rag/*` is already gitignored in `.gitignore:182` — established from reading `.gitignore`.
- `AGENTS.md` is capped at `<= 160` lines in `scripts/test-pqc-dist.sh` and currently sits at 159 lines.

## 3. Plan

### Goals

- Build `src/context/index.py`: pure-stdlib incremental SQLite + FTS5 (BM25) + pure-Python BM25 fallback index at `.agents/rag/context-index.db` indexing full split `consolidates.*.md` chunks, post-`</PROTOCOL>` federation/comms (excluding `*.live.*` and `context-log`), `.agents/jobs/`, staged skills, and repo-agnostic AST/regex code symbols + call/test edges via `git ls-files`.
- Build `src/context/evergreen.py` and upgrade `run_context_consolidate()`: 3-tier `Hot / Warm Active / Cold Archive` lifecycle with deterministic Anchor-Liveness checking against live repo files/symbols tagging obsolete entries `[STALE-REF]` out of hot retrieval.
- Upgrade `src/context/scaffold.py` and `src/context/engine.py`: remove hardcoded repo bias, add file-less target/caller/test discovery, reallocate `CONTEXT_SECTION_CAPS` (`orientation: 0.15`, `scaffold: 0.25`, `invariants: 0.15`, `retrieval: 0.45`), add dedicated `## invariants_and_gotchas` section wiring `context_harness.settings_for()` and `render_staged_skills()`, add `--profile compact|standard|deep`, `--history`, and `--read-only`, and fix `build_wiki_graph()` recency ordering.
- Build `src/context/verify.py`: deterministic Goldfish gate (`--context-verify`) verifying plan anchor facts, diff-vs-plan alignment, blast-radius/missing tests, DOX freshness, live memory gotchas, and GTS/OpSec, plus stateless session-stripped `--context-review-packet` emitter.
- Wire CLI verbs/flags in `bin/ainish-coder` and `bin/ainish-context` (`python3` fast-path), reconcile `llms.txt`, `.agents/llms.txt`, `.agents/context-log/llms.txt`, `AGENTS.md` (`<= 160` lines), regenerate `.agents/wiki/`, add `test_index.py`/`test_evergreen.py`/`test_verify.py`, and expand `scripts/bench-context.py`.

### Non-goals

- Zero LLM calls, zero network calls, zero third-party dependencies on the context hot path.
- Do not touch `.agents/federation/` read-only files, `.agents/wiki/ledger.md`/`ledger.sig`, `LICENSE`, or `.scrolls*`.

## 4. Clarifications

### 4.1 Index Backend

- **Selected:** Pure-stdlib SQLite + FTS5 (BM25) + incremental repo symbol/call index with transparent pure-Python BM25 fallback.
- **asked:** operator

### 4.2 Goldfish Verification Architecture

- **Selected:** Deterministic Goldfish gate (`--context-verify`) + harness-agnostic stateless review packet (`--context-review-packet`), zero LLM calls.
- **asked:** operator

## 5. Todos

- [x] **T1** Create feature worktree `../ainish-coder-wt-ctxv2` off `origin/main` and write plan/task/COMMS records.
- [x] **T2** Implement `src/context/index.py` (SQLite FTS5/BM25 + fallback + AST/regex symbol/call/test graph).
- [x] **T3** Implement `src/context/evergreen.py` and integrate 3-tier Hot/Warm/Cold + `[STALE-REF]` liveness checking into `run_context_consolidate()`.
- [x] **T4** Upgrade `src/context/scaffold.py` and `src/context/engine.py` (file-less discovery, 4-section budget reallocation, `## invariants_and_gotchas`, `--profile`/`--history`/`--read-only`, wiki-graph recency fix).
- [x] **T5** Implement `src/context/verify.py` (`--context-verify` deterministic Goldfish gate + `--context-review-packet` stateless EGM packet).
- [x] **T6** Wire CLI entrypoints (`bin/ainish-coder`, `bin/ainish-context`), reconcile `llms.txt`/`.agents/llms.txt`/`.agents/context-log/llms.txt`/`AGENTS.md` (`<= 160` lines), and regenerate `.agents/wiki/`.
- [x] **T7** Add unit tests (`test_index.py`, `test_evergreen.py`, `test_verify.py`), expand `scripts/bench-context.py`, and run all verification gates.

## 6. Verification

- `python3 -m unittest discover -s src/context/tests`
- `python3 scripts/bench-context.py`
- `bash scripts/test-pqc-dist.sh`
- `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`
- Live read-back of `--context --read-only`, `--context-verify`, `--context-review-packet`, and `--context-consolidate --dry-run`.

## 7. Open Decisions

None.
