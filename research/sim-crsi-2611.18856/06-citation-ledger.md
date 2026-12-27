# 06 — Citation ledger: claim → anchor → local surface → transfer decision

Every row: what the paper claims, where it claims it (Docling markdown anchor), where this repo
puts it, and whether it transfers. Sources: `sources/` Docling record for arXiv 2611.18856v2,
[02-sim-mechanics.md](02-sim-mechanics.md), [04-review.md](04-review.md), the Harness² dossier at
[../context-priming-master/](../context-priming-master/), and the live compiler.

| # | Claim | Paper anchor | Local surface | Transfer decision |
|---|---|---|---|---|
| 1 | SIM belongs to the harness optimizer, not the task-solving policy | §Abstract, §3.2 | `.agents/context-harness/sim.json` (harness store, not agent memory) | **Keep.** Task-agent memory (`memories/`) stays coordination-only; SIM rides with the harness. |
| 2 | Group by recurring problem; merge entries with identical root-cause text | D.1, D.3 | `sim.append_attempt` exact-`name` merge (`src/context/sim.py`) | **Keep.** Exact-name merge, no embeddings — the paper's own determinism. |
| 3 | Record rationale, predicted vs observed outcomes, provenance | §3.2 tuple | required attempt fields; `validate_attempt` refuses omissions | **Keep.** `rationale` promoted to required (paper stores it inside `a_ij`); `benchmark`/`policy`/`harness_generation` flatten §3.2's evaluation context. |
| 4 | Predictions are written before evaluation | §3.2 | `sim-append` refuses an attempt with no `predicted` list | **Keep.** Empty lists allowed (an unevaluated attempt is honest), missing list refused. |
| 5 | Proposer and selector read all entries, untruncated | §3.2 | `render_matches` in `render_invariants_section`: top-3 matched problems, token-capped | **Do not transfer.** Full-memory read violates the envelope's token budget and injects untrusted prose as instruction. Matched, budgeted hits only (15% invariants share). |
| 6 | Root-cause-only memory is insufficient (Problem-Only underperforms Full SIM) | E.4.1 | `[sim]` hit carries latest rationale, what, predicted/fixed/missed, provenance | **Keep.** The hit is the evidence, not the name — E.4.1's finding, adapted to one matched block. |
| 7 | Replaced/failed attempts stay in memory | F.6, P8 | append-only store; `rejected/` keeps refusals, SIM keeps accepted-then-replaced | **Keep.** No attempt is ever rewritten; history is the artifact. |
| 8 | Frozen baseline required to judge refinement | Harness² Fig. 7 (2610.14224) | generation-0 `prime-profile.json` (`frozen-baseline-first`) | **Keep.** SIM attempts record `harness_generation`; 0 stays the comparison point. |
| 9 | Proposer/selector LLM loop drives the gains | §3.2, §4 | `run_context_learn()` retired; `--context` stdlib, zero LLM calls | **Do not transfer.** Phase 0 found the circular gate; this repo's gain must come from the record, not the loop. Restoring it is an operator decision, not this task's. |
| 10 | CRSI continues across model/benchmark changes | §5, Table 3 | `read_state` + `sim:` orientation line; matching weights domain-agnostic tokens | **Partial.** Cross-model claims are descriptive (one run per non-coding domain); this repo's referents stay `bench-context.py`, task records, `--context-verify`. |
| 11 | Domain/benchmark/model checking before reuse (prompt rules) | D.2 rules 2, 8 | provenance fields surfaced in every `[sim]` hit | **Keep, as data.** The rules govern an optimizer this repo does not run; surfacing provenance gives a human/agent reader the same check. |
| 12 | Memory carried across runs via `carried_from`/`aliases` | D.3 schematic | schema keeps `carried_from`, `aliases`; `seed_sim` never copies attempts | **Keep, dormant.** Fleet seeding of live attempts is a later operator decision; consumer repos get an empty valid record only. |

## Verification of this ledger

- Rows 1–4, 6–8, 11 are enforced by `src/context/tests/test_sim.py` (schema) and
  `src/context/tests/test_index.py` (`TestContextSimReadPath`: match, no-dump, invalid-degrades,
  absent-not-degraded, no hot-path mutation).
- Rows 5, 9, 10 are refusals encoded in code: `render_matches` caps (`MATCH_MAX_HITS`, token
  budget), zero LLM calls on the hot path, local referents only.
- Read-back: row text cross-checked against `02-sim-mechanics.md` quotes and the Docling markdown
  in `sources/`; no row cites the HTML scrape.
