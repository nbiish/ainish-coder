# Task: Final Multi-Agent Collective Upgrade (PR #99)

- status: done
- lane: final-multi-agent-collective-upgrade
- branch: feat/final-multi-agent-collective-upgrade
- worktree: ../ainish-coder-wt-final-collective-upgrade
- plan: .agents/plans/2026-12-30-06-final-multi-agent-collective-upgrade.md
- scope: src/context/collective.py, src/context/verify.py, src/context/engine.py, src/context/index.py, src/context/sim.py, bin/ainish-context, bin/ainish-coder, scripts/opsec/sim-gate.py, src/deploy_opsec_ci.sh, .github/workflows/opsec-pr-gate.yml, scripts/bench-context.py, .agents/rag/bench-baseline.json, skills-to-distribute/skills/collective-review/, skills-to-distribute/skills/llms.txt, .agents/skills/llms.txt, scripts/test-pqc-dist.sh, src/context/tests/, .agents/context-harness/, .agents/wiki/, .agents/memories/, .agents/comms/, .agents/tasks/, .agents/plans/, .agents/suggestions/, research/video/WU7SEq2hYpY/KEY-FINDINGS.md, llms.txt, .agents/llms.txt, .agents/context-log/llms.txt
- objective: Implement the Final 9-Master Council Multi-Agent Collective Upgrade (Google EGM multi-lens Goldfish packet + drift + synthesis validator, operator sim-promote-lesson, collective-review skill, consumer sim-gate.py, CI Pareto baseline + provenance SimMatch probe, live repo hygiene & provenance closure, and signed repo sim/v2).
- verification:
  - `python3 -m unittest discover -s src/context/tests -p 'test_*.py'` -> 182/182 PASS
  - `python3 scripts/bench-context.py --compare-baseline .agents/rag/bench-baseline.json` -> 9/9 recall=1.000, 7/7 probes, Pareto verdict=pass
  - `./bin/ainish-context sim-validate --require-signed --json` -> `ok: true`, `ainish-rag/sim/v2`, 7 problems (`P1`–`P7`), `signature_status: ok` (FIPS 204 ML-DSA-65 verified)
  - `python3 scripts/opsec/sim-gate.py --require-signed .` -> `PASS (valid (sig=ok))`
  - `bash scripts/test-pqc-dist.sh` -> 504/504 PASS, zero `~/.config/ainish-coder/targets.txt` leak verified by SHA-256 read-back
  - `./bin/ainish-context context-verify`, `python3 bin/security_gate.py .`, `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD` -> all verified clean (0 blocking)
- rebuild_verdict: no-rebuild-needed
