# Self-Improvement Memory

- format: `ainish-rag/sim/v1`
- next_id: 2
- problems: 1

This file is generated from `sim.json`. Do not edit it by hand.
Memory belongs to the harness optimizer, not the task-solving policy.

## P1: --context could not see past harness edits, so a fresh agent repeated or second-guessed them

- opened_round: 1
- attempts: 1

### Attempt 1 (round 1)

- accepted: true
- what: Add a deterministic SimMatch read path to --context (matched [sim] hits in invariants, sim: status line in orientation, sim-invalid degradation) and seed empty sim.json from context-seed/--rules
- rationale: arXiv 2611.18856 3.2/E.4.1: rationale and outcomes must travel with the diagnosis; the paper's untruncated full read violates the envelope budget, so matched budgeted hits only. Research dossier 06-citation-ledger row 5, 07-rpa-design.md (RPA blocks).
- files: src/context/sim.py, src/context/engine.py, src/context/context_harness.py, AGENTS.md, llms.txt, .agents/llms.txt, scripts/test-pqc-dist.sh
- predicted: sim-read-path-tests, dist-gate-sim-seed, agpats-160-line-gate
- fixed: sim-read-path-tests, dist-gate-sim-seed, agpats-160-line-gate
- missed: (none)
- passed/total: 3/3
- provenance: domain=context-compiler; benchmark=unittest test_sim.py+test_index.py; scripts/test-pqc-dist.sh; policy=deterministic-v2; harness_generation=0; recorded_at=2026-12-26T21:55:00Z
