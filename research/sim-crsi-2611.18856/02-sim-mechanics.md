# 02 — SIM mechanics

Read from Docling markdown §§3.2, D.1–D.3, F.6. This is the enforceable shape, not the paper's LLM loop.

## Entry matching (D.1)

> the proposer itself decides whether a diagnosis matches an existing root cause; no separate similarity model is used. Its choice is saved in the round's change manifest before evaluation. Entries are merged deterministically when their root-cause text is identical, preserving all attempts.

Implementation consequence: merge on exact `name` text. Do not add embeddings or fuzzy matchers.

## How proposer and selector are told to use SIM (D.2)

1. Treat entries as prior experience, with flexibility to choose a different edit.
2. Check the domain, benchmark, and model behind each entry.
3. Start with an existing diagnosis when it explains the current failure.
4. Reuse the rationale and reassess the edit after a benchmark or model change.
5. Revise, replace, or override a harness modification when new evidence warrants it.
6. Revisit a tested direction only when new evidence justifies it.
7. Create a new problem entry when existing diagnoses do not explain the failure.
8. Give task-specific evidence more weight in similar settings and less when both benchmark and model change.

These are optimizer instructions. This task stores the record they would read; it does not restore the optimizer.

## Stored record (D.3)

Paper schematic:

```
{ "next_id": 10, "carried_from": { "arm": <source run>, "domain": "coding_enriched", "into": <target run> }, "aliases": { "P6": "P5" }, "problems": [ ... ] }
```

Problem: `{id, name, opened_round, attempts[]}`.

Paper attempt: `{round, sample, accepted, backfilled, what, files, predicted, fixed, missed, passed, total, domain}`.

`predicted` is written before evaluation; `fixed` and `missed` after. `accepted` means the selector chose the edit even if some predicted fixes failed. Replaced edits stay in SIM (P8).

## Adaptation in this repository (`ainish-rag/sim/v1`)

Canonical file: `.agents/context-harness/sim.json`.

Kept from D.3: `next_id`, `carried_from`, `aliases`, `problems[]`, `id`, `name`, `opened_round`, `attempts[]`, `round`, `accepted`, `what`, `files`, `predicted`, `fixed`, `missed`, `passed`, `total`, `domain`.

Added because this harness is not a Terminal-Bench run:

- `rationale` — the paper stores rationale inside `a_ij`; we make it a required field so a later reader does not have to infer why from `what`.
- `benchmark`, `policy`, `harness_generation`, `recorded_at` — evaluation context named in §3.2 (`p_ij`) but only partly flattened in D.3's `domain` field.

Not carried into v1: `sample`, `backfilled`. Those are experiment-run bookkeeping, not needed for a deterministic schema.

Human render: `.agents/context-harness/SIM.md`, generated from JSON.

## Case-study lessons (F.6)

> Earlier rationale informs what to retain. ... Recording why an edit was made gives the optimizer a basis for assessing its continued relevance, beyond its presence in the inherited harness.

> A transferable rationale can require a different implementation. ... The need for completion evidence carries over; what counts as sufficient evidence changes.

> New outcomes add evidence to an existing diagnosis. P3 links a source diagnosis to further target interventions and their outcomes. ... The reusable experience includes the evidence behind a diagnosis, not only its name.

> Experience remains available after an edit is replaced. P8 retains the selected blocking attempt and its unresolved predictions after later edits change the behavior. The final harness alone would omit this part of the search history.

## What this repo implements now

- Validate, merge identical names, append, render.
- CLI: `ainish-context sim-status`, `sim-validate`, `sim-append`.
- Empty seed via `context-seed` / `--rules` (`seed_sim` inside `context_harness.seed()`); no invented history, no cross-repo attempt copies.
- Read path in `--context` (RPA ContextPrime): `render_matches` surfaces top matched problems as `[sim]` lines inside the 15% invariants budget; orientation shows `sim: absent | invalid | N problems / M attempts`; a present-but-invalid record degrades the envelope (`sim-invalid`) instead of passing as empty; the hot path never writes. See [`06-citation-ledger.md`](06-citation-ledger.md) row 5 for why the paper's full-memory read does not transfer.
