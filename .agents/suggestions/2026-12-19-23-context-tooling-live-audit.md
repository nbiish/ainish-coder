---
format: ainish/suggestion/v1
date: 2026-12-19
status: resolved
resolution: Fixed all 6 findings in fix/context-audit-hardening (route_local default, </PROTOCOL> stripping, chronological filename sorting, canonical repo_name in generate_wiki, direct filename lookup + research/marketing demotion, clean BrokenPipeError exit).
severity: high
topic: context-tooling-live-audit
anchor_paths:
  - src/context/engine.py
  - .agents/wiki/06-marketing-and-positioning.md
---

# Live Audit: `ainish-coder --context` Quality, Latency, and Parser Findings

## Summary

Ran live tests of `./bin/ainish-coder --context`, `--context-consolidate --dry-run`, and `--context-digest --review` on `main` (`21afd3021`). The deterministic architecture is structurally sound, zero-LLM, and safe — but **5 concrete bugs/gaps** keep it from delivering optimal signal to arbitrary agent harnesses on distributed repos.

## Test Inputs & Observed Outputs

| # | Input | Wall Time | Tokens | Top Hits / Key Observation |
|---|---|---|---|---|
| 1 | `"What should I know before starting a new feature in this repo?"` | `6.07s` | `850/1200` | Returned `research/context-priming-master/*` and `persona-inventive_catalyst.md` instead of `AGENTS.md`, `llms.txt`, and `.agents/wiki/01-architecture.md`. |
| 2 | `"Add a new optional flag to deploy_opsec_ci.sh that prints deployed workflow checksums"` | `6.61s` | `889/1200` | Returned `llms.txt` + old Hermes task + `2026-12-16` memory. Did **not** surface `src/deploy_opsec_ci.sh` or `src/deploy_rules_sync.sh`. |
| 3 | `"What are the rules for secrets, worktrees, and commits here?"` | `6.60s` | `941/2000` | `#1` hit was `.agents/wiki/06-marketing-and-positioning.md` (with worktree name `ainish-coder-wt-wiki-diagrams` leaked as repo name). `AGENTS.md` ranked `#3`/`#4`. |
| 4 | `--context-consolidate --dry-run` | `0.37s` | n/a | Accurate 3-newest protection and rollup plan across all 5 folders. |
| 5 | `--context-digest --review \| head -n 50` | `0.30s` | n/a | Clean inventory, but emitted `BrokenPipeError` traceback on closed stdout pipe. |

## Findings (Ordered by Impact)

1. **[HIGH] 81% of `--context` latency is dead network fallback in `DecisionEngine.route()`**
   - Measured: `DecisionEngine().route(...)` took **4.907s** and fell back to `source=local-calibrated`.
   - Fix: Default `run_context_command()` to `route_local()` so `--context` truly executes in `< 1s` with zero network I/O. Keep live `route()` opt-in for explicit decision commands.
2. **[HIGH] Orientation COMMS & Federation parsers read `<PROTOCOL>` template placeholders**
   - Observed on every call:
     - `today's COMMS: <new|in-progress|blocked|verifying|merged|abandoned> -> <one line>`
     - `federation CoD (2026-12-19.md 7): [<ISO-8601-UTC>] <machine> | branch:<branch> | ...`
   - Fix: Strip everything up to `</PROTOCOL>` before splitting on `### [` in `render_orientation_section()`.
3. **[HIGH] Retrieval ranking leaks retired research & ignores literal filenames in prompt**
   - Literal filenames mentioned in the prompt (e.g. `deploy_opsec_ci.sh`) should resolve directly and emit a pointer hit rather than only searching the `.agents/` markdown graph.
   - Demote `research/` and `.agents/wiki/06-marketing-and-positioning.md` below `AGENTS.md`, `llms.txt`, `.agents/wiki/01-architecture.md`, and active `.agents/{tasks,plans,comms,memories}/` for engineering/onboarding prompts.
4. **[MEDIUM] `generate_wiki()` leaks temporary worktree directory name into `.agents/wiki/`**
   - `.agents/wiki/06-marketing-and-positioning.md` says `` `ainish-coder-wt-wiki-diagrams` delivers... `` because `generate_wiki()` uses `repo_root.name` (line 1376) instead of `resolve_canonical_repo_root(repo_root).name`.
5. **[MEDIUM] Orientation `newest task record` sorted by `mtime` instead of filename date+hour**
   - After merging PR #40, `2026-11-29-02-federation-automation-enum.md` had a newer checkout `mtime` than `2026-12-19-19-wiki-architecture-diagrams.md`, so orientation reported a November task as "newest" alongside a December plan.
   - Fix: Use `_record_sort_key()` (filename `YYYY-MM-DD-HH`) consistently in `_task_files()`, `_plan_files()`, `_comms_files()`, and `_memory_files()`.
6. **[LOW] `BrokenPipeError` on piped CLI output**
   - Catch `BrokenPipeError` cleanly at CLI top-level in `src/context/engine.py` when piped to `head` etc.

## Verdict

- **Safe & usable today for orientation/governance:** yes — zero LLM calls, bounded token budgets, accurate `AGENTS.md` digest, dirty tree, branch warning, folder census, and sub-second `--context-consolidate` / `--context-digest`.
- **Not yet optimal for arbitrary distributed repos:** fixing Findings #1–#5 (all small, surgical, deterministic Python edits in `src/context/engine.py`) will cut latency ~8x (`6.5s` → `< 0.8s`), eliminate `<PROTOCOL>` placeholder noise, fix newest-task ordering, prevent worktree names from leaking into wikis, and dramatically improve retrieval relevance.
