# Task: Implement SOTERIA-style GTS transitions and OutfitterBench commitment-conflict monitor

- status: done
- tests: 119/119 passed in 2.509s; benchmark compliance=1.000/3of3/2of2 utility=1.000 efficiency=1.039/1k tok p50=157.4ms
- lane: context-engineering
- branch: feat/gts-invariants-and-conflicts
- worktree: ../ainish-coder-wt-invariants
- plan: .agents/plans/2026-12-21-18-gts-invariants-and-conflicts.md
- objective: Add deterministic guarded transitions with recovery edges, cross-agent/cross-machine commitment-conflict detection, pre-edit `context-check` CLI, and separate Compliance/Utility/Efficiency benchmark axes.
- scope: src/context/invariants.py, src/context/engine.py, scripts/bench-context.py, src/context/tests/test_invariants.py, .agents/wiki/
