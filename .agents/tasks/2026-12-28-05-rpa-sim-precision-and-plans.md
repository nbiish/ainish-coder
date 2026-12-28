# Task: High-Precision RPA Context Architecture, SIM Precision Slice, and Cross-Agent Synthesis Plan

- status: implementing
- lane: research-harness
- branch: feat/rpa-sim-precision-and-plans
- worktree: ../ainish-coder-wt-rpa-sim-precision
- plan: .agents/plans/2026-12-28-05-rpa-sim-precision-architecture.md
- scope: .agents/plans/, .agents/tasks/, .agents/comms/, .agents/memories/, .agents/suggestions/, .agents/context-harness/, .agents/context-log/llms.txt, src/context/sim.py, src/context/engine.py, src/context/verify.py, src/context/index.py, src/context/tests/, bin/ainish-context, scripts/bench-context.py, llms.txt
- objective: Review arXiv:2611.18856v2 plus 14 relative citations and all waiting PRs (#84-#88), author an RPA-blocks master architecture plan, ship a non-conflicting precision implementation slice fixing live SIM/invariants/Goldfish bugs, and author a separate Cross-Agent Synthesis & Full-Implementation Plan.
- progress:
  - Audited Docling record of arXiv:2611.18856v2 (full text, references, Table 8, Appendices A-F), Harness² Phase 0/as-built dossiers, live src/context/*.py, deploy_opsec_ci.sh, and PRs #84-#88.
  - Caught fleet-breaking PR #87 CI step (`opsec-pr-gate.yml` runs `python3 src/context/engine.py` unconditionally on consumer repos), dead `sim-status` drill-down pointer, E.4.1 Problem-Only compact regression, `ACCEPTANCE_MARKERS` false positives (`coverage`, `freshness`), invariants starvation + binary rollover + double `read_state()`, missing Goldfish `[sim]` selector, dead v1 `prime-profile.json` caps, and hash-only `AGENTS.sig` fast-path check.
  - Committed Plan 1 and opened isolated worktree off `origin/main` (`3083c393d`).
