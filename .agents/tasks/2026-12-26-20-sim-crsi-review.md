# Task: Review SIM/CRSI paper and add a memory schema

- status: done
- evidence: PR #84 https://github.com/nbiish/ainish-coder/pull/84; Docling 2.159.2 conversion SUCCESS, JSON reload 35 pages / 16 tables; `python3 -m unittest src/context/tests/test_sim.py src/context/tests/test_index.py` 12/12; `ainish-context sim-validate` ok on empty seed.
- lane: research-harness
- branch: docs/sim-crsi-review
- worktree: ../ainish-coder-wt-sim-review
- plan: .agents/plans/2026-12-26-20-sim-crsi-review.md
- objective: Intake arXiv 2611.18856 with Docling, write a review dossier, and add a deterministic SIM-shaped memory schema without restoring the LLM learn loop.
- scope: research/sim-crsi-2611.18856/, src/context/sim.py, src/context/engine.py, bin/ainish-context, .agents/context-harness/, src/context/tests/test_sim.py
