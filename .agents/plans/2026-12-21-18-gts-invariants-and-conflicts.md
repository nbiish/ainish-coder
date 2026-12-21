---
plan_format: ainish/plan/v1
slug: gts-invariants-and-conflicts
date: 2026-12-21
status: done
branch: feat/gts-invariants-and-conflicts
worktree: ../ainish-coder-wt-invariants
task_record: .agents/tasks/2026-12-21-18-gts-invariants-and-conflicts.md
operator: operator
---

# Plan: SOTERIA-Style Guarded Transitions & OutfitterBench Commitment-Conflict Monitor

## 1. Problem

Two Nov 2026 papers reviewed in operator-supplied material (Discover AI, `3wPMjytbJdM`) identify two distinct failure modes that current passive orientation/retrieval does not structurally prevent:
1. **SOTERIA (Princeton & Snowflake, Nov 2026):** Guardrails that only say "blocked" fail without a verified recovery transition; conversely, 100% trace compliance can coexist with 18.6% task success if compliance is conflated with utility.
2. **OutfitterBench (HIT, PKU & USTC, Nov 2026):** Fixed deterministic rules beat Opus 5.5 by +76% on economic value; agents routinely *read* an existing commitment and *still* double-book overlapping resources ("double-booked lantern" failure), and binary pass/fail monitors miss cost/efficiency variance.

## 2. Anchor Facts

- `src/context/scaffold.py` renders `## scaffold` with prose `branch_guard` / `tree_guard` / `checklist`, without computing formal workflow transition guards, active commitment conflicts across `.agents/{tasks,comms,federation}`, or compliance-vs-utility benchmark axes — established from `305ff9ea9`.
- `scripts/bench-context.py` reports recall, scaffold completeness, and injection neutralization, without separating `guard_compliance` vs `token_efficiency` or testing commitment-conflict detection — established from `305ff9ea9`.

## 3. Plan

### Goals

- Add `src/context/invariants.py` (pure stdlib, zero LLM, offline-safe):
  - `evaluate_gts_state()` — deterministic Guarded Transition System computing `allowed` / `blocked` workflow transitions (`plan`, `edit`, `commit`, `pr`) with explicit guard names and exact executable recovery commands.
  - `check_commitment_conflicts()` — cross-checks target paths/branch against active (non-`done`) `.agents/tasks/*.md`, today's `.agents/comms/{date}-team.md` (after `</PROTOCOL>`), and `.agents/federation/{date}.md` (after `</PROTOCOL>`) to catch overlapping work ("double-booking") before an agent edits.
  - `render_invariants_summary()` — compact deterministic lines emitted inside `## scaffold`.
- Wire `invariants.py` into `src/context/engine.py` (`run_context_command` provenance + `## scaffold` + `context-check` CLI subcommand + `generate_wiki()` documenting SOTERIA & OutfitterBench honestly).
- Upgrade `scripts/bench-context.py` to separate **Compliance / Safety**, **Retrieval Utility**, and **Token Efficiency** axes, and add a synthetic double-booking conflict + blocked-GTS test.
- Add `src/context/tests/test_invariants.py`.

### Non-goals

- Zero LLM calls, zero network calls, zero external dependencies.
- Never claim 100% compliance equals 100% task success.
- Do not touch `.agents/federation/` read-only files, `.agents/canonical/`, `.agents/audit/`, Eighth Fire docs, or `.scrolls*`.

## 4. Clarifications

### 4.1 Academic grounding

- **Selected:** Explicitly cite SOTERIA (He, Desai, Malik, Gupta — Princeton & Snowflake, Nov 2026) and OutfitterBench (Huang, Hong, Chen, Jiao, Liu, Ye — HIT, PKU, USTC, Nov 2026) inside `invariants.py` and `05-research-and-intelligence.md`, preserving the critical distinction between compliance and utility/correctness.
- **asked:** operator (via video review request)

## 5. Todos

- [x] **T1** Implement `src/context/invariants.py` (GTS guarded transition table + commitment-conflict detector + action-consistency check).
- [x] **T2** Wire `invariants.py` into `src/context/engine.py` (provenance, `## scaffold`, `context-check` subcommand, `generate_wiki()`).
- [x] **T3** Upgrade `scripts/bench-context.py` with orthogonal Compliance / Utility / Efficiency axes + synthetic conflict/GTS checks.
- [x] **T4** Add `src/context/tests/test_invariants.py`, run full Python suite + `scripts/test-pqc-dist.sh` + `scripts/bench-context.py` + `opsec-gate.mjs`.
- [x] **T5** Commit, push, open PR, verify green CI, merge, and sync `windows-128gb`.

## 6. Verification

- `python3 -m unittest` across all 9 Python test suites.
- `bash scripts/test-pqc-dist.sh`
- `python3 scripts/bench-context.py`
- `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`

## 7. Open Decisions

None.
