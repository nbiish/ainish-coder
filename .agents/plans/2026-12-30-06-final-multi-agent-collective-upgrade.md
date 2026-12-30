---
plan_format: ainish/plan/v1
slug: final-multi-agent-collective-upgrade
date: 2026-12-30
status: done
branch: feat/final-multi-agent-collective-upgrade
worktree: ../ainish-coder-wt-final-collective-upgrade
task_record: .agents/tasks/2026-12-30-06-final-multi-agent-collective-upgrade.md
operator: final-masters-council-consensus
---

# Plan: Final Multi-Agent Collective Upgrade (Google EGM Multi-Lens Swarm + Signed SIM v2 + Fleet CI + Repo Hygiene)

## 1. Problem

PRs #84–#87, #89, #95–#98 established the deterministic Context Compiler v2, signed `ainish-rag/sim/v2` primitives, audited `CloseHarnessEdit` waivers, Harmony Harness Pareto benchmarking, single-main `AGENTS.md` (160/160), and `aiRPA` lane 9 projection on `main` (`6b3ed5eb1`). However, our Final 9-Master Council Deliberation against live `--context` read-back and the full research corpus (Google Elephant-Goldfish Model's 7 personas + Synthesizer through Harness², SOTERIA/OutfitterBench, SIM/CRSI `arXiv:2611.18856v2` + 14 relative citations, Domas Compiler-TOCTOU, PQC Federation, `wtf-is-going-on-mcp`, and `aiRPA`) surfaced six remaining collective gaps:
1. Google EGM's 7 specialized Goldfish lenses + Synthesizer + `BRAINSTORM`/`REVIEW`/`DRIFT` modes live only in `research/context-priming-master/sources/egm-plugin/`; `--context-review-packet` emits only one generic rubric, there is no deterministic `--context-drift` command, and no opt-in distributable engineering collective review skill (`advisory-council` is finance-only).
2. No deterministic Synthesis validator (`Blocker/Major/Nit` + explicit `## Preserved Dissent`) or operator-only abstract lesson promoter (`sim-promote-lesson` honoring `arXiv:2604.14004` + SIM Table 8) connects local subagents, remote `wtf` peers, `aiRPA` canvas, and SIM.
3. Enrolled consumer repos skip SIM CI checks in `opsec-pr-gate.yml` because no zero-dep `.github/scripts/opsec/sim-gate.py` is distributed yet, and root PR CI does not yet enforce `scripts/bench-context.py --compare-baseline .agents/rag/bench-baseline.json`.
4. Provenance-weighted/decaying `SimMatch` (`D.2` rules 2/8, `F.5`) has not been paired-probed against a frozen baseline.
5. Live repo hygiene & provenance debt on `6b3ed5eb1`: `scripts/test-pqc-dist.sh` leaks temp targets into `~/.config/ainish-coder/targets.txt`, `run_gate` checks `.agents/audit/*.json` by `sha256` only, `gate-status.json` is stale (`37996d081`), `42` aged `.agents/` files await `--context-consolidate` (leaving resolved suggestion `2026-12-28-05-pr87-fleet-ci-and-sim-gaps.md` firing as a live gotcha), `.agents/wiki/` is stale since `f4e50fe`, staged skills lack SkillHone `sim_problem:` links, and `research/video/WU7SEq2hYpY/KEY-FINDINGS.md` cites retired skill names.
6. This repository's own `.agents/context-harness/sim.json` is still unsigned `v1` despite the signed `v2` toolchain being live on `main`.

## 2. Anchor Facts

- Baseline `origin/main` is `6b3ed5eb122d6eef6fdb7ff7c5ab82b60977c527` (PR #98 merged `2026-12-30T06:10:36Z`; fleet synced `28/28 CURRENT`) — established by `git rev-parse` and `--rules-status`.
- Operator-locked decisions (A1–A4): (A1) migrate & FIPS 204 ML-DSA-65 sign this repo's `sim.json` to `ainish-rag/sim/v2` preserving `sim.v1.backup.json`; (A2) distribute zero-dep `scripts/opsec/sim-gate.py` to consumer repos via `--rules`; (A3) ship new optional `skills-to-distribute/skills/collective-review/` skill leaving `advisory-council` finance-only; (A4) close live repo hygiene & provenance debt in this PR — established by operator answers.
- `research/context-priming-master/sources/egm-plugin/` holds the 7 Google EGM Goldfish personas (`comprehension`, `design_critic`, `codebase_details`, `structural`, `zoom_out`, `implementation_readiness`, `inventive_catalyst`) + `persona-synthesizer.md`, and `.agents/templates/masters.md` holds the 9 canonical dual-expertise engineering masters — established by direct read.
- `scripts/test-pqc-dist.sh` invokes `--rules-sync` at line 1998 (`JOBS_TARGET`) without pinning `HOME="${HOME_DIR}"` — established by direct read.
- `src/context/engine.py`, `src/context/verify.py`, `src/context/sim.py`, `src/context/sim_crypto.py`, `src/context/context_harness.py`, `bin/ainish-context`, `src/deploy_opsec_ci.sh`, `.github/workflows/opsec-pr-gate.yml`, `scripts/bench-context.py`, and `.agents/context-harness/skills/` exist on `6b3ed5eb1` — established by direct read.
- `AGENTS.md` stays untouched at 160/160 lines.

## 3. Plan

### Threat model

**Asset:** Integrity of collective review packets, SIM v2 signed memory, consumer-repo CI gates, operator `~/.config/ainish-coder/targets.txt`, and `.agents/audit/` provenance receipts.
**Threats:** (1) Indirect prompt injection inside PR diffs or plans hijacking one of the 7 Goldfish lenses or Synthesizer into editing code or leaking secrets (`OWASP ASI01/ASI06`); (2) majority-vote synthesis silently erasing minority Blocker objections; (3) negative transfer from promoting concrete repo-local SIM attempts into fleet skills (`arXiv:2604.14004`); (4) consumer-repo `sim-gate.py` false-failing fresh unsigned repos or falling open on tampered `sim.json`/expired waivers; (5) silent `sha256`-only downgrade on audit receipts (`AGENTS.md` #11); (6) provenance scoring heuristics regressing retrieval recall (`arXiv:2611.03219`).
**Controls:** Every Goldfish lens packet is strictly read-only, zero-history, scrubbed, and tagged with `packet_sha256`; Synthesis validation enforces an explicit `## Preserved Dissent` section + secret/bidi/local-path hygiene; `sim-promote-lesson` requires operator invocation + `transfer_class in (reused_directly, reused_with_adaptation)` and writes ONLY a validated abstract staged skill; `sim-gate.py` passes cleanly on absent/empty v1 consumer repos while failing closed on malformed JSON, `SIM.md` drift, tampered `v2` signatures, or invalid waivers; `run_gate` verifies `.agents/audit/*.json` via `sim_crypto.verify_mldsa_detached()`; and provenance `SimMatch` ships ONLY if `--compare-baseline` proves non-regression.

### Deliverables

1. **Deterministic Multi-Lens Collective Compiler (`src/context/collective.py`, `src/context/verify.py`, `src/context/engine.py`, `bin/ainish-context`):**
   - Pure-stdlib `src/context/collective.py` defining the 9 specialized read-only Goldfish lenses (`comprehension`, `design_critic`, `codebase_details`, `structural`, `zoom_out`, `readiness`, `inventive`, `security_auditor`, `masters`) + `default`/`all` bundle, across 3 EGM phases (`brainstorm`, `review`, `drift`), with deterministic `packet_sha256` provenance and SLM-safe budget sizing.
   - Wire `--lens` and `--phase` onto `ainish-context context-review-packet`, add fast-path `ainish-context context-drift [--paths ...] [--json]` (deterministic Google EGM Drift Report checking plans, DOX, and wiki citations against live `git ls-files` + symbol index), and add `ainish-context context-synthesis-check <file> [--json]` (validating `packet_sha256`/provenance, `Blocker/Major/Nit` buckets, explicit `## Preserved Dissent`, and hygiene).
   - Add operator-only `ainish-context sim-promote-lesson <P_id> --slug <name> [--json]` honoring `arXiv:2604.14004` + SIM Table 8 (`reused_directly | reused_with_adaptation` only; generates validated abstract staged skill under `.agents/context-harness/skills/learned-<name>/SKILL.md` with `sim_problem: P<id>`).
   - Remove dead zero-caller `load_elephant_session` / `save_elephant_session` helpers from `src/context/engine.py` (keeping externalized Elephant specs in `.agents/plans/`).
2. **Optional Engineering Collective Skill (`skills-to-distribute/skills/collective-review/SKILL.md`, `skills-to-distribute/skills/llms.txt`, `.agents/skills/llms.txt`):**
   - New optional distributable pack documenting Tier 0/1/2 cheap-form-first dispatch, Google EGM 7-lens parallel Goldfish fan-out + Synthesizer, canonical Nine Masters interference, heterogeneous harness/SLM + `wtf task_*` dispatch, `aiRPA` executive sign-off, and off-compiler `sim-append` / `sim-promote-lesson`. Leave `advisory-council` finance-only.
3. **Consumer-Repo `sim-gate.py`, CI Pareto Baseline & Provenance `SimMatch` Probe (`scripts/opsec/sim-gate.py`, `src/deploy_opsec_ci.sh`, `.github/workflows/opsec-pr-gate.yml`, `.agents/rag/bench-baseline.json`, `scripts/bench-context.py`, `src/context/sim.py`):**
   - Add zero-dep stdlib `scripts/opsec/sim-gate.py` and deploy it to `.github/scripts/opsec/sim-gate.py` in `src/deploy_opsec_ci.sh`.
   - Update `.github/workflows/opsec-pr-gate.yml`: root repos run `sim-validate`, `context-verify` SIM check, and `bench-context.py --compare-baseline .agents/rag/bench-baseline.json`; consumer repos lacking `src/context/engine.py` run `.github/scripts/opsec/sim-gate.py --base "$BASE_SHA"`.
   - Add Probe 7 (`collective_multi_lens_drift_and_sim_gate`) to `scripts/bench-context.py` and commit `.agents/rag/bench-baseline.json`.
   - Probe provenance-aware `SimMatch` (`harness_generation`/domain/module tie-break + gentle age bonus) via paired `--compare-baseline` + unit tests; keep ONLY if non-regressing with measured ranking gain.
4. **Live Repo Hygiene, PQC Provenance Closure & Signed Repo `sim/v2` (`scripts/test-pqc-dist.sh`, `src/context/engine.py`, `.agents/context-harness/`, `.agents/{memories,comms,tasks,plans,suggestions,wiki}/`, `research/video/WU7SEq2hYpY/KEY-FINDINGS.md`, `llms.txt`, `.agents/llms.txt`, `.agents/context-harness/README.md`, `.agents/context-log/llms.txt`):**
   - Pin `HOME="${HOME_DIR}"` on every `--rules` / `--rules-sync` invocation in `scripts/test-pqc-dist.sh` so temp test dirs never leak into `~/.config/ainish-coder/targets.txt`.
   - Upgrade `run_gate` `.agents/audit/*.json` checks in `src/context/engine.py` to use `sim_crypto.verify_mldsa_detached()` (zero silent `sha256`-only PASS).
   - Archive resolved suggestion `.agents/suggestions/2026-12-28-05-pr87-fleet-ci-and-sim-gaps.md`, run `--context-consolidate` cleanly, regenerate `.agents/wiki/` (`--context-wiki-review`), link staged skills with `sim_problem:` frontmatter, and fix retired skill names in `research/video/WU7SEq2hYpY/KEY-FINDINGS.md`.
   - Migrate `.agents/context-harness/sim.json` to `ainish-rag/sim/v2` (`sim-migrate`, keeping `sim.v1.backup.json`), append `P6` off-compiler, and sign with operator FIPS 204 ML-DSA-65 (`sim-sign`, pinning `.agents/context-harness/sim-signer.mldsa65.pub`).
   - Add unit tests (`src/context/tests/test_collective.py`, plus `test_sim.py` and `test_verify.py` additions) and dist assertions in `scripts/test-pqc-dist.sh`.

## 4. Clarifications

- **A1 (Signed `sim/v2` on this repo):** Operator confirmed migrating & ML-DSA-65 signing `.agents/context-harness/sim.json` to `ainish-rag/sim/v2` now (preserving `sim.v1.backup.json`).
- **A2 (Consumer-repo `sim-gate.py`):** Operator confirmed distributing zero-dep `.github/scripts/opsec/sim-gate.py` via `--rules`.
- **A3 (`collective-review` skill):** Operator confirmed shipping a new optional `collective-review` skill and leaving `advisory-council` finance-only.
- **A4 (Live hygiene pass):** Operator confirmed including the `test-pqc-dist.sh` temp-leak fix, `run_gate` audit-sig hardening, `.agents/` consolidation, and `.agents/wiki/` refresh in PR #99.

## 5. Todos

- [x] **C99-1** Implement `src/context/collective.py` (multi-lens Goldfish packet slicing across 9 lenses + 3 EGM phases, deterministic `--context-drift`, `--context-synthesis-check`) + `sim-promote-lesson` + remove dead `load/save_elephant_session` + wire into `verify.py`, `engine.py`, `bin/ainish-context`, `bin/ainish-coder`.
- [x] **C99-2** Add optional distributable `skills-to-distribute/skills/collective-review/SKILL.md` and mirror `skills-to-distribute/skills/llms.txt` + `.agents/skills/llms.txt`.
- [x] **C99-3** Implement zero-dep `scripts/opsec/sim-gate.py`, deploy via `src/deploy_opsec_ci.sh`, update `.github/workflows/opsec-pr-gate.yml` (consumer `sim-gate.py` + root `bench-context.py --compare-baseline`), add Probe 7 + `.agents/rag/bench-baseline.json`, raise `index.py` `MAX_CODE_FILE_BYTES` to 1 MiB (caught by source-retention bench!), and paired-probe provenance-aware `SimMatch`.
- [x] **C99-4** Fix `scripts/test-pqc-dist.sh` temp-target leak, harden `run_gate` audit-receipt ML-DSA-65 checks, fix stale sync map in `KEY-FINDINGS.md`, link staged skills with `sim_problem:`, consolidate aged `.agents/` files, and refresh `.agents/wiki/`.
- [x] **C99-5** Sync DOX docs, add comprehensive unit tests (`test_collective.py`, `test_sim.py`) and dist assertions, migrate this repo's `sim.json` to `ainish-rag/sim/v2`, append `P6` & `P7`, and operator-sign with FIPS 204 ML-DSA-65 (`sim-sign`).
- [x] **C99-6** Run all verification gates (`unittest`, `bench-context.py --compare-baseline`, `sim-gate.py` consumer smoke, `test-pqc-dist.sh`, `sim-validate --require-signed`, `context-verify`, `context-drift`, `security_gate.py`, `opsec-gate`), commit cleanly, push, open PR #99, and watch CI green.

## 6. Verification

- `python3 -m unittest discover -s src/context/tests -p 'test_*.py'`
- `python3 scripts/bench-context.py --compare-baseline .agents/rag/bench-baseline.json`
- `python3 scripts/opsec/sim-gate.py` positive & negative tests in scratch consumer repo
- `bash scripts/test-pqc-dist.sh` (verifying zero leaks into `~/.config/ainish-coder/targets.txt`)
- `./bin/ainish-context sim-validate --require-signed --json`
- `./bin/ainish-context context-verify --base origin/main --json` & `./bin/ainish-context context-drift --json`
- `python3 bin/security_gate.py .` & `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`
