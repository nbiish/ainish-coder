# Task: Enforce SIM contract, SIM.md drift check, and stale-doc corrections

- status: done (branch:feat/sim-enforcement-and-docs; PR pending)
- lane: research-harness
- branch: feat/sim-enforcement-and-docs
- worktree: ../ainish-coder-wt-sim-enforce
- objective: Implement three prioritized suggestions from `.agents/plans/2026-12-27-19-sim-crsi-comprehensive-review.md`:
  1. P0-1 / P1-5: make AGENTS.md #8 enforceable in `--context-verify` and the managed PR OpSec workflow; run `sim-validate` in CI.
  2. P1-4: fail `sim-validate` on `SIM.md` drift; fix both wrong `sim-append` CLI examples and the retired `--context-learn` reference.
  3. P1-6: correct stale post-#84 claims in `07-rpa-design.md`, `05-refinement-proposals.md`, `03-ainish-current-state.md`, and plan `2026-12-26-23`.
- evidence:
  - `_check_sim_contract` in `src/context/verify.py` detects edits to `HARNESS_SURFACE_PATHS` and blocks with `sim_append_required` unless `.agents/context-harness/sim.json` changed and contains at least one attempt absent from the base ref; also fails closed on an invalid SIM store.
  - `.github/workflows/opsec-pr-gate.yml` gains a fail-closed PR step running `sim-validate` and failing on `sim_append_required` only (other `--context-verify` blocking checks such as `PLAN_EXISTS` are not turned into gates). Managed workflow: propagates to consumer repos via `--rules`.
  - `sim.check_sim_md_drift` compares `SIM.md` with `render_markdown(sim.json)`; `run_sim_validate` appends drift errors and reports `sim_md_current`.
  - Both documented `sim-append` examples repaired to the real CLI (`--stdin` with `{name, attempt}` envelope, or full flag form); `--json` noted as output-only.
  - Dogfooded: this PR's own harness edits blocked `sim_append_required` until P1 attempt 3 was recorded via `ainish-context sim-append --stdin`; then `sim_contract: pass`, `new_attempts: 1`.
  - Gates: `python3 -m unittest discover -s src/context/tests -p 'test_*.py'` 159/159; `bash scripts/test-pqc-dist.sh` 471/471 PASS; `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD` PASS (0 active findings across 29 rules); `ainish-context sim-validate` valid; `--context-verify --base origin/main --json` sim_contract pass.
- follow-up: remaining roadmap items in `.agents/plans/2026-12-27-19-sim-crsi-comprehensive-review.md` (P0-2 SIM signing, P1-1 lifecycle, P2 provenance-aware matching / eval ledger); `aiRPC → aiRPA` rename landed on `chore/airpa-rename`.
