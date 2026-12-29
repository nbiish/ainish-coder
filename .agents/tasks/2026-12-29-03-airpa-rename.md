# Task: Rename distributed aiRPC skill to aiRPA

- status: done (branch:chore/airpa-rename; PR pending)
- lane: research-harness
- branch: chore/airpa-rename
- worktree: ../ainish-coder-wt-airpa
- plan: .agents/plans/2026-12-26-23-deterministic-rpa-context.md (todo `airpa-rename`); .agents/plans/2026-12-27-19-sim-crsi-comprehensive-review.md (todo `docs-and-airpa-rename`)
- objective: Operator-confirmed verbiage correction — RPA (robot process automation), never RPC — applied to the distributed skill, its live references, memory/task records, and SIM.
- evidence:
  - `git mv skills-to-distribute/skills/aiRPC skills-to-distribute/skills/aiRPA` (4 tracked files: `SKILL.md`, `references/bridge.mjs`, `references/canvas-app.tsx`, `references/protocol.md`).
  - Brand tokens renamed: `aiRPC`/`aiRpc`/`AiRpc`/`AIRPC`/`airpc` → `aiRPA`/`aiRpa`/`AiRpa`/`AIRPA`/`airpa`, including `$AIRPA_HOME`, `~/.airpa`, `aiRpaBlock`, `AiRpaBlock*`, `airpa:` CLI prefix, and both skill indexes (`skills-to-distribute/skills/llms.txt`, `.agents/skills/llms.txt`). Wire protocol `/rpc` and `/rpc/wait` endpoints and the generic "RPC call" wire description kept for protocol v1 compatibility.
  - `git grep -inE 'ai[-_ ]?rpc'` across `skills-to-distribute/` and `.agents/skills/llms.txt`: no live brand references remain.
  - `node --check skills-to-distribute/skills/aiRPA/references/bridge.mjs` OK; live `serve → status → stop` smoke under an isolated `AIRPA_HOME` passed with clean shutdown.
  - `bash scripts/test-pqc-dist.sh` 471/471 PASS; `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD` PASS (0 active findings across 29 rules); `sim-validate` valid; `--context-verify --base origin/main --json` `sim_contract: pass`, `new_attempts: 1`.
  - Recorded P1 attempt 4 via `ainish-context sim-append --stdin` per AGENTS.md #8 (the new SIM contract gate required it for this `skills-to-distribute/skills` edit).
