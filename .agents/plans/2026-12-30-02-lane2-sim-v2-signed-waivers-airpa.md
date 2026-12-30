---
plan_format: ainish/plan/v1
slug: lane2-sim-v2-signed-waivers-airpa
date: 2026-12-30
status: done
branch: feat/lane2-sim-v2-signed-waivers-airpa
worktree: ../ainish-coder-wt-lane2-sim-v2-airpa
task_record: .agents/tasks/2026-12-30-02-lane2-sim-v2-signed-waivers-airpa.md
operator: lane2-execution
---

# Plan: Lane 2 — Signed `sim/v2`, Locking, Audited Waivers, Research Semantics, Pareto Bench Gate & `aiRPA` Wrap-Up

## 1. Problem

With Lane 0 (PR #96), Lane 1 (PR #89), and the `AGENTS.md` + Hermes cleanup PR (#97) merged to `main` (`d7151812c`) and synced across all 27 enrolled repos, Lane 2 of `.agents/plans/2026-12-28-05-cross-agent-sim-rpa-synthesis.md` remains unimplemented:
1. `sim.json` has no `ainish-rag/sim/v2` schema, no separate operator FIPS 204 ML-DSA-65 `sim-sign` vs working-agent pending `sim-append`, no real cryptographic `SimVerify` (and `src/context/engine.py` still prints a ML-DSA-65 PASS on a `sha256`-only check for `AGENTS.sig`), no explicit non-mutating `sim-migrate`, and no `O_EXCL` atomic append lock or monotonic `next_id` / safe-path validation.
2. `src/context/verify.py` lacks the operator-selected narrow, auditable waiver (`block-with-waiver`) for non-behavioral harness refactors.
3. `src/context/sim.py` lacks Lane 2 research semantics (problem lifecycle `status`/`superseded_by`, Table 8 `transfer_class`, ModularRSI `module`, AHE `predicted_at`/`evaluated_at`/`outcome_state` + disjoint `fixed ∩ missed`, RRSI `cost_delta`, D.2 Rule 6 rejected-attempt revisit notice, SkillHone `sim_problem:` lineage).
4. `scripts/bench-context.py` lacks the Harmony Harness `--compare-baseline` paired non-regression & Pareto screening gate plus a `sim/v2` signed/tamper/waiver probe.
5. `skills-to-distribute/skills/aiRPA/` does not yet project the `.agents/context-harness/` rendered records (`SIM.md`, `README.md`, `EXPERIENCE.md`, `.agents/context-log/llms.txt`) as a dedicated `harness` lane while excluding raw `sim.json`/`.sig`/`.priv` files.

## 2. Anchor Facts

- Baseline `origin/main` is `d7151812c` (PRs #96, #89, #97 merged); all 27 enrolled fleet repos were synced and read back `CURRENT` via `./bin/ainish-coder --rules-status` — established by `git rev-parse` and `--rules-status`.
- Operator-adjudicated binding requirements in `.agents/plans/2026-12-28-05-cross-agent-sim-rpa-synthesis.md` §4.2–§4.4 require: `separate-operator-sign` (pending `sim-append` vs authorized ML-DSA-65 `sim-sign`), `block-with-waiver` (`CloseHarnessEdit`), and `v2-explicit-migration` (strict v1 read compatibility + explicit backup-preserving migration) — established by reading that plan.
- Host Python 3 ships `cryptography 50.0.0` with native FIPS 204 `cryptography.hazmat.primitives.asymmetric.mldsa`, and `bin/pqc-secrets` ships `vault sign`/`verify` in Rust — established by runtime check and reading `src/pqc-secrets/src/vault.rs`.
- `src/context/sim.py`, `src/context/verify.py`, `src/context/engine.py`, `src/context/context_harness.py`, `bin/ainish-context`, `scripts/bench-context.py`, and `skills-to-distribute/skills/aiRPA/references/bridge.mjs` exist on `d7151812c` — established by direct read.
- `AGENTS.md` is at 160/160 lines and requires zero edits for Lane 2 — established by `wc -l AGENTS.md`.

## 3. Plan

### Threat model

**Asset:** Integrity of `.agents/context-harness/sim.json` (and its trust anchor), trustworthiness of `[sim]` evidence surfaced by `--context`, fail-closed enforcement of `CloseHarnessEdit`, and read-only safety of `aiRPA` projection.
**Threats:** (1) Unsigned or tampered `sim/v2` records injecting poisoned rationale into `--context`; (2) silent downgrade to `sha256`-only verification claiming ML-DSA-65 assurance (`AGENTS.md` #11); (3) concurrent multi-harness `sim-append` writers corrupting `sim.json` or reusing problem IDs; (4) blanket or expired waivers bypassing `CloseHarnessEdit`; (5) `aiRPA` canvas accidentally projecting private keys, `.sig` envelopes, or raw mutable `sim.json`.
**Controls:** Real FIPS 204 ML-DSA-65 verification against pinned `.agents/context-harness/sim-signer.mldsa65.pub` (never trusting unpinned keys or hash-only checks); strict separation of `sim-append` (no key access, marks v2 pending) from operator `sim-sign`; `O_EXCL` lock file around SIM writes; monotonic `next_id`, safe repo-relative path validation, and `carried_from` sanitization; time-bounded, path-exhaustive audited `.agents/context-harness/waivers.json`; and explicit `aiRPA` allowlist projecting `SIM.md` only (never `sim.json`/`.sig`/`.priv`).

### Deliverables

1. **FIPS 204 ML-DSA-65 SIM Crypto Module (`src/context/sim_crypto.py`):**
   - `sign_sim_file()` (operator-only `sim-sign`: resolves 32-byte seed in memory via `AINISH_MLDSA65_SEED` / `--priv-key` / `.agents/audit/signer.mldsa65.priv`, writes `.agents/context-harness/sim.json.sig`, pins `.agents/context-harness/sim-signer.mldsa65.pub` refusing unrequested anchor rotation).
   - `verify_sim_signature()` (real FIPS 204 `MLDSA65PublicKey.verify` or `pqc-secrets vault verify`; returns `ok | pending | invalid_sig | unverified` — zero silent downgrade!).
   - `verify_mldsa_detached()` helper wired into `src/context/engine.py` `run_status()` so `AGENTS.sig` honestly distinguishes cryptographic verification from `sha256`-only digest match.
2. **`ainish-rag/sim/v2` Schema, Locking, Explicit Migration & Research Semantics (`src/context/sim.py`, `src/context/engine.py`, `bin/ainish-context`, `src/context/context_harness.py`):**
   - Strict read-only `v1` support + `ainish-rag/sim/v2` schema with explicit `ainish-context sim-migrate` (preserves `.agents/context-harness/sim.v1.backup.json` and leaves v2 pending `sim-sign`).
   - `O_EXCL` atomic lock (`.agents/context-harness/sim.json.lock`), monotonic `next_id > max(existing IDs)`, safe repo-relative `files` validation, `carried_from` sanitization, pre-mutation cap checks.
   - Wave 2 research semantics in `v2`: problem `status` (`active | resolved | superseded | stale`) + `superseded_by`, `--history` filtering in `SimMatch`/`sim-show`, Table 8 `transfer_class`, ModularRSI `module`, AHE `predicted_at`/`evaluated_at`/`outcome_state` + `fixed ∩ missed == ∅` + prediction hit-rate in `sim-show`, RRSI `cost_delta`, D.2 Rule 6 rejected-attempt revisit notice, and SkillHone optional `sim_problem:` frontmatter validation in `context_harness.py`.
   - CLI verbs `ainish-context sim-migrate` and `ainish-context sim-sign` added to `bin/ainish-context` and `src/context/engine.py`; `--context` hot path degrades cleanly on `pending` / `invalid_sig` / `unverified` (`0` hits) while passing `--history` through to `render_matches`.
3. **Audited `CloseHarnessEdit` Waiver (`src/context/verify.py`):**
   - Deterministic `.agents/context-harness/waivers.json` (`ainish-rag/sim-waivers/v1`) validator requiring `id`, `reason` (>=16 chars, scrubbed), `paths` covering 100% of changed harness surfaces, `approved_by`, `branch`, and non-expired `expires_at` (<=14 days validity). Fail-closed on expired, partial, or malformed waivers; full audit receipt in `context-verify` output.
4. **Harmony Harness Pareto Gate & `sim/v2` Probe (`scripts/bench-context.py`):**
   - Add `--write-baseline <json>` and `--compare-baseline <json>` enforcing paired source-retention non-regression on all 9 frozen tasks, budget compliance, and Pareto verdict.
   - Add Probe 6 (`sim_v2_signed_waiver_and_lifecycle`) testing real ML-DSA-65 signing, 1-byte tamper rejection, pending degradation, lifecycle filtering (`--history`), and audited waiver pass/block.
5. **`aiRPA` SIM Projection Wrap-Up & Docs Sync (`skills-to-distribute/skills/aiRPA/`, `skills-to-distribute/skills/llms.txt`, `.agents/skills/llms.txt`, `llms.txt`, `.agents/llms.txt`, `.agents/context-harness/README.md`, `.agents/context-harness/sim.json`, `.agents/context-harness/SIM.md`, `.agents/context-log/llms.txt`, `research/sim-crsi-2611.18856/07-rpa-design.md`):**
   - Add lane 9 (`harness`) to `bridge.mjs`, `protocol.md`, and `SKILL.md` projecting `.agents/context-harness/{SIM.md,README.md,EXPERIENCE.md}` and `.agents/context-log/llms.txt` while explicitly excluding `sim.json`/`.sig`/`.priv`/`waivers.json`.
   - Record SIM `P5` off-compiler, sync repository docs, skill indexes, research design doc, and dist tests (`scripts/test-pqc-dist.sh`). (`src/templates/llms.txt` intentionally left unchanged because it is the repo-agnostic DOX template.)

## 4. Clarifications

- All three operator `question-me` decisions from `.agents/plans/2026-12-28-05-cross-agent-sim-rpa-synthesis.md` §4.2–§4.4 (`separate-operator-sign`, `block-with-waiver`, `v2-explicit-migration`) are binding here.
- Existing `ainish-coder` `sim.json` stays on `ainish-rag/sim/v1` during this PR (with `P5` recorded via `sim-append`) OR can be explicitly migrated to signed `v2` once operator confirms — keeping existing `v1` consumer repos and CI green while shipping the complete `v2` + `sim-migrate` + `sim-sign` toolchain ready for immediate opt-in! (Wait: let's keep the repo's `sim.json` valid and test full `v1 -> v2 -> sim-sign` round-trips in unit tests + Probe 6 + live CLI smoke test!)

## 5. Todos

- [x] **L2-1** Implement `src/context/sim_crypto.py` (FIPS 204 ML-DSA-65 `sign_sim_file`, `verify_sim_signature`, `verify_mldsa_detached`) and fix honest `AGENTS.sig` status reporting in `src/context/engine.py`.
- [x] **L2-2** Implement `ainish-rag/sim/v2`, `O_EXCL` locking, monotonic `next_id`/safe-path/`carried_from` checks, non-mutating `sim-migrate`, Wave 2 research semantics (`status`, `transfer_class`, `module`, AHE/RRSI, D.2 revisit, SkillHone `sim_problem:`), and `sim-migrate`/`sim-sign` CLI verbs.
- [x] **L2-3** Implement audited `.agents/context-harness/waivers.json` (`block-with-waiver`) in `src/context/verify.py`.
- [x] **L2-4** Add Harmony Harness `--compare-baseline`/`--write-baseline` Pareto + source-retention gate and Probe 6 in `scripts/bench-context.py`.
- [x] **L2-5** Wrap up `aiRPA` lane 9 (`harness` projection for `SIM.md`/`README.md`/`EXPERIENCE.md`/context-log) with live Node smoke verification and sync docs (`llms.txt`, `.agents/llms.txt`, `.agents/skills/llms.txt`, `skills-to-distribute/skills/llms.txt`, `.agents/context-harness/README.md`, `07-rpa-design.md`).
- [x] **L2-6** Add comprehensive positive/negative unit tests + dist assertions, record SIM `P5`, verify all gates (`unittest`, `bench-context.py`, `test-pqc-dist.sh`, `sim-validate`, `context-verify`, `security_gate.py`, `opsec-gate`, `node --check` + live `aiRPA` smoke), push, and open ready PR.

## 6. Verification

- `python3 -m unittest discover -s src/context/tests -p 'test_*.py'`
- `python3 scripts/bench-context.py` + paired `--write-baseline` / `--compare-baseline` round-trip
- `node --check skills-to-distribute/skills/aiRPA/references/bridge.mjs` + live `aiRPA` `scanRepo`/projection smoke test under temp `AIRPA_HOME`
- `bash scripts/test-pqc-dist.sh`
- `./bin/ainish-context sim-validate --json` & `./bin/ainish-context context-verify --base origin/main --json`
- `python3 bin/security_gate.py .` & `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`
