# 05 — Ranked refinement proposals

These are follow-ons. This task implements only the schema, validator, CLI, empty seed, and dossier.

> **Post-merge status (2026-12-27, `9be042991` + PR #85):** Proposals #1, #2, and #3 landed — P1 records real harness edits in `sim.json`, `--context` surfaces budgeted `[sim]` hits, and `--rules` seeds an empty valid `sim.json` in consumer repos. #4 remains deferred to an operator decision on restoring LLM RSI.

## 1. Write SIM on real harness edits (highest, smallest)

When `prime-profile.json`, a staged skill, or another harness file changes, append a SIM attempt with rationale, predicted probes, observed `bench-context.py` / `--context-verify` results, and provenance. Without writes, the schema stays empty and the paper's lesson is unused.

Settled by: a later task that records at least one real harness edit with predicted and observed fields filled from a command, not from prose.

## 2. Query-matched SIM hits in `--context` (medium)

Surface matching problem names and latest outcomes in `invariants_and_gotchas` when the task text overlaps a root cause. Do **not** inject the full untruncated memory. The paper's read-all rule conflicts with this compiler's budget.

Settled by: a retrieval probe showing a matching SIM hit appears, and an unrelated task does not dump every entry.

## 3. Carry SIM across `--rules` targets (medium)

If consumer repos inherit a context harness, they need the memory that explains it. Seed an empty `sim.json` at generation 0; do not copy this repo's attempts into another repo's provenance.

Settled by: `--rules` writes a valid empty SIM and `sim-validate` passes in a scratch target.

## 4. Restore a gated improvement loop (low until 1–2 exist)

Only after SIM has real records, and only if an operator reopens LLM RSI. Any restored loop must keep the improver blind to gate internals, require an external outcome referent, and read SIM as data. The retired learn-harness failures still apply.

Settled by: an explicit operator decision, not by this review.

## 5. Fleet / cross-machine SIM (low)

`carried_from` exists for source→target continuation. Federation already moves git state. Do not put SIM in the federation CoD ledger; that feed is terse machine state, not harness-edit history.

Settled by: a continuation across two machines that needs `carried_from` filled from a real source run.
