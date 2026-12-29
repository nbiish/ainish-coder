---
name: SIM/CRSI comprehensive research + implementation review and roadmap
overview: Re-examine the full arXiv:2611.18856 (SIM/CRSI) research dossier against the as-built
  deterministic RPA context tooling after PR #84 merged (9be042991) and PR #85 fix landed, then
  register every gap, stale claim, and state-of-the-art mechanism worth transferring in one
  prioritized plan. This is a review-and-decision document; phase execution lands in scoped PRs.
todos:
  - id: land-pr85
    content: Land PR #85 (render-budget, de-duplicated scoring, untrusted-text scrub, dist isolation) with CI green
    status: in_progress
  - id: phase-1-enforce-and-sign
    content: Make AGENTS.md #8 enforceable (verify/CI/hook) and close sim.json tampering + SIM.md drift gaps
    status: pending
  - id: phase-2-lifecycle
    content: Add problem status lifecycle, prediction-vs-outcome accounting, alias/carried_from resolution, and append concurrency safety
    status: pending
  - id: phase-3-provenance-and-eval
    content: Provenance-aware matching with evidence decay; local evaluation ledger with before/after deltas and paired statistics
    status: pending
  - id: phase-4-sota-analogs
    content: Evaluate deterministic analogs of D.2 reuse rules, Causal Improvement Graph, HarnessBank, ACE playbook dedup, compatible-interface field
    status: pending
  - id: docs-and-airpa-rename
    content: Correct stale dossier/plan/README claims and wrong sim-append CLI examples; land aiRPC -> aiRPA skill rename on its own PR
    status: completed
isProject: false
---

# Comprehensive SIM/CRSI review — research, implementation, and the road ahead

## 1. Where we are

| Landmark | State |
|---|---|
| arXiv:2611.18856v2 (*Self-Improvement Memory Enables Continual Recursive Self-Improvement*, Google Cloud AI / DeepMind / Penn State, 29 Nov 2026) | Docling-intake at `research/sim-crsi-2611.18856/sources/` (35 pages, 16 tables, reloadable JSON) |
| Research extraction | `01-source-extraction.md`, `02-sim-mechanics.md`, `03-ainish-current-state.md`, `04-review.md`, `05-refinement-proposals.md`, `06-citation-ledger.md` (12 transfer decisions), `07-rpa-design.md` (5 RPA blocks) |
| PR #84 — schema, CLI, read path, `--rules` seed, AGENTS.md #8 | **Merged** to `main` as `9be042991`; P1 attempt 1 recorded for the harness edit itself |
| PR #85 — post-merge defect fix | **Open** (`fix/sim-hit-render-budget`): compact hit tier, de-duplicated scoring + threshold 4, injection scrub hook, dist-gate HOME isolation; P1 attempt 2 |

Post-merge try-out of PR #84 on `main` caught two defects the original verification missed: a
211-token `[sim]` block that could never fit the 180-token default-route invariants cap, and
per-field score accumulation that let one generic token clear `MATCH_MIN_SCORE=2` six times
over. Both are fixed in PR #85. This plan steps back to review the whole research-to-code
transfer, not just those two defects.

## 2. Research position and what we deliberately did not transfer

The paper's **CRSI** loop is an LLM harness optimizer running N=10 rounds, k=5 candidate
edits, 5 rollouts/task, evolve-set feedback only, with proposer and selector reading **complete
SIM untruncated** (`docling.md:63-89`). Full SIM wins all 6 cross-dataset and 4 Opus→Gemini
settings (+2.43–4.35 cross-dataset, +3.60–11.33 cross-model; 9/10 coding pairs, mean +2.36,
95% CI [1.05, 3.68], p=0.003). Generation-chain CRSI can lose to fresh RSI (−0.8 on Gemini 4
Argon), and a self-modifying harness can game its evaluator (`docling.md:126-133,219-221`).

Our system is a **stdlib-only, zero-LLM, offline deterministic compiler** with a contractual
15% invariants budget and a signed canonical `AGENTS.md`. That rules out three central paper
mechanisms by design (ledger rows 5, 9, 10):

1. **No LLM proposer/selector loop.** `run_context_learn()` is retired in favour of a frozen
   generation-0 `prime-profile.json` (Harness² Fig. 7: refining without a reference regresses).
   Restoring it is an explicit operator decision, not an automatic upgrade.
2. **No full-SIM read.** Reading all entries untruncated breaks the 15% invariants cap and
   turns untrusted repo prose into instruction. PR #84 replaced it with top-3 budgeted `[sim]`
   hits; PR #85 makes those hits adaptive to the cap and scrubs them.
3. **No LLM judge / benchmark RSI scoring.** The paper's ~4h/round container evaluations and
   Gemini judge do not exist locally. Local referents are `bench-context.py`,
   `--context-verify`, and the 160-line AGENTS.md gate.

Everything else in the 12-row ledger transferred: SIM belongs to the optimizer (`.agents/context-harness/sim.json`), exact root-cause grouping, rationale + predicted vs observed + provenance, pre-evaluation predictions, retained rejected/replaced attempts, frozen baseline, provenance as data, and dormant `carried_from`/`aliases`.

## 3. As-built audit of the five RPA blocks

| Block | Contract (`07-rpa-design.md:37-70`) | As-built | Deviation / gap |
|---|---|---|---|
| **ContextPrime** | 4-section envelope, `SimMatch` + `SimStatusLine`, evidence-only, never writes | `engine.py:5057-5070` (orientation `sim:` line), `:5357-5370`, `:7323-7332` | SIM emitted *first* in invariants (plan says after memories/suggestions); two independent `read_state` calls per prime; orientation catches exceptions as `unreadable (...)` without setting `degraded` while invariants sets `sim_state="error"` |
| **SimMatch** | fail closed on invalid, top-N ranked token overlap, never full `SIM.md` | `sim.py:417-545` | PR #85 fixed budget fit, scoring de-dup, and scrub; still no provenance/recency weighting, no problem-status filter, greedy `break` on first over-budget block |
| **SimAppend** | validate, exact-name merge, append, rewrite `SIM.md`, working-agent only | `sim.py:137-381`, `engine.py:5507-5572` | No lock around read-modify-write; `next_id` not checked against existing IDs; no pre-eval timestamp or `fixed`/`missed` consistency check |
| **RulesSeed** | generation-0 seed of empty `sim.json` + `SIM.md`, never copy attempts | `context_harness.py:1147-1183`, `sim.py:327-333` | `seed_sim` does not re-render `SIM.md` if `sim.json` already exists (drift unchecked) |
| **CloseHarnessEdit** | required `sim-append` after edits to prime profile / staged skills / compiler / distributed contracts | `AGENTS.md:58-62`, `context_harness.py:1532-1538` | **Convention only** — no verify, CI, or hook enforces it; only 2 real attempts exist (P1 rounds 1–2) |

## 4. Gap register (prioritized)

### P0 — Integrity and enforcement

- **P0-1 `AGENTS.md #8` is unenforced.** `src/context/verify.py:310-489` checks GTS, plan anchors,
  diff scope, blast radius, DOX freshness, and live gotchas — zero SIM checks. No workflow in
  `.github/workflows/` runs `sim-validate` or `test_sim.py`; `scripts/setup-hooks.sh:20-67` pre-commit
  only scans 5 secret regexes; `bin/security_gate.py:59-85` checks only the canonical AGENTS.md
  hash. A PR can edit `src/context/engine.py` or staged skills with no `sim-append` and pass every gate.
  *Recommended:* add a `--context-verify`/`opsec-gate` diff check that detects harness-surface edits
  and requires a matching SIM attempt in the same PR (with an explicit documented waiver path), plus
  run `sim-validate` in CI.
- **P0-2 `sim.json` is unsigned and directly editable.** It is a tracked git file; `.agents/canonical/`
  signs only `AGENTS.md` (`engine.py:8826-8862`). `sim-validate` checks schema, length caps,
  `ACCEPTANCE_MARKERS`, and `SECRET_PATTERNS`, but a PR can forge `accepted`, `rationale`, or
  `predicted`/`fixed`. PR #85 closes the injection-scrub gap (`engine.py:5364-5371` now passes
  `scaffold.scrub_untrusted_excerpt` and collects flags), but provenance authenticity remains open.
  *Recommended:* ML-DSA sign `sim.json` with the existing canonical signer (`.agents/audit/`
  key, gitignored) and have `--context` downgrade to `sim-invalid` on signature mismatch;
  or split trusted metadata from editable prose. **Operator decision required.**
- **P0-3 No automated prediction-vs-outcome accounting.** `sim.py:137-164` requires `predicted`
  and `fixed`/`missed` lists but never checks their consistency, stores no pre-evaluation timestamp
  distinct from `recorded_at`, and computes no hit-rate. The paper's anti-reward-hacking discipline
  (Ethics `:221`, F.6 `:863`) wants accepted edits that failed their predictions retained visibly;
  P1 currently declares `missed: []` by self-report (`sim.json:28`).

### P1 — Memory quality, budget fairness, and correctness

- **P1-1 No problem status lifecycle.** Schema (`sim.py:195-226`) has no `resolved`/`stale`/
  `archived`/`superseded` status; `SimMatch` surfaces any problem regardless of age or outcome,
  and `_format_hit` renders only `attempts[-1]` (earlier rejected attempts and unresolved
  predictions are hidden from the prime, contrary to F.6/P8 retention).
- **P1-2 Exact-name dedup only; `aliases` and `carried_from` dormant.** `_resolve_problem`
  (`sim.py:336-341`) compares `name.strip()` with no normalization and never consults `aliases`.
  Paper D.3's P6→P5 alias merge and source→target run linkage are schema-validated
  (`sim.py:175-186`) but never read or populated. No cross-repo attempt copying (intentional).
- **P1-3 SIM can starve sibling invariants.** `engine.py:5364-5369` gives SIM the entire
  `invariants_cap` before `active_invariants_for(limit=5)` and `render_staged_skills`; there is
  no reserved sub-budget. `render_matches` uses `break` on the first over-budget block, so an
  expensive top hit suppresses smaller later hits. PR #85's compact tier mitigates but does not
  eliminate starvation.
- **P1-4 `SIM.md` drift and wrong CLI examples.** `scripts/test-pqc-dist.sh:1522-1523` only
  asserts `SIM.md` exists; `sim-validate` never checks `SIM.md == render_markdown(sim.json)`.
  Both documented `sim-append` examples are wrong: `.agents/context-harness/README.md:23`
  shows `--stdin < attempt.json` without the required `{name, attempt}` envelope (or flags),
  and `context_harness.py:1535` shows a positional name plus `--json < attempt.json`, but
  `--json` is a boolean output flag (`engine.py:9416`).
- **P1-5 CI/test coverage thin.** `.github/workflows/` runs no SIM tests; `scripts/test-pqc-dist.sh`
  has only 2 SIM assertions and its comment at `:1519` claims `sim-validate` is called when it is
  not. `TestContextSimReadPath` now covers 4 profiles (PR #85), but not `sim_state="error"`,
  tampered-but-schema-valid SIM, or `SIM.md` drift.
- **P1-6 Stale dossier/plan statements.** `07-rpa-design.md:83` says `render_invariants_section`
  has no SIM call; `05-refinement-proposals.md:3-21` calls landed work unimplemented;
  `03-ainish-current-state.md:40-46` denies `--context` envelope changes;
  `.agents/plans/2026-12-26-23-deterministic-rpa-context.md:44-49` says PR #84 is unmerged and
  no read path exists, and `:35` contradicts its own completed `citation-ledger` todo;
  `.agents/context-harness/README.md:3` still cites retired `--context-learn`.

### P2 — SOTA mechanisms not yet ported

- **P2-1 Provenance-aware matching and evidence decay (paper §3.3, D.2 rules 2/8, F.5).**
  `domain`, `benchmark`, `policy`, `harness_generation` are required and rendered but ignored by
  `_match_score`. A deterministic port can discount or exclude attempts from obsolete
  `harness_generation` or mismatched `domain` and decay evidence by `recorded_at` age.
- **P2-2 D.2 reuse rules as deterministic policy.** Paper rule 4 ("revisit only with new
  evidence") maps cleanly to a `superseded_by` / `last_revisited` check; rule 8 ("weight
  task-specific evidence by setting similarity") is a deterministic provenance-match bonus.
  Rules 1–3 (choose a different edit, revise/replace) require an LLM and remain out of scope.
- **P2-3 Append concurrency and cap safety.** `append_attempt` (`sim.py:344-381`) has no lock
  (contrast `context_harness.lock_path` at `:172`), appends before `write_sim` validates so a
  cap hit returns a whole-record error, and does not validate `next_id` against existing IDs.
  `files` paths are not checked for repo-relative / `..`, and `carried_from` values are
  interpolated verbatim into `SIM.md` (`sim.py:258-263`).
- **P2-4 Local evaluation ledger.** Paper §4.1/B.2–B.6 formalizes evolve/held-out isolation,
  pass@1 / pooled accuracy, source-retention trace, and paired statistics over independent runs.
  A deterministic local analog: record `bench-context.py`, `--context-verify`, 160-line gate,
  and 471-assertion dist gate before/after each harness edit in a dated ledger, with paired
  deltas — and never let `[sim]` read from the held-out evaluation set.

### P3 — Longer-horizon deterministic analogs

Causal Improvement Graph (root-cause → edit → outcome edges), HarnessBank component grouping
(frozen profile snapshots per subsystem), ACE playbook dedup (normalize near-identical root
causes), and a `compatible_interface_version` precondition field (paper §3.3, B.1) are all
representable in the existing JSON schema without an LLM. Each needs an operator decision on
schema versioning and migration before adoption.

## 5. Execution order and gates

| Phase | Deliverable | Gate |
|---|---|---|
| 0 | Land PR #85; fix `07-rpa-design.md`, `05-refinement-proposals.md`, `03-ainish-current-state.md`, plan `2026-12-26-23` stale claims and wrong CLI examples | CI green on #85; dist 471/471; unittest 156/156 |
| 1 | Enforce `CloseHarnessEdit` in verify/CI; sign or explicitly accept unsigned `sim.json`; check `SIM.md == render_markdown(sim.json)` | New negative tests (harness edit without SIM fails; tampered `sim.json` degrades or blocks); opsec PASS |
| 2 | Problem status lifecycle, pre-eval timestamp + `fixed`/`missed` consistency, alias resolution, append lock, `next_id`/path/`carried_from` validation | Schema migration test from v1 records; concurrency test; dist gate |
| 3 | Provenance-aware matching + decay; local before/after evaluation ledger | Route-tier tests (180/135 cap) with stale-generation evidence excluded; ledger read-back |
| 4 | Optional SOTA analogs (P3) and `aiRPC → aiRPA` skill rename on its own PR | Operator sign-off per item; dist gate + fleet status |

**Explicit non-goals:** restoring the LLM learn loop, reading full `SIM.md` into the prime,
LLM-judge benchmark scoring, and copying SIM attempts across consumer repos. Each is recorded
in `06-citation-ledger.md` with its paper anchor and rationale.

## 6. Decision points for the operator

1. **Sign `sim.json` with the ML-DSA canonical signer?** Strongest integrity control; adds key
   management to every `sim-append` and consumer seed.
2. **Hard-fail PRs on missing `sim-append` after harness edits?** Deterministic and enforceable,
   but requires defining the exact harness-surface diff detector and a waiver path.
3. **Add problem lifecycle + schema v1.1?** Enables resolved/stale filtering and D.2 reuse rules
   at the cost of a migration.
4. **Sequence of `aiRPC → aiRPA` rename** (todo `airpa-rename`, operator-confirmed verbiage fix):
   own branch/PR after PR #85, not folded into the SIM diff.
