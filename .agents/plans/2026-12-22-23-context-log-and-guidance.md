---
plan_format: ainish/plan/v1
slug: context-log-and-guidance
date: 2026-12-22
status: done
branch: feat/context-log-and-guidance
worktree: ../ainish-coder-wt-ctxlog
task_record: .agents/tasks/2026-12-22-23-context-log-and-guidance.md
operator: operator
---

# Plan: Gitignored Daily Context Log (`.agents/context-log/`) & Agent Usage Articulation

## 1. Problem

Agents across multiple harnesses invoke `ainish-coder --context "<input>"` once and lose visibility into what prior agents/harnesses recently queried, focused on, or got blocked by. Additionally, `AGENTS.md` and `.agents/llms.txt` lacked concise guidance on how to phrase `--context` queries to unlock deterministic precision and `.agents/llms.txt:37` still referenced the retired `goldfish` section.

## 2. Anchor Facts

- `.gitignore` already ignores `.agents/comms/*.live.txt` and `.agents/federation/*.md` while keeping their `llms.txt` contracts tracked — established from reading `.gitignore`.
- `src/context/engine.py` already provides `scrub_sensitive_content()`, `redact_local_user_paths()`, and `scaffold.scrub_untrusted_excerpt()` — established from `b16ff49f7`.
- `AGENTS.md` is capped at 160 lines (`scripts/test-pqc-dist.sh`) and currently sits at 159 lines.

## 3. Plan

### Goals

- Add `src/context/context_log.py` (pure stdlib, fail-safe, scrubbed, zero-LLM) logging compact daily CoD entries to gitignored `.agents/context-log/{YYYY-MM-DD}.md`.
- Wire `append_context_log()` into `run_context_command()` (opt-out via `AINISH_CONTEXT_LOG=off`) and add `ainish-context context-log [--tail N] [--date YYYY-MM-DD] [--prune [--days 14]] [--json]`.
- Keep `.agents/context-log/*.md` excluded from `wiki-graph.json` (no self-retrieval feedback loop).
- Add `.agents/context-log/llms.txt` with schema, retention, scrubbing guarantees, and the 4 crisp agent usage rules.
- Update `.gitignore`, `.agents/llms.txt` (including removing stale `goldfish` mention), `AGENTS.md` (<= 160 lines), `src/deploy_agents.sh`, and `bin/ainish-context` (fast-path `context-log` through `python3`).
- Add `src/context/tests/test_context_log.py`.

### Non-goals

- Do not log full 1,200-token `<CONTEXT_INJECTION>` bodies (only compact scrubbed metadata + query + hit pointers + GTS verdict).
- Do not commit daily `.agents/context-log/*.md` files.

## 4. Clarifications

### 4.1 Log tracking

- **Selected:** Gitignored daily logs (`.agents/context-log/*.md`), tracked contract (`.agents/context-log/llms.txt`).
- **asked:** operator

### 4.2 Scope

- **Selected:** Implement now, test, PR, merge, and sync `windows-128gb`.
- **asked:** operator

## 5. Todos

- [x] **T1** Create `src/context/context_log.py` and `.agents/context-log/llms.txt`.
- [x] **T2** Wire into `src/context/engine.py`, `bin/ainish-context`, `.gitignore`, `.agents/llms.txt`, `AGENTS.md` (`<= 160` lines), and `src/deploy_agents.sh`.
- [x] **T3** Add `src/context/tests/test_context_log.py` and verify all Python tests + `scripts/test-pqc-dist.sh` + `opsec-gate.mjs`.
- [x] **T4** Commit, push, open PR, verify green CI, merge, and sync `windows-128gb`.

## 6. Verification

- `python3 -m unittest` across all 10 Python test suites.
- `bash scripts/test-pqc-dist.sh`
- `wc -l AGENTS.md` (`<= 160`)
- `./bin/ainish-coder --context "..."` followed by `./bin/ainish-context context-log --tail 3`
- `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`

## 7. Open Decisions

None.
