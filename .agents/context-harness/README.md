# `.agents/context-harness/` — the per-repo context harness

Written by `ainish-coder --rules` at generation 0, and by `ainish-coder --context-learn` thereafter.

| File | What it is |
|---|---|
| `prime-profile.json` | Bounded retrieval tuning for this repository only. Numbers and short token lists; nothing here can execute. |
| `skills/<name>/` | STAGED skills. Reached only through `--context`, never auto-loaded. |
| `EXPERIENCE.md` | Why the live generation is what it is, with the evidence behind it. |
| `sim.json` | Self-Improvement Memory: harness problems grouped by root cause, with rationale, predicted vs observed outcomes, and provenance. Canonical store (`ainish-rag/sim/v1`). |
| `SIM.md` | Human render of `sim.json`. Generated; do not edit by hand. |
| `history/` | Every past generation, immutable. |
| `rejected/` | Proposals refused, with the condition that refused them. |

## Self-Improvement Memory

SIM records harness-edit history: why each edit was made, what it predicted, what was observed. It does not propose or select edits.

Read it through `ainish-coder --context "<task>"` — matched past edits surface as `[sim]` lines in `invariants_and_gotchas` (advisory evidence), and orientation shows `sim: absent | invalid | N problems / M attempts`. Write it only off the compiler:

    ainish-context sim-status
    ainish-context sim-validate
    ainish-context sim-append --stdin < attempt.json

## Rollback in three lines

    ls .agents/context-harness/history/
    ainish-coder --context-rollback <generation>
    ainish-coder --context-status

## Revoking a promoted skill

    rm -rf .agents/skills/learned-<name>/

A promoted pack is standing prompt surface for every agent harness in this repository.
That is why the learner never promotes; only you do.
