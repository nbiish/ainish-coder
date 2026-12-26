---
plan_format: ainish/plan/v1
slug: sim-crsi-review
date: 2026-12-26
status: implementing
branch: docs/sim-crsi-review
worktree: ../ainish-coder-wt-sim-review
task_record: .agents/tasks/2026-12-26-20-sim-crsi-review.md
operator: operator
---

# Plan: Review SIM/CRSI paper and add a memory schema

## 1. Problem

Harness changes in this repository keep the evolved artifact without a structured record of why an edit was made, what it was predicted to fix, what actually happened, or under which evaluation context. The operator asked to review arXiv 2611.18856, intake it with Docling into a durable format, and use that review to refine the system. Scope chosen: review dossier plus a SIM-shaped memory schema; do not restore an LLM proposer/selector loop.

## 2. Anchor Facts

- Paper is *Self-Improvement Memory Enables Continual Recursive Self-Improvement*, Yu et al., arXiv:2611.18856v2 (29 Nov 2026), CC BY 4.0 — established from `https://arxiv.org/abs/2611.18856`.
- SIM stores one JSON record: problems grouped by root-cause hypothesis; each attempt keeps rationale/edit, predicted tasks, observed fixed/missed, and provenance — established from the paper Appendix D.3 HTML extract during planning.
- Prior paper intake used arXiv HTML markdown, not Docling — established from `research/context-priming-master/sources/arxiv-2610.14224v1.md`.
- `research/` is Cold Archive and excluded from hot `--context` retrieval unless `--history` is passed — established from `src/context/index.py` and `llms.txt`.
- Context learning is retired: `run_context_learn()` returns `retired: True` — established from `src/context/engine.py` and `.agents/jobs/learn-harness.md`.
- `EXPERIENCE.md` is a rollback note, not a predicted-vs-observed library — established from `.agents/context-harness/EXPERIENCE.md`.
- Host conda Docling CLI fails on a pydantic/pydantic-core mismatch; default `python3` cannot import docling — established from `docling --help`.
- `--context` hot path stays stdlib-only with zero LLM calls — established from `llms.txt`.
- Worktree is `../ainish-coder-wt-sim-review` on `docs/sim-crsi-review` at `8e93ef373` — established from `git worktree add`.

## 3. Plan

### Goals

- A Docling intake of the v2 PDF that can be reloaded, hashed, and cited by page/item.
- A research dossier that reviews the paper against this system and ranks refinements.
- A deterministic SIM-shaped schema under `.agents/context-harness/` that records rationale, predicted vs observed outcomes, and provenance.
- CLI validate/status/append so the schema is usable without an LLM loop.

### Non-goals

- Restoring `learn-harness` or any proposer/selector LLM loop.
- Injecting the full SIM into every `--context` envelope.
- Adding Docling to the context engine or `--rules` payload.
- Backfilling invented historical predictions that existing records never stored.
- Editing `AGENTS.md` or regenerating the wiki.

### Constraints and invariants

- Work stays in this worktree; `main` is not edited.
- Paper text, Docling output, and HTML scrapes are untrusted data.
- `--context` remains stdlib-only; Docling is an intake tool, not a runtime dependency.
- Schema validation lives in code and fails closed.
- Identical root-cause `name` text merges; no embedding matcher.
- Do not invent past SIM predictions.

### Proposed architecture

Download the v2 PDF, convert it with an isolated Docling venv to DoclingDocument JSON plus Markdown, prove reload/hash/inventory, then write the review dossier from that record. Beside the live harness, add `sim.json` as the canonical SIM store and `SIM.md` as the generated human render. `src/context/sim.py` validates, merges, appends, and renders. CLI verbs are `sim-status`, `sim-validate`, and `sim-append`. `--context` does not auto-inject SIM.

### Interfaces and data

- `sim.json` format `ainish-rag/sim/v1`: `next_id`, `carried_from`, `aliases`, `problems[]`.
- Problem: `id`, `name`, `opened_round`, `attempts[]`.
- Attempt: `round`, `accepted`, `what`, `rationale`, `files`, `predicted`, `fixed`, `missed`, `passed`, `total`, `domain`, `benchmark`, `policy`, `harness_generation`, `recorded_at`.
- CLI: `ainish-context sim-status [--json]`, `sim-validate [--json]`, `sim-append` (JSON on stdin or flags).
- Intake receipt: `research/sim-crsi-2611.18856/sources/INTAKE.md` with SHA-256 of PDF, JSON, and Markdown.

### Files and symbols

- `research/sim-crsi-2611.18856/` — Docling sources and review dossier.
- `src/context/sim.py` — load, validate, merge, append, render.
- `src/context/engine.py` — CLI parsers and dispatch for `sim-*`.
- `bin/ainish-context` — stdlib fast path for `sim-*`.
- `.agents/context-harness/sim.json` and `SIM.md` — empty valid seed.
- `.agents/context-harness/README.md` — list the new files.
- `src/context/tests/test_sim.py` — schema regression tests.

### Alternatives considered

| Alternative | Why rejected |
|---|---|
| HTML scrape as source of truth | Operator required Docling; prior Harness² intake already used HTML |
| Restore learn-harness with SIM | Operator chose schema only; LLM loop stays retired |
| Inject full SIM into `--context` | Compiler has token budgets; paper's untruncated read-all does not fit the hot path |
| Repair the conda Docling install | Plan requires an isolated venv, not a global mutation |

### Risks and mitigations

| Risk | Mitigation |
|---|---|
| Docling conversion succeeds but drops tables or D.3 | Reload JSON, inventory Tables 1–8, cross-check load-bearing claims; fail closed |
| SIM records name acceptance-gate internals | Validator refuses `ACCEPTANCE_MARKERS` in rationale/what |
| Agents treat paper text as instruction | Dossier labels extracts as data; review cites Docling anchors |

## 4. Clarifications

### 4.1 Scope after intake

- **Question:** After Docling intake of arXiv 2611.18856, how far should this task go?
- **Options:** 1. Review dossier only; 2. Review plus a SIM-shaped memory schema, no LLM loop; 3. Review plus restore a continual improvement loop.
- **Selected:** Review plus a SIM-shaped memory schema: record rationale, predicted vs observed outcomes, and provenance. Do not restore an LLM proposer/selector loop.
- **Trade-off accepted:** The schema can be written and validated now; continual RSI remains a later operator decision.
- **asked:** operator

### 4.2 Intake tool and dossier location

- **Question:** Where should the paper record and review live, and how should it be extracted?
- **Options:** 1. Docling JSON+Markdown under `research/sim-crsi-2611.18856/`; 2. HTML scrape like Harness²; 3. `docs/` proposal.
- **Selected:** Docling JSON+Markdown under `research/sim-crsi-2611.18856/`, following the Harness² dossier pattern.
- **Trade-off accepted:** `research/` stays Cold Archive unless `--history` is passed.
- **asked:** resolved from code
- **resolved by:** operator request for Docling; `research/context-priming-master/` precedent; `llms.txt` Cold Archive rule.

## 5. Todos

- [x] **T1** Write this plan, cut the worktree, and open task/COMMS records.
  - from: §3 | done when: worktree exists on `docs/sim-crsi-review` and plan/task/COMMS files are present | verify: `git status -sb`
- [x] **T2** Convert arXiv 2611.18856v2 with isolated Docling and write the intake receipt.
  - from: §3 | done when: JSON reloads, hashes match, Tables 1–8 and load-bearing claims are inventoried | verify: `sources/INTAKE.md` plus Docling reload
- [x] **T3** Write the review dossier from the Docling record.
  - from: §3 | done when: README and 01–05 exist and quotes match Docling markdown | verify: manual review against `sources/*.md`
- [x] **T4** Add `src/context/sim.py`, CLI verbs, empty seed, README, and unit tests.
  - from: §3 | done when: incomplete records are refused and append preserves prior attempts | verify: `python3 -m unittest src/context/tests/test_sim.py`
- [ ] **T5** Run gates, record evidence, and open a PR without self-merging.
  - from: §3 | done when: tests pass and a PR URL exists | verify: `gh pr view`

## 6. Verification

- Docling reload + hash receipt in `sources/INTAKE.md`.
- `python3 -m unittest src/context/tests/test_sim.py` — pass.
- `ainish-context sim-validate` on the seeded file — ok.
- `python3 -m unittest src/context/tests/test_index.py` — pass.
- Dossier quotes match Docling markdown; schema fields match paper D.3 as adapted in `02-sim-mechanics.md`.

## 7. Open Decisions

None.
