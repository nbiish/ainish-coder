# Task: Symbol-Level `[STALE-REF]` Liveness & Lockfile Manifest Refresh

- status: done
- verification: 135/135 Python tests passed; scripts/test-pqc-dist.sh 453/453 passed; scripts/bench-context.py 9/9 recall=1.000 p50=145.0ms v2_probes=4/4; 0 false positives across 381 live digest bullets; generate_sbom() canonical repo_name fix + audit lock --update PASS (0 drift); opsec-gate PASS
- lane: context-engineering
- branch: feat/evergreen-symbol-liveness
- worktree: ../ainish-coder-wt-symlive
- plan: .agents/plans/2026-12-24-19-evergreen-symbol-liveness.md
- objective: Add 3-layer zero-false-positive symbol-level `[STALE-REF]` liveness checking in `src/context/evergreen.py`, `src/context/index.py`, and `src/context/engine.py`, fix `generate_sbom()` worktree-name leak, and refresh drifted `.agents/audit/lockfile-manifest.json` (`src/pqc-secrets/Cargo.lock`).
- scope: src/context/evergreen.py, src/context/index.py, src/context/engine.py, src/context/tests/test_evergreen.py, scripts/bench-context.py, .agents/audit/, .agents/plans/, .agents/tasks/, .agents/comms/
