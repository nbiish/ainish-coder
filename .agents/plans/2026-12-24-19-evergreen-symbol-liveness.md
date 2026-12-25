---
plan_format: ainish/plan/v1
slug: evergreen-symbol-liveness
date: 2026-12-24
status: done
branch: feat/evergreen-symbol-liveness
worktree: ../ainish-coder-wt-symlive
task_record: .agents/tasks/2026-12-24-19-evergreen-symbol-liveness.md
operator: operator
---

# Plan: Symbol-Level `[STALE-REF]` Liveness in Evergreen Rollup & Lockfile Audit Check

## 1. Problem

During the live Deterministic Context Compiler v2 consolidation sweep (PR #70, `37996d081`), `src/context/evergreen.py` automatically demoted all 8 bullets citing deleted **file paths** (`src/rag/src/main.rs`, `src/rag/src/wiki.rs`, `bin/ainish-rag.exe`, `docs/rag-context-system-plan.md`) into Cold Archive (`## Archived / Stale`). However, bullets citing only deleted **internal code symbols** (e.g., `` `_pack_consolidation_batches` ``, `` `CONTEXT_ROLE_TIERS` ``, `` `_wiki_evidence_bundle` ``, `` `_validate_wiki_page_draft` ``, `` `_upsert_hermes_config_yaml` ``) stayed in active Warm sections until pruned manually with `--context-digest --prune`. Separately, `ainish-context gate --summary` reported `lock:DRIFT` against `.agents/audit/lockfile-manifest.json` even on clean `main`.

## 2. Anchor Facts

- `src/context/evergreen.py:124-154` accepts `live_symbols: Optional[Set[str]] = None` in `check_entry_liveness()` and currently ignores it (`_ = live_symbols  # Reserved for symbol-level anchor verification.`) — established from reading `src/context/evergreen.py`.
- `src/context/index.py` extracts Python (`ast`), Shell, JS/TS, Rust, and Go functions/classes into SQLite table `symbols(path, name, sym_kind, line, signature)` and already passes `live_paths` into `_chunk_digest_file()` — established from reading `src/context/index.py`.
- `src/context/engine.py:6400-6465` (`run_context_consolidate`) passes `live_paths` into `consolidate_folder_deterministic()` without collecting `live_symbols`, and `check_lockfiles()` (`src/context/engine.py:7579-7645`) compares discovered lockfile SHA-256 digests against `.agents/audit/lockfile-manifest.json` — established from reading `src/context/engine.py`.
- `.agents/audit/lockfile-manifest.json` (timestamp `2026-11-19T16:00:05Z`) explicitly records `"status": "FAIL_DRIFT"` with `"drift_files": [".gitattributes"]` and `"unpinned_count": 0` (`src/pqc-secrets/Cargo.lock` and `src/cmd-tracker/Cargo.lock` both clean) — established from reading `.agents/audit/lockfile-manifest.json`.

## 3. Plan

### Goals

- **3-Layer Zero-False-Positive Symbol Liveness (resolves false-positive failure mode):**
  - **Layer 1 — Conservative Extractor (`extract_code_symbol_refs(text: str) -> List[str]` in `src/context/evergreen.py`):** Extract ONLY backticked tokens that unmistakably name internal repo code symbols:
    - Leading-underscore private helpers (`_[a-z][a-z0-9_]{4,}`, optional `()`),
    - Backticked callable snake-case functions ending in `()` (`[a-z][a-z0-9]*_[a-z0-9_]{3,}\(\)`), OR
    - Uppercase module constants with >= 2 underscore-separated segments (`[A-Z][A-Z0-9]+_[A-Z0-9]+_[A-Z0-9_]+`), explicitly excluding env-var/status/schema prefixes (`AINISH_`, `LOCALROUTER_`, `OPENROUTER_`, `PQC_`, `STRONG_`, `FAIL_`, `CLAIM_`, `UNTRUSTED_`, `STALE_`).
    - Skip file paths (`/` or `.`), CLI flags (`--...`), placeholders (`<...>`), external-checkout bullets (`_EXTERNAL_REPO_HINTS`), and short tokens (`< 6` chars).
  - **Layer 2 — Two-Stage Live Code Verification (`src/context/index.py`):** Expose `all_live_symbols() -> Set[str]` combining `symbols.name` + top-level `UPPER_CASE =` constants from tracked code files, AND expose `symbol_exists_in_code(name: str) -> bool` checking `symbols` first, then `chunks_fts` / `chunks` over `kind IN ('code', 'test')`. Any identifier (JSON key, constant, method, env var) still referenced anywhere in live code resolves **alive -> 0.0% false positives**; genuinely deleted symbols (`_pack_consolidation_batches`, `CONTEXT_ROLE_TIERS`, `_wiki_evidence_bundle`, `_validate_wiki_page_draft`, `_upsert_hermes_config_yaml`) appear in zero live code chunks and resolve **stale**.
  - **Layer 3 — Conservative Any-Alive Rule + Never-Delete Cold Tier (`evergreen.check_entry_liveness`):**
    - File-path liveness runs first: if any cited file path is missing and zero cited file paths exist -> `stale` (`[STALE-REF: missing <path>]`).
    - Otherwise, when `live_symbols` (or `code_symbol_probe`) is supplied and one or more concrete code symbols are cited: if **zero** cited symbols exist in live code -> `stale` (`[STALE-REF: missing symbol <sym>]`), demoted to `## Archived / Stale` (Cold Tier, searchable via `--history`, recoverable from git).
- Wire `live_symbols` + `symbol_exists_in_code` from `ctx_index` into both `_chunk_digest_file()` (`src/context/index.py`) and `run_context_consolidate()` (`src/context/engine.py`).
- Resolve `lock:DRIFT` cleanly: inspect `.gitattributes` history since `2026-11-19`, verify `eol=lf` rules are intact, and refresh `.agents/audit/lockfile-manifest.json` + `.sig` via `ainish-context audit lock --update`.
- Add regression tests in `src/context/tests/test_evergreen.py`, `src/context/tests/test_index.py`, and a stale-symbol rejection probe in `scripts/bench-context.py` verifying deleted internal symbols auto-demote while live symbols, JSON schema keys, env vars, CLI flags, and external-repo prose stay `active`.

### Non-goals

- Zero LLM calls, zero third-party dependencies.
- Never silently delete stale entries — always demote to Cold Archive (`## Archived / Stale`), recoverable from git and opt-in via `--history`.

## 4. Clarifications

### 4.1 Execution sequence

- **Selected:** Author plan first; execute implementation in worktree `../ainish-coder-wt-symlive` off `origin/main` once host shell execution is enabled so all tests, benchmarks, and OpSec gates can run before PR creation.
- **asked:** operator

## 5. Todos

- [x] **T1** Cut worktree `../ainish-coder-wt-symlive` (`feat/evergreen-symbol-liveness`) off `origin/main` and open matching task/COMMS records.
- [x] **T2** Implement `extract_code_symbol_refs()` and symbol-level liveness in `src/context/evergreen.py` (with conservative allow/skip guards for zero false positives).
- [x] **T3** Expose `all_live_symbols()` (including top-level module constants) in `src/context/index.py` and wire `live_symbols` into `_chunk_digest_file()` and `run_context_consolidate()` in `src/context/engine.py`.
- [x] **T4** Audit `ainish-context audit lock` drift cause and resolve or document cleanly.
- [x] **T5** Add unit tests in `test_evergreen.py` & `test_index.py`, run full Python suite + `scripts/bench-context.py` + `scripts/test-pqc-dist.sh` + `opsec-gate.mjs` + `--context-verify`, and open PR to `main`.

## 6. Verification

- `python3 -m unittest discover -s src/context/tests`
- `python3 scripts/bench-context.py` (including stale-symbol rejection probe)
- `bash scripts/test-pqc-dist.sh`
- `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`
- `./bin/ainish-coder --context-verify`

## 7. Open Decisions

None.
