---
plan_format: ainish/plan/v1
slug: lane0-fleet-ci-sim-hotfix
date: 2026-12-29
status: done
branch: fix/lane0-fleet-ci-sim-contract
worktree: ../ainish-coder-wt-lane0-hotfix
task_record: .agents/tasks/2026-12-29-22-lane0-fleet-ci-sim-hotfix.md
operator: masters-council-lane0
---

# Plan: Lane 0 Hotfix — Fleet-Safe OpSec SIM Gate, Fail-Closed Contract Check, aiRPC Sweep, and P1 Hygiene

## 1. Problem

Following the merge of PR #87 (`c8bd15bc0`) and PR #95 (`5ede3db89`), four concrete operational defects are live on `main`: (1) `.github/workflows/opsec-pr-gate.yml` unconditionally executes `python3 src/context/engine.py`, breaking PR CI in every enrolled consumer repository that receives the managed workflow via `src/deploy_opsec_ci.sh`; (2) `src/context/verify.py` silently falls open when `git show <base_ref>:...` fails, skips invalid-SIM blocking because `load_sim()` returns `(None, errors)` while `_check_sim_contract()` checks `if data is not None and errors:`, omits 9 harness/distribution paths, and false-positives on `ghost-layer-injector` in COMMS templates; (3) `src/deploy_skills.sh` and `src/skills_selection.sh` do not sweep renamed `aiRPC` copies from consumer targets; and (4) PR #95's skill rebrand was recorded as Attempt 4 of SIM `P1`, displacing `P1`'s context-compiler `latest` entry.

## 2. Anchor Facts

- Latest `origin/main` is `5ede3db89` (PR #87 + PR #95 merged) — established by `git fetch origin` and `git log`.
- `src/deploy_opsec_ci.sh` copies `.github/workflows/opsec-pr-gate.yml` verbatim into enrolled consumer repositories, which do not vendor `src/context/engine.py` — established by reading `src/deploy_opsec_ci.sh` and `.github/workflows/opsec-pr-gate.yml`.
- `src/context/verify.py` `_check_sim_contract()` checks `if data is not None and errors:` (dead code because `src/context/sim.py` `load_sim()` returns `(None, errors)` on invalid JSON/schema), falls open on `except (subprocess.CalledProcessError, ValueError, TypeError)`, and omits 9 context/distribution paths from `HARNESS_SURFACE_PATHS` — established by reading `src/context/verify.py` and `src/context/sim.py`.
- `src/context/verify.py` `_SECRET_LINE_RES` matches `ghost-layer-injector` (`gho` prefix without `_`) in daily COMMS templates — established by reading `src/context/verify.py`.
- `src/deploy_skills.sh` and `src/skills_selection.sh` sweep retired packs (`code-security`, `llm-security`, `production-security`, `context-orchestration`, `orchestrate-subagent-masters`) but do not list `aiRPC` after its rename to `skills-to-distribute/skills/aiRPA/SKILL.md` — established by reading both scripts and `scripts/test-pqc-dist.sh`.
- `.agents/context-harness/sim.json` currently stores PR #95's `aiRPC -> aiRPA` rename as `P1` Attempt 4, displacing `P1`'s context-compiler edits from `attempts[-1]` — established by reading `.agents/context-harness/sim.json`.

## 3. Plan

### Threat model

**Asset:** PR CI availability across all consumer repos enrolled via `--rules`, integrity of `AGENTS.md` #8 enforcement in `src/context/verify.py`, consumer `.agents/skills/` hygiene, and accuracy of SIM `P1`.
**Threats:** Unguarded `engine.py` invocation in managed `opsec-pr-gate.yml` breaks every consumer PR; fail-open base lookup and dead invalid-SIM guard let tampered or unrecorded harness edits bypass verification; stale `aiRPC` packs linger in targets as conflicting prompt surface; polluted `P1` latest attempt misleads `--context`.
**Controls:** Guarded consumer-repo workflow step tested in `scripts/test-pqc-dist.sh`, strict fail-closed base-ref and invalid-SIM checks with negative unit tests, retired `aiRPC` sweep, and lossless re-homing of PR #95's attempt to `P2` + new `P1` attempt recorded off-compiler.

### Goals

- Guard `.github/workflows/opsec-pr-gate.yml` so consumer repos without `src/context/engine.py` skip cleanly while `ainish-coder` runs fail-closed `sim-validate` + `context-verify` with guarded JSON parsing.
- Make `src/context/verify.py` fail closed on invalid SIM, unresolvable `base_ref`, and corrupted base `sim.json`; complete `HARNESS_SURFACE_PATHS`; fix `api_token_literal` false positive on `ghost-layer-injector`.
- Add `aiRPC` to retired-pack cleanup in `src/deploy_skills.sh` and `_skill_channel_excluded` in `src/skills_selection.sh`, verified by `scripts/test-pqc-dist.sh`.
- Preserve PR #95's `aiRPC -> aiRPA` SIM attempt verbatim under its own problem `P2` and append this hotfix as `P1` Attempt 4, regenerating `SIM.md` cleanly.

### Non-goals

- Implementing `sim-show`, E.4.1 micro-evidence hits, or `GoldfishSimSelector` here (those land in Lane 1 via rebased PR #89).
- Implementing `sim/v2` ML-DSA-65 signing or `prime-profile.json` v2 caps here (those land in Lane 2).
- Self-merging this PR.

### Files and symbols

- `.github/workflows/opsec-pr-gate.yml` — guard `if [ ! -f "src/context/engine.py" ]` + fail-closed JSON parse guard.
- `src/context/verify.py` — `_SECRET_LINE_RES`, `HARNESS_SURFACE_PATHS`, `_check_sim_contract()`.
- `src/deploy_skills.sh`, `src/skills_selection.sh` — add `aiRPC` to retired sweep and channel exclusion.
- `src/context/tests/test_verify.py` — negative tests for invalid SIM, unresolvable base ref, corrupted base SIM, expanded `HARNESS_SURFACE_PATHS`, and `ghost-layer-injector` vs synthetic `ghp_` token.
- `scripts/test-pqc-dist.sh` — assertions for `aiRPC` cleanup/exclusion and consumer-repo `opsec-pr-gate.yml` guard.
- `.agents/context-harness/sim.json`, `.agents/context-harness/SIM.md` — move PR #95 attempt verbatim to `P2`, append Lane 0 hotfix to `P1`.

## 4. Clarifications

### 4.1 Executing Lane 0 before rebasing PR #89

- **Question:** Should Lane 0 land as its own minimal hotfix PR off `origin/main` (`5ede3db89`)?
- **Selected:** Yes — operator approved the Masters Council's 3-lane coalescence sequence ("You can proceed").
- **asked:** operator
- **resolved by:** operator reply approving Lane 0 -> Lane 1 -> Lane 2.

## 5. Todos

- [x] **T1** Guard `.github/workflows/opsec-pr-gate.yml` for consumer repos and fail closed on non-JSON `context-verify` output.
  - from: §3 | done when: step skips cleanly when `src/context/engine.py` is absent and fails closed on parse errors | verify: `bash scripts/test-pqc-dist.sh`
- [x] **T2** Fix `src/context/verify.py` (`if errors:`, fail-closed `git show`/base lookup, 9 missing `HARNESS_SURFACE_PATHS`, `api_token_literal` regex) and add regression tests in `src/context/tests/test_verify.py`.
  - from: §3 | done when: all negative and positive tests pass | verify: `python3 -m unittest src/context/tests/test_verify.py`
- [x] **T3** Add `aiRPC` to retired-pack cleanup in `src/deploy_skills.sh` and `_skill_channel_excluded` in `src/skills_selection.sh`, with assertions in `scripts/test-pqc-dist.sh`.
  - from: §3 | done when: dist gate verifies `aiRPC` removal and consumer-repo workflow guard | verify: `bash scripts/test-pqc-dist.sh`
- [x] **T4** Re-home PR #95's `aiRPA` attempt verbatim to `P2`, append Lane 0 hotfix to `P1`, validate `sim-validate`, run all gates, push, and open PR without self-merging.
  - from: §3 | done when: all unit, dist, OpSec, and verify gates pass and PR is open | verify: commands in §6

## 6. Verification

- `python3 -m unittest discover -s src/context/tests -p 'test_*.py'` — all suites pass.
- `bash scripts/test-pqc-dist.sh` — all assertions pass (471+ including new `aiRPC` and consumer-workflow checks).
- `ainish-context sim-validate` — `ok: true`, `sim_md_current: true`.
- `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD` — PASS, 0 findings.
- `python3 bin/security_gate.py .` — PASS.
- `ainish-context context-verify --base origin/main --json` — `sim_contract: pass`, 0 blocking findings.

## 7. Open Decisions

- None; Lane 1 (rebased PR #89) and Lane 2 (`sim/v2`) follow sequentially per the Council synthesis.
