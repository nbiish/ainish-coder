---
name: SIM hit render budget + token-overlap scoring fix
overview: PR #84's SimMatch read path has two defects found by post-merge end-to-end
  verification on main: (1) a matched `[sim]` evidence block costs ~211 tokens but the
  invariants cap is 180 at the default symbol_anchored route (1200 tok x 15%) and 135 at
  the compact profile (900 tok x 15%), so a hit can never render at those tiers — the
  prior session's end-to-end claim only held at the 2600-token fresh_orient_first tier
  (cap 390); (2) _match_score counts each shared generic token once per field (name x3,
  what x2, files x1 = up to 6x per token), so near-miss tasks sharing repo-generic tokens
  (context, engine, sim, harness) score 12-15 over a MATCH_MIN_SCORE threshold of 2.
  Fix both deterministically: per-problem token de-duplication in scoring (substance, not
  repetition) and an adaptive compact hit format that fits the budget it is given.
todos:
  - id: plan-of-record
    content: Commit this plan on fix/sim-hit-render-budget with the COMMS line
    status: completed
  - id: scoring-dedup
    content: Score problems on de-duplicated token overlap (per-problem token set x
      weight, not per-field accumulation) in src/context/sim.py; add near-miss regression
      tests proving a generic-token task stays below threshold
    status: pending
  - id: adaptive-render
    content: Add a budget-aware compact hit format in _format_hit/render_matches so a
      matched hit renders within the invariants cap at every tier (default 180, compact
      135); full evidence fields still render when the cap allows
    status: pending
  - id: route-tier-tests
    content: Extend TestContextSimReadPath to drive run_context_command at the default
      route budget (no profile) and assert the [sim] hit reaches the envelope there,
      not only at compact
    status: pending
  - id: verify-pr85
    content: Run sim/index/context suites + dist gate + opsec gate; push to a PR against
      main; wait for CI and human review; do not self-merge
    status: pending
isProject: false
---

# SIM hit render budget + token-overlap scoring fix

## Evidence (2026-12-27, post-merge verification on main @ 9be042991)

- `sim.render_matches(data, 'Fresh agent repeats harness edits because context compiler cannot see them', 180, estimate=engine.estimate_tokens)` → **empty**, while `_format_hit` costs **211 tokens**; the same call at cap 390 renders the hit.
- `_match_score` probe on real P1: `'review the engine context injection code'` → 12; `'inspect the context harness settings'` → 15; a true-domain query → 21. Threshold is 2.
- Cause of (1): `render_invariants_section` is budgeted by `CONTEXT_SECTION_CAPS['invariants'] = 0.15`; default route budget comes from `context_budget_for('symbol_anchored') = 1200`; compact profile is 900 (`CONTEXT_PROFILES`); 15% of either is below the fixed 211-token block.
- Cause of (2): `_match_score` iterates `(name,3), (what,2)` and `files` x1 per token, so a single token present in all three fields adds 6 per problem; generic vocabulary inflates near-misses over the threshold of 2.

## Design

### Scoring: per-problem token de-duplication (substance over repetition)

Keep weights directional but count a token once per problem, taking the **max** weight it
earned across fields:

```
score = sum(max_weight(token)) for token in problem_token_weights ∩ task_tokens
```

- `name` token → 3; `what` token → 2; `files` token → 1 (a token in multiple fields earns
  its highest field weight, once).
- Threshold `MATCH_MIN_SCORE` rises from 2 to 4: with one vote per distinct token, the
  strongest single-token match is a name token (3), so 4 requires at least two distinct
  shared substance tokens. This was refined during implementation after probing showed
  de-dup alone still let "add context menus to the gui" score 3 over threshold 2.
- Re-score the probes and record the numbers in the task record.

**Decision — residual shared-subject overlap is signal, not noise.** P1's own name
("--context could not see past harness edits, so a fresh agent repeated or
second-guessed them") contains `context`, `harness`, `agent`, `edits`, `fresh`. A task
like "inspect the context harness settings" still scores `context`(3) + `harness`(3) = 6
under de-dup. That is legitimate: the task genuinely overlaps the problem's subject
words. What de-duplication kills is the 3x-per-token inflation (one token counting six
times across fields); it does not — and should not — erase real subject overlap.

### Rendering: adaptive within the cap

`_format_hit(problem)` currently emits a fixed 6-line block (~211 tok). Make it two-tier:

- **Full block** (existing format) when the remaining budget ≥ its cost.
- **Compact block** when only a smaller tier fits: `[sim] P1 <name clip 120> (1 attempt,
  r1: <what clip 90> -> fixed <fixed[0]>)` — a single line, target ≤ 60 tokens, dropping
  rationale/predicted/provenance (provenance pointer: run `ainish-context sim-status`).
- The compact tier is the floor: if even the compact form exceeds the remaining budget,
  render nothing for that problem (fail silent, as today).
- Ordering: rank first (unchanged `match_problems`), then pack greedily: try full, else
  compact, stop when budget exhausted. Keep `MATCH_MAX_HITS = 3`.
- Determinism: no randomization; same task + same SIM + same cap → same bytes.

### Tests

- `test_sim.py` (TestSimMatch): near-miss probes (generic-token task below/above threshold
  under new scoring, with the decision recorded above); compact-render test asserting a
  matched hit renders at cap 135 and cap 180 (not empty); full block at cap 400.
- `test_index.py` (TestContextSimReadPath): drive `run_context_command` with **no profile**
  (route default 1200/180 cap) and assert `[sim] P1` reaches the envelope; keep the
  compact-profile assertion; byte-identity of sim.json still holds.

## Verification targets

- `python3 -m unittest src/context/tests/test_sim.py src/context/tests/test_index.py` — all green.
- All 13 context-engine suites OK.
- `bash scripts/test-pqc-dist.sh` 471+ PASS (gate count may grow by new checks; record actual).
- End-to-end on the real repo: matching task at default route surfaces `[sim]` hit;
  unrelated task silent; `sim.json` byte-identical.
- CI green on the PR; human review; no self-merge.

## Not done here

- aiRPC → aiRPA rename (separate follow-up lane `airpa-rename`).
- Any change to the 15% invariants share (contractual in llms.txt/AGENTS.md).
