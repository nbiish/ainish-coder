# 03 — ainish-coder current state, mapped to SIM

Anchors read in this worktree on 2026-12-26. Line numbers move; paths do not.

## What the live harness actually is

`--context` is a deterministic compiler: SQLite FTS5/BM25 + symbol index, evergreen `.agents/` rollup, model-floor scaffold, GTS guards, Goldfish verify. `llms.txt` records zero LLM calls on the hot path.

The per-repo harness lives in `.agents/context-harness/`:

- `prime-profile.json` — generation 0, `source: baseline`
- staged skills from the earlier Harness² dossier (`cheap-form-first`, `contrast-not-score`, `evidence-as-files`, `frozen-baseline-first`, `improver-blind-to-its-gate`, `cap-growth-in-the-unit`)
- `EXPERIENCE.md` — currently a rollback note: "rolled back from generation 1 to 0"
- `history/`, `rejected/`

`src/context/context_harness.py` still contains validators, rejection recording, and `write_experience()`, which writes why + evidence only.

## The retired loop

`.agents/jobs/learn-harness.md` is `status: retired`. `run_context_learn()` returns `retired: True` with reason `autolearn retired — context tooling is deterministic with zero LLM calls`.

That former loop was a proposer plus a deterministic gate. It did not load a problem-grouped memory of rationale, predicted outcomes, and provenance.

## Existing stores vs SIM fields

| SIM field | Current recording |
|---|---|
| Root-cause grouping | Missing. Suggestions are one topic per file; skills have triggers. |
| Rationale | Partial. Skills carry `source:` / `evidence:`. `EXPERIENCE.md` has a why section when written. |
| Predicted vs observed | Missing as a pair. Task `status: done` and COMMS verify lines are observed outcomes of *tasks*, not of harness edits. |
| Provenance (domain, benchmark, policy, round) | Missing on harness edits. Profile `calibration` records corpus counts at freeze time. |
| Append-only attempt history | `history/` keeps generations; `rejected/` keeps refusals. Neither groups by recurring problem. |

Coordination stores (`.agents/memories/`, `comms/`, `tasks/`, `suggestions/`) record repository work. They are the wrong grain for harness-edit experiments.

## Prior paper intake

Harness² (arXiv 2610.14224) lives at `research/context-priming-master/`. That intake used arXiv HTML markdown, not Docling. Lessons were later staged as the six skills above. `research/` is Cold Archive unless `--history` is passed.

## What this task changes

- Docling record of arXiv 2611.18856v2 under `research/sim-crsi-2611.18856/sources/`.
- Empty valid `sim.json` / `SIM.md`.
- `src/context/sim.py` plus `sim-status` / `sim-validate` / `sim-append`.

What it does not change: generation 0 profile, staged skills, retired learn loop, `--context` envelope.

> **Post-merge status (2026-12-27, `9be042991` + PR #85):** Pass 2 later added the deterministic `SimMatch` read path to `--context` (`[sim]` hits in `invariants_and_gotchas`, `sim:` status line in orientation) and seeded `sim.json` through `--rules`. Generation 0 profile, staged skills, and the retired learn loop are unchanged.
