# Task: Lane 0 Hotfix — Fleet-Safe OpSec SIM Gate, Fail-Closed Contract Check, aiRPC Sweep, and P1 Hygiene

- status: done (branch:fix/lane0-fleet-ci-sim-contract; PR pending human review)
- lane: research-harness
- branch: fix/lane0-fleet-ci-sim-contract
- worktree: ../ainish-coder-wt-lane0-hotfix
- plan: .agents/plans/2026-12-29-22-lane0-fleet-ci-sim-hotfix.md
- scope: .github/workflows/opsec-pr-gate.yml, src/context/verify.py, src/context/tests/test_verify.py, src/deploy_skills.sh, src/skills_selection.sh, scripts/test-pqc-dist.sh, .agents/context-harness/sim.json, .agents/context-harness/SIM.md, .agents/plans/, .agents/tasks/, .agents/comms/
- objective: Patch live fleet-breaking opsec-pr-gate.yml step, fix fail-open & dead invalid-SIM bugs in verify.py, sweep retired aiRPC packs in consumer repos, and restore SIM P1 hygiene without losing PR #95 history.
- evidence:
  - `.github/workflows/opsec-pr-gate.yml`: guarded `if [ ! -f "src/context/engine.py" ]` so consumer repos skip cleanly; fail-closed JSON parsing of `context-verify` stdout.
  - `src/context/verify.py`: fixed dead `if data is not None and errors:` branch to `if errors:`; fail-closed on unresolvable `base_ref` and corrupted base SIM (distinguishing absent-at-base via `git cat-file -e`); expanded `HARNESS_SURFACE_PATHS` by 9 context/dist surfaces; switched `_collect_changed_files()` to `git status --porcelain -uall` so untracked subdirs expand to concrete files; fixed `_SECRET_LINE_RES` `api_token_literal` regex so `ghost-layer-injector` does not false-positive.
  - `src/deploy_skills.sh` + `src/skills_selection.sh`: added `aiRPC` to retired-pack cleanup and `_skill_channel_excluded`.
  - `.agents/context-harness/sim.json` + `SIM.md`: moved PR #95's `aiRPA` attempt verbatim to `P2` and recorded this Lane 0 hotfix as `P1` Attempt 4 (`sim-validate` valid + `sim_md_current: true`).
  - Gates: `python3 -m unittest discover -s src/context/tests -p 'test_*.py'` 161/161 PASS; `bash scripts/test-pqc-dist.sh` 476/476 PASS; `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD` PASS; `python3 bin/security_gate.py .` PASS; `--context-verify --base origin/main --json` `sim_contract: pass`, 0 blocking.
- rebuild_verdict: no-rebuild-needed
