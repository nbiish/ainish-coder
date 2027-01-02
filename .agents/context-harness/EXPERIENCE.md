# Context harness — experience (generation 0)

- updated: 2027-01-02T05:55:00+00:00
- fingerprint: `4e02eea77ff7f9d9`
- components: 6 tuned value(s), 0 domain hint(s), 6 staged skill(s) (see `.agents/context-harness/skills/`)
- sim_store: `.agents/context-harness/sim.json` (`ainish-rag/sim/v2`, ML-DSA-65 signed)

## Why this generation was adopted

Generation 0 remains the frozen retrieval baseline (`.agents/rag/bench-baseline.json`) while harness edits are tracked in signed Self-Improvement Memory (`SIM.md` / `sim.json`) and curated staged skills under `.agents/context-harness/skills/`.

## Evidence

- Baseline calibration: `prime-profile.json` (`generation: 0`) verified by `scripts/bench-context.py --compare-baseline .agents/rag/bench-baseline.json`.
- Harness edit history: `.agents/context-harness/SIM.md` (`P1`–`P10+`).

## Rollback

Copy any `history/*.json` back to `prime-profile.json`, or run `ainish-coder --context-rollback <generation>`.
