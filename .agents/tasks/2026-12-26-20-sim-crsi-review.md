# Task: Review SIM/CRSI paper and add a memory schema

- status: done
- evidence: PR #84 https://github.com/nbiish/ainish-coder/pull/84; Docling 2.159.2 conversion SUCCESS, JSON reload 35 pages / 16 tables; `python3 -m unittest src/context/tests/test_sim.py src/context/tests/test_index.py` 19/19 (read-path tests added); `ainish-context sim-validate` ok (1 problem, 1 attempt); `bash scripts/test-pqc-dist.sh` 471/471 PASS incl. new consumer-repo sim.json seed checks and the 160-line gate at 160/160; AGENTS.md 160/160 lines.
- lane: research-harness
- branch: docs/sim-crsi-review
- worktree: ../ainish-coder-wt-sim-review
- plan: .agents/plans/2026-12-26-23-deterministic-rpa-context.md (supersedes 2026-12-26-20-sim-crsi-review.md for pass 2)
- objective: Intake arXiv 2611.18856 with Docling, write a review dossier, add a deterministic SIM-shaped memory schema without restoring the LLM learn loop, then (pass 2) integrate the deterministic SIM read path into `--context` and seed it through `--rules`.
- scope: research/sim-crsi-2611.18856/, src/context/sim.py, src/context/engine.py, src/context/context_harness.py, bin/ainish-context, .agents/context-harness/, src/context/tests/test_sim.py, src/context/tests/test_index.py, AGENTS.md, llms.txt, .agents/llms.txt, .agents/context-log/llms.txt, .agents/context-harness/README.md, scripts/test-pqc-dist.sh
- follow-up: aiRPC → aiRPA skill rename landed on branch `chore/airpa-rename` after #84 merged (operator-confirmed verbiage correction; plan todo `airpa-rename` completed).
