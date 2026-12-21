# Task: Field Review of `AGENTS.md`, `ainish-coder --context`, and `context-check` on Live Tasks

- status: done
- lane: context-validation
- branch: fix/context-field-review
- plan: .agents/plans/2026-12-21-18-context-field-review.md
- resolution: Fixed snippet centering (5-line IDF window + boosted `.agents/<dir>/` tokens), strict call-site matching (zero callers for test files), path-stripped intent & `wants_contract`, whole-symbol truncation + query/proximity ranking, `python3` fast-path in `bin/ainish-context`, and added precision assertions to `scripts/bench-context.py` (7/7 `mode_ok=True line_ok=True fp=0 echo=False`, p50 `231.6 ms`).
- objective: Empirically test the merged deterministic context tooling (`6abf3f3f3`) twice on realistic tasks plus `context-check`, separate real-world utility from synthetic benchmark scores, and list concrete improvements.
- scope: src/context/scaffold.py, src/context/invariants.py, src/context/engine.py, scripts/bench-context.py

## Runs Executed

1. **Run 1 (`1.70s`, `1191/2000 tok`, `sha=001797eb141c4089`):**
   `./bin/ainish-coder --context "Fix the flaky pre-upgrade target assertion in scripts/test-pqc-dist.sh"`
2. **Run 2 (`1.70s`, `994/1200 tok`, `sha=24e7e7f72839cdf7`):**
   `./bin/ainish-coder --context "Verify whether deploy_rules_sync.sh handles target repos missing .agents/jobs/ without overwriting custom jobs"`
3. **Run 3 (`0.42s`, exit `1` expected):**
   `./bin/ainish-context context-check --action edit --paths scripts/test-pqc-dist.sh src/deploy_rules_sync.sh`

## What Went Well (Verified)

- **`context-check` blocked an edit on `main` accurately in `0.42s`** with guard `NON_PROTECTED_BRANCH`, exact recovery command (`git fetch origin main && git worktree add -b feat/<slug> ../<wt> origin/main`), and the SOTERIA caveat (`Guard compliance is necessary for safety, NOT sufficient for task correctness`).
- **Orientation was accurate and clean:** exact commit (`6abf3f3f3`), `AGENTS.md` digest, dirty file list, real federation CoD entry (zero `<PROTOCOL>` noise), matching newest task & plan (`2026-12-21-18-gts-invariants-and-conflicts.md`, `status: done`), and exact pending counts across all 5 folders.
- **Run 1 landed on the exact line range:** `scripts/test-pqc-dist.sh:L1923-L1946` was literally the `pre-upgrade refresher` test fixture, and it also surfaced `.agents/suggestions/2026-11-29-02-federation-enum-findings.md` as historical context.
- **Run 2 found the exact source file, caller, and owning test:** `src/deploy_rules_sync.sh`, caller `bin/ainish-coder`, test `scripts/test-pqc-dist.sh`, and exact `verify:` commands.
- **Zero LLM calls, zero network calls, zero hangs** (`1.70s` end-to-end through bash + `uv run`, `~0.16s` inside Python).

## What Did Not Go Well (Real Defects Missed by the 1.000 Benchmark)

1. **[HIGH] Wrong snippet line window in Run 2 (`L921-L944` instead of `L316`/`L375`):**
   - Query asked specifically about `.agents/jobs/` and overwriting custom jobs in `src/deploy_rules_sync.sh`.
   - Real `jobs` logic starts at lines `316` (`DEPLOYED_JOBS`) and `375` (`sha_jobs()`).
   - Returned `L921-L944` (`_ainish_rules_anchor_mismatch` signing warning) — **546 lines away** — because `extract_focused_snippet()` weights generic words (`target`, `missing`, `repos`, `overwrite`) equally to rare domain tokens (`jobs`) and only deducts 4 points for comment lines.
2. **[HIGH] False-positive `callers:` in Run 1:**
   - For `scripts/test-pqc-dist.sh`, `## scaffold` reported: `callers: scripts/bench-context.py, src/context/scaffold.py`.
   - Neither calls `test-pqc-dist.sh` — they only contain the substring `"test-pqc-dist"` in task text / `extra_tokens`.
   - Root cause: `discover_related_files()` uses raw substring matching (`tok in body_low`) and looks for "callers" of test scripts.
3. **[MEDIUM] `task_mode` misclassified Run 1 as `security` instead of `fix`:**
   - `"Fix the flaky pre-upgrade target assertion in scripts/test-pqc-dist.sh"` hit `\bpqc\b` inside the filename `test-pqc-dist.sh` (hyphens act as regex word boundaries), turning a flaky-test fix into `task=security` ("threat-model asset/actor").
4. **[MEDIUM] `AGENTS.md` self-echo in Run 2:**
   - `AGENTS.md:L15-L36` (`The context call`) appeared as Hit #2 (`1.00`) and consumed an inline excerpt repeating the file the agent already read — because `"deploy_rules_sync.sh"` contains the substring `"rules"`, triggering `wants_contract` in `render_retrieval_section()`.
5. **[MEDIUM] Mid-identifier truncation & unranked symbols:**
   - Run 2 printed `symbols: _ainish_rules_config_dir:L16, _ainish_rules_registry_fi` (cut mid-word by `[:110]`), and `extract_symbols()` only listed the first 8 functions at the top of the file rather than functions matching/near the query.
6. **[MEDIUM] Wrapper latency overhead (`1.70s` vs `0.16s` Python):**
   - `~1.5s` (88% of CLI runtime) is `bin/ainish-coder` + `uv run` startup overhead rather than the context engine itself.
7. **[LOW] Unattended housekeeping debt:**
   - `gate-status.json` is stuck at `a984b3d` (stale on every run).
   - 41 aged coordination files (`memories 4`, `comms 5`, `tasks 16`, `plans 14`, `suggestions 2`) await `--context-consolidate`.
   - `?? .agents/comms/2026-12-19-team.md` sits untracked on `main`.

## Meta-Finding: Why `scripts/bench-context.py` Scored `1.000` Despite These Defects

Our current benchmark checks **coarse recall** (e.g., `"src/deploy_rules_sync.sh" in all_text`), **not**:
- **Snippet line-window precision** (did the excerpt actually land near `sha_jobs()`?)
- **Caller precision** (false positives like `scaffold.py` listed as a caller of `test-pqc-dist.sh`)
- **Task-mode accuracy** (filename tokens like `test-pqc-dist.sh` must not flip `fix` → `security`)
- **Zero-echo efficiency** (don't spend retrieval tokens re-quoting `AGENTS.md` unless the user asks about the contract)

## Prioritized Improvements (Next Branch: `fix/context-field-review`)

1. **IDF-weighted / rare-token snippet centering** in `extract_focused_snippet()` (plus stronger comment penalty and bonus for path-segment tokens like `jobs` from `.agents/jobs/`).
2. **Real call-site matching + skip callers for test files** in `discover_related_files()` (match `source `, `bash `, `import `, `from `, or quoted exec paths; never report code as a "caller" of a test script).
3. **Strip path tokens before `classify_task_mode()`** so `pqc` inside `test-pqc-dist.sh` or `rules` inside `deploy_rules_sync.sh` never hijacks task mode or `wants_contract`.
4. **Query-ranked symbol outlines without mid-word truncation** (drop trailing symbol whole instead of slicing `[:110]`; prefer symbols overlapping query terms).
5. **Expand `scripts/bench-context.py`** with negative/precision assertions: line-range hit windows, forbidden false-positive callers, exact `task_mode` expected labels, and zero `AGENTS.md` self-echo on non-contract prompts.
6. **Optional fast-path in `bin/ainish-context`:** prefer plain `python3` for zero-dependency subcommands (`context`, `context-check`, `context-consolidate`, `context-digest`) before `uv run` to cut CLI wall time from `1.70s` → `~0.25s`.
7. **Housekeeping pass:** run `ainish-coder --context-consolidate` (on a branch, reviewing the diff) and refresh `gate-status.json` once `fix/context-field-review` lands.
