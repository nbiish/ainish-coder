# Task: Live Evergreen `--context-consolidate` Sweep & Post-v2 Cleanup

- status: done
- verification: 4 folders consolidated in 1.224s (12 old files -> 4 evergreen digests, 3 newest protected in all 5 folders, 8 [STALE-REF] items auto-demoted to Cold Archive, 18 retired Hermes/deleted-crate bullets pruned via --context-digest --prune); 134/134 Python tests; 453/453 test-pqc-dist.sh; 9/9 bench-context.py recall=1.000; opsec-gate PASS; --context-verify PASS
- lane: housekeeping
- branch: chore/consolidate-v2-sweep
- worktree: ../ainish-coder-wt-consolidate-v2
- plan: .agents/plans/2026-12-23-22-consolidate-v2-sweep.md
- objective: Run the first live Deterministic Context Compiler v2 evergreen `--context-consolidate` sweep across `.agents/` folders, prune obsolete retired-Hermes bullets via `--context-digest --prune`, keep `scripts/bench-context.py` rotation-safe, verify all gates, and merge cleanly.
- scope: .agents/memories/, .agents/comms/, .agents/tasks/, .agents/plans/, .agents/suggestions/, scripts/bench-context.py
