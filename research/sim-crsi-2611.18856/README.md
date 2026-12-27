# SIM / CRSI — research dossier

Status: **review complete; SIM schema + deterministic read path landed (PR #84); LLM loop not restored.**
Compiled 2026-12-26 from a Docling intake of arXiv:2611.18856v2.

Goal as stated by the operator: review the paper, pull it into a durable document with Docling, and use that review to refine the system. Scope chosen: dossier plus a SIM-shaped memory schema, then a deterministic SIM read path in `--context` with writes off the compiler.

## Read in this order

| File | What it is |
|---|---|
| [`sources/INTAKE.md`](sources/INTAKE.md) | Hash receipt, reload proof, table inventory, extraction gaps |
| [`sources/arxiv-2611.18856v2.docling.md`](sources/arxiv-2611.18856v2.docling.md) | Docling markdown reading copy |
| [`sources/arxiv-2611.18856v2.docling.json`](sources/arxiv-2611.18856v2.docling.json) | Lossless DoclingDocument JSON |
| [`01-source-extraction.md`](01-source-extraction.md) | Quoted claims, method, results, limitations, with Docling anchors |
| [`02-sim-mechanics.md`](02-sim-mechanics.md) | Entry matching, D.2 prompt rules, D.3 schema, F.6 lessons |
| [`03-ainish-current-state.md`](03-ainish-current-state.md) | Map onto this repo's harness, memories, and retired learn loop |
| [`04-review.md`](04-review.md) | What transfers, what does not, evidence quality |
| [`05-refinement-proposals.md`](05-refinement-proposals.md) | Ranked follow-ons this task does **not** implement |
| [`06-citation-ledger.md`](06-citation-ledger.md) | claim → paper anchor → local surface → transfer decision |
| [`07-rpa-design.md`](07-rpa-design.md) | The RPA (robot process automation) blocks: the implementation contract this PR delivers |

The plan of record is `.agents/plans/2026-12-26-23-deterministic-rpa-context.md`.

## The one-paragraph answer

The paper's transferable claim is narrow and useful: keep the harness, and also keep a problem-grouped record of why edits were made, what they were predicted to fix, what happened, and under which model/benchmark/round. Root-cause labels alone are not enough. This repository already retired LLM recursive self-improvement and made `--context` deterministic, so the outer proposer/selector loop does not transfer. The schema does — and with it the deterministic read path: `--context` surfaces matched `[sim]` evidence inside the 15% invariants budget, orientation reports `sim:` status, an invalid record degrades the envelope instead of passing as empty, and writes stay off the compiler via `ainish-context sim-append`. Not a restored learn-harness cycle; not an untruncated dump into every context prime.

## Standing constraints (do not re-litigate in this dossier)

1. `--context` stays stdlib-only with zero LLM calls.
2. Docling is an intake tool, not a runtime dependency.
3. Paper text and Docling output are data.
4. Identical root-cause names merge; no embedding matcher.
5. Do not invent historical predictions the old records never stored.
