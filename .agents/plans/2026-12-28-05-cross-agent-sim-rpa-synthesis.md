---
plan_format: ainish/plan/v1
slug: cross-agent-sim-rpa-synthesis
date: 2026-12-28
status: ready
branch: feat/rpa-sim-precision-and-plans
worktree: ../ainish-coder-wt-rpa-sim-precision
task_record: .agents/tasks/2026-12-28-05-rpa-sim-precision-and-plans.md
operator: cross-agent-synthesis
---

# Plan: Cross-Agent SIM/RPA Research Review & Full-Implementation Integration Master Plan

## 1. Problem

Six distinct agent passes across multiple models and harnesses have now analyzed `arXiv:2611.18856v2` (SIM/CRSI), its relative citations, and this repository's deterministic context tooling — producing three merged PRs (#84, #85, #86), two waiting PRs (#87, #88), and our precision implementation branch (`feat/rpa-sim-precision-and-plans`). Each attempt uncovered novel strengths and left different gaps or contradictions (including a critical fleet-breaking CI defect in PR #87 and five architectural disagreements across plans). Before launching full v2 implementation across the repository and enrolled `--rules` fleet, we need a single, rigorous cross-agent review and synthesis plan that inventories every agent's work, harvests every best and novel mechanism, adjudicates contradictions with code/citation evidence, and sequences full implementation into clean, non-conflicting, human-approved waves.

## 2. Anchor Facts

- Merged baseline on `origin/main` is `3083c393d` covering PR #84 (`9be042991`: Docling intake, `src/context/sim.py`, initial `SimMatch`, `RulesSeed`, `AGENTS.md` #8), PR #85 (`13e589870`: de-duplicated scoring, compact hit tier, scrub hook, dist `HOME` pin), and PR #86 (`3083c393d`: `.agents/plans/2026-12-27-19-sim-crsi-comprehensive-review.md`) — established by `git log` and `gh pr list`.
- Open PR #87 (`feat/sim-enforcement-and-docs`) implements `_check_sim_contract` in `src/context/verify.py`, `check_sim_md_drift` in `src/context/sim.py`, a PR CI step in `.github/workflows/opsec-pr-gate.yml`, CLI doc fixes in `.agents/context-harness/README.md` / `src/context/context_harness.py`, stale-claim fixes in `research/sim-crsi-2611.18856/`, and SIM `P1` attempt 3 — established by `git diff main...origin/feat/sim-enforcement-and-docs`.
- Open Draft PR #88 (`docs/rpa-context-research-roadmap`) contributes its unmerged roadmap file (`2026-12-27-20-rpa-context-research-roadmap.md` on `origin/docs/rpa-context-research-roadmap`) containing three operator-adjudicated `question-me` decisions (separate ML-DSA-65 operator signing, block-with-waiver `CloseHarnessEdit`, explicit `ainish-rag/sim/v2` migration), a 7-paper evidence table, and a cold-path diverse-review protocol, with zero code changes — established by reading that ref via `git show`.
- Our companion Plan 1 (`.agents/plans/2026-12-28-05-rpa-sim-precision-architecture.md`) and precision implementation slice on `feat/rpa-sim-precision-and-plans` add 14 relative citations from `arXiv:2611.18856v2`, `ainish-context sim-show [P<id>]`, 3-tier E.4.1 micro-evidence compact rendering, non-starving invariants budget + true surplus rollover, single `read_state()`, exact-file + rationale + multi-attempt file scoring, unresolved prior-missed tracking, narrowed `ACCEPTANCE_MARKERS`, `GoldfishSimSelector` in `src/context/verify.py`, Cold-Tier `SIM.md`/`EXPERIENCE.md` indexing in `src/context/index.py`, and SIM/non-starvation probes in `scripts/bench-context.py` — established by direct implementation and test verification on this branch.
- `src/deploy_opsec_ci.sh` copies `.github/workflows/opsec-pr-gate.yml` verbatim into every enrolled consumer repository on `--rules` / `--rules-sync --all`, while consumer repositories do not vendor `src/context/engine.py` — established by reading `src/deploy_opsec_ci.sh` and logged in `.agents/suggestions/2026-12-28-05-pr87-fleet-ci-and-sim-gaps.md`.
- `.agents/context-harness/prime-profile.json` and `src/context/context_harness.py` retain retired v1 `elephant`/`goldfish` `section_caps` keys ignored by `src/context/engine.py` — established by reading those three files.
- `src/context/engine.py` currently validates `.agents/canonical/AGENTS.sig` by matching the envelope's `sha256` field without calling cryptographic ML-DSA-65 signature verification on the fast path — established by reading `src/context/engine.py`.
- `skills-to-distribute/skills/aiRPC/SKILL.md` is the existing distributed skill whose description calls it "AI robotic process automation" — established by reading `skills-to-distribute/skills/aiRPC/SKILL.md`.

## 3. Plan

### Threat model

**Asset:** Integrity and availability of the `ainish-coder` context compiler, `.agents/context-harness/sim.json`, and every consumer repository receiving rules and managed CI via `--rules`.
**Threats:** (1) Merging PR #87 before guarding `opsec-pr-gate.yml` breaks PR CI across all enrolled consumer repos; (2) silently conflating competing agent designs leaves split contracts, duplicated logic, or `sim.json` ID/attempt merge conflicts; (3) implementing `sim/v2` signing with a `sha256`-only check creates false cryptographic assurance (`AGENTS.md` #11 violation); (4) unvalidated research transfers introduce complexity or circular metrics without measured utility.
**Controls:** Strict Wave 0 pre-merge blocker gate on PR #87; explicit Cross-Agent Audit Matrix & Contradiction Register; real FIPS 204 ML-DSA-65 signature verification (never hash-field-only); matched-budget paired offline regression + source-retention gates (`scripts/bench-context.py`, `scripts/test-pqc-dist.sh`, `opsec-gate.mjs`); and human approval on every wave PR.

### Goals

1. Provide an exhaustive, honest side-by-side audit of **all six agent attempts** (PRs #84, #85, #86, #87, #88, and this PR) identifying every best/novel contribution to harvest and every defect to fix or reject.
2. Explicitly adjudicate all **five cross-agent contradictions** rather than averaging them away.
3. Sequence the **full implementation (Waves 0–4)** so waiting PRs (#87, #88, and this PR) merge cleanly without breaking the fleet or colliding on `sim.json`, followed by unified `sim/v2`, rich research-grounded semantics, Pareto/source-retention evaluation, and synchronized fleet rollout.

### Non-goals

- Executing Waves 1–4 inside this planning document (each wave lands as its own scoped, human-reviewed PR after Wave 0 lands).
- Restoring any autonomous LLM proposer/selector loop or full-SIM hot-path prompt dump.
- Self-merging PR #87, PR #88, or this PR.

### Cross-agent audit & best-of-breed harvest matrix

| Attempt | Branch / PR / State | Best & Novel Parts to **KEEP** | Defects / Gaps to **FIX or REJECT** |
|---|---|---|---|
| **A — Intake & Seed** | `docs/sim-crsi-review` / PR #84 (**Merged** `9be042991`) | Verified reloadable `DoclingDocument` JSON+MD+hash receipt (`sources/INTAKE.md`); stdlib `sim.json` v1 schema; exact-name merge; deterministic read-only `--context` read path; `RulesSeed` empty gen-0 seeding; `AGENTS.md` #8 within 160-line gate; `06-citation-ledger.md` & `07-rpa-design.md` RPA blocks. | Hit block exceeded 180/135 caps (fixed in #85); copied overly broad `ACCEPTANCE_MARKERS` (`coverage`/`freshness` — fixed in F); omitted `sim-show` drill-down (fixed in F). |
| **B — Budget & Scrub Fix** | `fix/sim-hit-render-budget` / PR #85 (**Merged** `13e589870`) | Real post-merge read-back discipline; per-problem de-duplicated token scoring (`MATCH_MIN_SCORE = 4`); untrusted-text scrubber hook + `flag_sink`; `HOME`-pinned dist-gate test fix; `P1` attempt 2. | Compact tier stripped rationale/outcome/provenance (E.4.1 Problem-Only regression) and pointed at `sim-status` (fixed in F); greedy `break` and invariants starvation remained (fixed in F). |
| **C — Gap Audit Roadmap** | `docs/sim-crsi-comprehensive-review` / PR #86 (**Merged** `3083c393d`) | Complete 5-block RPA as-built deviation table; prioritized P0–P3 gap register (enforcement, signing, lifecycle, provenance matching, concurrency locking, `next_id`/path validation, eval ledger); clear operator decision framing. | Snapshot of PR #85 state went stale after merge (fixed in #87); did not extract `arXiv:2611.18856v2`'s Table 8 or full 14-paper citation network (completed in F). |
| **D — Enforcement & Drift** | `feat/sim-enforcement-and-docs` / PR #87 (**OPEN — Ready**) | Fail-closed `_check_sim_contract()` concept in `verify.py`; `check_sim_md_drift()` in `sim.py` + `sim_md_current` in `sim-validate`; repaired `sim-append` CLI examples in `README.md` & `context_harness.py`; stale-doc corrections across dossier; dogfooded `P1` attempt 3. | **BLOCKER 1:** `opsec-pr-gate.yml` runs `python3 src/context/engine.py` unguarded → breaks all consumer repos via `deploy_opsec_ci.sh`. **BLOCKER 2:** `git show` exception branch silently falls open. **BLOCKER 3:** `HARNESS_SURFACE_PATHS` misses 9 context/dist files and lacks audited waiver. Must patch before merge (Wave 0). |
| **E — Operator-Adjudicated Roadmap** | `docs/rpa-context-research-roadmap` / PR #88 (**OPEN — Draft**) | Three operator-adjudicated `question-me` decisions: (1) separate ML-DSA-65 operator signing (`SimSign`) vs pending `SimAppend`, (2) block-with-waiver `CloseHarnessEdit`, (3) explicit `ainish-rag/sim/v2` non-mutating migration; strict primary-source evidence discipline; cold-path diverse-review protocol preserving dissent; externalized evaluation standard. | Zero code landed; did not catch PR #87's fleet-breaking `opsec-pr-gate.yml` bug, `sim-status` dead pointer, E.4.1 compact regression, `prime-profile.json` dead keys, or `engine.py:8848` hash-only `AGENTS.sig` anti-pattern; only surveyed 6 external papers (missed Table 8, SkillHone, ModularRSI, Harmony Harness, Life-Harness, Better Harnesses/SLMs, Memory Transfer Learning, Continual Forgetting). |
| **F — Precision Synthesis & Slice** | `feat/rpa-sim-precision-and-plans` / This PR (**OPEN — Draft**) | 14-citation relative-literature extraction (Table 8 transferability taxonomy, SkillHone, ModularRSI, Harmony Harness, Life-Harness, Better Harnesses/SLMs, Memory Transfer Learning, Rethinking Evaluation/Forgetting); `ainish-context sim-show [P<id>]` fast-path drill-down + alias resolution; 3-tier E.4.1 micro-evidence compact hit; non-starving invariants allocator + true surplus rollover; single `read_state()`; exact-file (`+4`) + rationale + multi-attempt file scoring; unresolved prior-missed retention; narrowed `ACCEPTANCE_MARKERS`; `GoldfishSimSelector` in `--context-review-packet`; Cold-Tier `SIM.md`/`EXPERIENCE.md` indexing; `bench-context.py` SIM/non-starvation probe; `P2` attempt 1; caught PR #87 fleet-CI blocker and `AGENTS.sig` hash-only warning. | Intentionally defers `sim/v2` ML-DSA-65 signing, `O_EXCL` locking, lifecycle/transfer_class fields, `prime-profile.json` v2 migration, and PR #87 CI patch to Waves 0–2 so waiting PRs are respected and operator synthesis runs first. |

### Cross-agent contradiction & adjudication register

Every disagreement across attempts A–F is recorded explicitly below instead of being smoothed over:

| # | Conflict | Competing Positions | Evidence-Backed Adjudication |
|---|---|---|---|
| **C1** | **`aiRPC → aiRPA` skill directory rename** | Plan `2026-12-26-23` & PR #86 queue `skills-to-distribute/skills/aiRPC` → `aiRPA` on a dedicated follow-up PR; PR #88 §3 explicitly excludes renaming `aiRPC`. | **Keep separate & operator-gated.** Standardize "RPA blocks (robot process automation)" across all context docs/plans immediately; defer any rename of `skills-to-distribute/skills/aiRPC` to Wave 4 on its own isolated PR *only* after explicit operator confirmation (because renaming a distributed skill affects consumer repos' `~/.config/ainish-coder/skills-selection.json`). |
| **C2** | **Managed CI workflow vs consumer repos (`opsec-pr-gate.yml`)** | PR #87 adds root-only `python3 src/context/engine.py` into managed `opsec-pr-gate.yml` assuming propagation is safe; `deploy_opsec_ci.sh` copies that workflow verbatim to consumer repos that lack `src/context/`. | **Guard in Wave 0; optionally distribute standalone gate in Wave 1.** PR #87 MUST wrap its step in `if [ -f "src/context/engine.py" ]; then ... fi` before merge. In Wave 1, evaluate shipping a tiny stdlib `.github/scripts/opsec/sim-gate.py` (mirroring `pqc-gate.py`) for consumer-repo `sim.json` validation. |
| **C3** | **ML-DSA-65 signature verification on `--context` hot path** | PR #88 mandates ML-DSA-65 verification before `--context` trusts `sim.json`; `bin/ainish-context` keeps `--context` on bare `python3` (no `cryptography>=47` `uv` startup latency of ~1.4s), and `engine.py:8848` only checks the envelope's `sha256` field. | **No silent downgrade (`AGENTS.md` #11).** In Wave 1, choose ONE honest cryptographic mechanism for `sim/v2`: (a) verify via the compiled Rust `pqc-secrets` binary (`< 20ms`, zero `uv` overhead) or pre-installed `cryptography>=47` in Python, returning `sim-sig-unverified` (degraded, zero hits) when neither verifier is present — NEVER fake ML-DSA verification with a `sha256`-field match. |
| **C4** | **`ACCEPTANCE_MARKERS` scope in `sim.py`** | PR #84 copied all 8 Phase-0 tokens including `"coverage"` and `"freshness"`; Attempt F removed `"coverage"` and `"freshness"` while keeping `concentration`, `redundancy`, `win_rate`, `winrate`, `noul`, `decision_score`. | **Adopt Attempt F's narrowed list.** Working agents must be able to document edits to `verify.py`'s `dox_freshness` check and unit test coverage without false rejections, while actual scorer/gate tokens stay blocked. |
| **C5** | **`prime-profile.json` `section_caps` schema** | Existing `prime-profile.json` and `context_harness.py` validate/seed v1 keys (`elephant`, `goldfish`) that `engine.py` ignores; PRs #84–#88 left this untouched. | **Migrate cleanly in Wave 1.** Update `prime-profile.json` and `context_harness.py` to v2 keys (`orientation`, `scaffold`, `invariants`, `retrieval`), keep a strict v1-compat reader for older consumer repos, and wire `engine.py` cleanly so `prime-profile.json` never lies about live caps. |

### Unified full-implementation execution roadmap (Waves 0–4)

```mermaid
flowchart TD
  W0["Wave 0 — Unblock & Reconcile Waiting PRs<br/>Patch PR #87 blockers -> Merge #87 -> Reconcile #88 -> Rebase & Merge Attempt F"]
  W1["Wave 1 — Signed SIM v2, Locking, Waivers & Profile v2<br/>Real ML-DSA-65 SimSign/SimVerify · O_EXCL append lock · Full CloseHarnessEdit + waiver · prime-profile v2"]
  W2["Wave 2 — Rich Research Semantics<br/>Lifecycle status · Table 8 transfer_class · ModularRSI module · AHE predicted_at/evaluated_at · RRSI cost_delta · SkillHone lineage"]
  W3["Wave 3 — Provenance Matching & Pareto Eval Ledger<br/>Provenance-weighted/decaying SimMatch (probe-gated) · Harmony Harness Pareto + Source-Retention bench ledger"]
  W4["Wave 4 — Docs Sync, Fleet Rollout & Optional aiRPA Rename<br/>AGENTS.md <=160 sync · test-pqc-dist fleet CI test · --rules-verify · optional chore/airpc-to-airpa-rename PR"]
  W0 --> W1 --> W2 --> W3 --> W4
```

#### Wave 0 — Unblock & Land Waiting PRs (Immediate, Prerequisite to Full Implementation)

1. **Patch PR #87 (`feat/sim-enforcement-and-docs`) BEFORE merge:**
   - Guard `.github/workflows/opsec-pr-gate.yml` SIM step with `if [ -f "src/context/engine.py" ]; then ... fi` and error-handle `json.loads` fail-closed.
   - Fix `src/context/verify.py:_check_sim_contract()` so `git show` failures fail closed instead of falling open (distinguish "file absent at valid `base_ref`" via `git cat-file -e` from git/parse errors).
   - Expand `HARNESS_SURFACE_PATHS` to cover all ModularRSI context/dist surfaces (`src/context/{verify,evergreen,invariants,context_log}.py`, `bin/ainish-context`, `src/deploy_{rules_sync,opsec_ci}.sh`, `src/templates/llms.txt`, `.agents/context-log/llms.txt`).
   - Obtain human review and merge PR #87.
2. **Reconcile PR #88 (`docs/rpa-context-research-roadmap`) with Plans 1 & 2:**
   - Preserve PR #88's three operator-adjudicated decisions (`separate-operator-sign`, `block-with-waiver`, `v2-explicit-migration`) as binding inputs to Wave 1.
   - Close or merge PR #88 cleanly per operator preference so there is one unambiguous execution roadmap on `main`.
3. **Rebase & Land Attempt F (`feat/rpa-sim-precision-and-plans`):**
   - Rebase on post-#87 `main` (trivial merge on `sim.py` around `check_sim_md_drift`, `verify.py` around `build_review_packet` vs `_check_sim_contract`, and `sim.json` combining `P1` attempt 3 + `P2` attempt 1 with `next_id: 3`, regenerating `SIM.md`).
   - Run full test + benchmark + dist + OpSec gates; obtain human review and merge.

#### Wave 1 — Signed `sim/v2`, Concurrency Safety, Waivers & `prime-profile` v2 (1–2 Scoped PRs)

- **Schema `ainish-rag/sim/v2` + Explicit v1 Migration (`src/context/sim.py`, `src/context/engine.py`):**
  - Non-mutating `ainish-context sim-migrate` preserves v1 source backup and writes canonical v2 pending operator signature.
  - Separate `ainish-context sim-append` (working agent → writes unsigned/pending revision) from `ainish-context sim-sign` (authorized operator/deployment ML-DSA-65 signer using `pqc-secrets` runtime memory, emitting `.agents/context-harness/sim.json.sig`).
  - Real FIPS 204 ML-DSA-65 verification against a pinned public key in `SimVerify` (Rust `pqc-secrets` fast-path or `cryptography>=47`; NEVER `sha256`-field-only!). Unsigned/tampered present `sim.json` → zero hits + explicit `degraded: sim-sig-invalid|sim-pending`.
  - Consumer repos without signer access: `--rules` / `context-seed` leaves `sim.json` absent or explicitly pending and reports the missing sign step cleanly (PR #88 §3).
- **Append Integrity & Concurrency (`src/context/sim.py`):**
  - `O_EXCL` atomic lock around read-modify-write (reusing `context_harness.acquire_lock` pattern); validate `next_id > max(existing IDs)`; reject `..` / absolute paths in `attempt.files`; sanitize `carried_from` values before rendering `SIM.md`; pre-validate caps before mutating in-memory structure.
- **Audited `CloseHarnessEdit` Waiver + Fleet CI Safety (`src/context/verify.py`, `src/deploy_opsec_ci.sh`):**
  - Add narrow, human-reviewed waiver format (e.g., `.agents/context-harness/waivers.json` or PR-scoped signed waiver referencing exact commit + reason) for non-behavioral refactors; require signed attempt for non-waived edits under `v2`.
  - Add consumer-repo simulation test to `scripts/test-pqc-dist.sh` verifying `opsec-pr-gate.yml` passes cleanly in a target repo without `src/context/engine.py`.
- **`prime-profile.json` v2 Section Caps (`src/context/context_harness.py`, `.agents/context-harness/prime-profile.json`, `src/context/engine.py`):**
  - Migrate `CAP_KEYS` and `BASE_PROFILE["section_caps"]` to `("orientation", "scaffold", "invariants", "retrieval")` (`0.15 / 0.25 / 0.15 / 0.45`) with backwards-compatible v1 reader for legacy consumer targets.

#### Wave 2 — Research-Backed SIM Semantics (1 Scoped PR)

- **Problem Lifecycle & Alias Normalization (`sim/v2`):** `status: active | resolved | superseded | stale`, optional `superseded_by: P<id>`, active alias merge (`P6 -> P5`), and `SimMatch` filtering/demotion of `resolved`/`superseded` problems unless `--history`.
- **Table 8 Transferability Taxonomy & ModularRSI Tagging (`arXiv:2611.18856v2` Table 8, `arXiv:2609.14857`):** Add `transfer_class` (`reused_directly | reused_with_adaptation | inherited_and_extended | setting_dependent`) and `module` enum (`orientation_context | retrieval_index | scaffold_gts | invariants_sim | verify_completion | evergreen_memory | rules_distribution | federation_pqc`).
- **AHE Pre-Eval Accounting & RRSI Cost Deltas (`arXiv:2604.25850`, `arXiv:2609.24972`):** Add `predicted_at` vs `evaluated_at`, explicit `outcome_state` (`unevaluated | evaluated`), consistency check (`fixed ∩ missed == ∅`), computed prediction hit-rate in `sim-show`, and optional `cost_delta` (`tokens_delta`, `latency_ms_delta`). Surface rejected attempts with a `D.2` rule-6 revisit notice (`revisit only with new evidence`).
- **SkillHone Lineage (`EMNLP 2026`):** Optional `sim_problem: P<id>` frontmatter key in `.agents/context-harness/skills/<slug>/SKILL.md`, validated against `sim.json` when present.

#### Wave 3 — Provenance-Aware Matching & Harmony Harness Pareto Eval Ledger (1 Scoped PR)

- **Provenance-Aware `SimMatch` + Evidence Decay (`D.2` rules 2/8, `F.5`):** Weight hits by `harness_generation` match, `domain`/`module` match, and deterministic age decay from `recorded_at` — **adopted ONLY if paired offline probes show measurable precision/recall gain without regressing source retention** (PR #88 T6 rule + `arXiv:2607.12227`).
- **Multi-Objective Pareto & Source-Retention Evaluation Ledger (`arXiv:2610.15150`, `arXiv:2611.03219`, `arXiv:2607.13683`):** Extend `scripts/bench-context.py` with `--compare-baseline <json>` enforcing HarnessBank's 4 deterministic screening gates (schema/syntax validity → mechanism activation → paired non-regression on all frozen source-retention tasks → net Pareto gain with `opsec_findings == 0` and budget compliance). Persist minimized score/provenance snapshots only (no raw agent traces).

#### Wave 4 — Contract Synchronization, Fleet Verification & Optional `aiRPC → aiRPA` PR (1–2 Scoped PRs)

- Synchronize `AGENTS.md` (byte-neutral, strictly `<= 160` lines), `llms.txt`, `src/templates/llms.txt`, `.agents/llms.txt`, `.agents/context-log/llms.txt`, and `research/sim-crsi-2611.18856/{06-citation-ledger,07-rpa-design}.md` with as-built v2 behavior and extended relative citations.
- Verify fleet readiness with `bash scripts/test-pqc-dist.sh`, `ainish-coder --rules-verify`, and `ainish-coder --security-posture`.
- **Separate Operator-Confirmed PR (`chore/airpc-to-airpa-rename`):** Only if operator re-confirms renaming `skills-to-distribute/skills/aiRPC` → `aiRPA` (with migration note for `~/.config/ainish-coder/skills-selection.json` and zero edits to historical `.agents/` archives).

### Files and symbols (across Waves 0–4)

- Wave 0: `.github/workflows/opsec-pr-gate.yml`, `src/context/verify.py`, `src/context/sim.py`, `.agents/context-harness/{sim.json,SIM.md}`.
- Wave 1: `src/context/sim.py`, `src/context/engine.py`, `src/context/verify.py`, `src/context/context_harness.py`, `.agents/context-harness/prime-profile.json`, `src/deploy_opsec_ci.sh`, `scripts/test-pqc-dist.sh`.
- Wave 2: `src/context/sim.py`, `src/context/engine.py`, `.agents/context-harness/skills/*/SKILL.md`, `src/context/tests/test_sim.py`.
- Wave 3: `src/context/sim.py`, `scripts/bench-context.py`, `src/context/tests/test_sim.py`, `src/context/tests/test_index.py`.
- Wave 4: `AGENTS.md`, `llms.txt`, `src/templates/llms.txt`, `.agents/llms.txt`, `.agents/context-log/llms.txt`, `research/sim-crsi-2611.18856/`, and (if confirmed) `skills-to-distribute/skills/aiRPC/`.

### Risks and mitigations

| Risk | Mitigation |
|---|---|
| Merging PR #87 before patching `opsec-pr-gate.yml` halts consumer-repo CI across the fleet | Wave 0 hard blocker logged in `.agents/suggestions/2026-12-28-05-pr87-fleet-ci-and-sim-gaps.md` and highlighted in operator handoff. |
| Rebase conflict in `.agents/context-harness/sim.json` between PR #87 (`P1` attempt 3) and Attempt F (`P2` attempt 1) | Distinct problem IDs (`P1` vs `P2`) isolate the conflict to `next_id` and array append; re-run `sim-validate` + regenerate `SIM.md` on rebase. |
| Real ML-DSA-65 verification adds latency to `--context` hot path | Use compiled `pqc-secrets` Rust verifier or cached pinned-key check in Python (`cryptography>=47`) with explicit benchmark budget (`< 250ms` p50) and zero `uv` cold-start penalty; never downgrade silently to hash-only. |
| Over-engineering v2 fields creates ceremony that discourages working agents from recording SIM | Keep only load-bearing fields required (`rationale`, `predicted`, `fixed`, `missed`, `provenance`); make Wave 2 metadata (`transfer_class`, `module`, `cost_delta`) clean validated enums with sensible defaults where appropriate. |

## 4. Clarifications

### 4.1 Merge sequencing across waiting PRs (#87, #88) and Attempt F

- **Question:** In what order should the waiting PRs and our new work land?
- **Options:** 1. (Recommended) Patch PR #87's 3 blockers → merge #87 → reconcile #88 decisions → rebase & merge Attempt F → execute Waves 1–4 in scoped PRs; 2. Merge #87 as-is and fix later — breaks consumer-repo CI immediately on `--rules-sync --all`; 3. Abandon #87 and rewrite everything in one mega-PR — discards reviewed work and creates an unreviewable diff.
- **Selected:** Option 1 — Wave 0 patches #87's blockers first, merges cleanly, reconciles #88 + Plans 1 & 2, rebases/merges Attempt F, then runs Waves 1–4.
- **Trade-off accepted:** One short pre-merge patch commit on PR #87 before Wave 1 starts.
- **asked:** resolved from code & open PR audit
- **resolved by:** `src/deploy_opsec_ci.sh:115-123` + `git diff main...origin/feat/sim-enforcement-and-docs` + `gh pr list`.

## 5. Todos

- [ ] **W0-1** Patch PR #87 (`feat/sim-enforcement-and-docs`): guard `opsec-pr-gate.yml` with `if [ -f src/context/engine.py ]`, fail closed on `verify.py` `git show` errors, and add the 9 missing `HARNESS_SURFACE_PATHS`; verify CI and obtain human merge.
  - from: §3 Wave 0 | done when: PR #87 merged to `main` with fleet-safe CI and fail-closed base check | verify: `gh pr view 87 --json state,mergedAt,statusCheckRollup`
- [ ] **W0-2** Reconcile PR #88 (`docs/rpa-context-research-roadmap`) with Plans 1 & 2, then rebase and land Attempt F (`feat/rpa-sim-precision-and-plans`) onto post-#87 `main` (reconciling `sim.json` `P1` attempt 3 + `P2` attempt 1 and `SIM.md`).
  - from: §3 Wave 0 | done when: `main` contains #87 enforcement + Attempt F precision slice + unified plans with all tests green | verify: `python3 -m unittest discover -s src/context/tests -p 'test_*.py' && python3 scripts/bench-context.py`
- [ ] **W1-1** Implement `ainish-rag/sim/v2` with separate `sim-append` (pending) vs `sim-sign` (authorized operator ML-DSA-65 signer), real FIPS 204 cryptographic verification (no hash-only downgrade), strict non-mutating v1→v2 migration, `O_EXCL` append lock, monotonic `next_id`, and safe `files`/`carried_from` validation.
  - from: §3 Wave 1, C3 | done when: signed/unsigned/tampered/migrated/concurrent negative tests pass and `--context` degrades on unverified SIM | verify: `python3 -m unittest src/context/tests/test_sim.py src/context/tests/test_index.py`
- [ ] **W1-2** Complete `CloseHarnessEdit` audited waiver mechanism, add consumer-repo workflow verification to `scripts/test-pqc-dist.sh`, and migrate `prime-profile.json` + `src/context/context_harness.py` to v2 `section_caps` (`orientation`, `scaffold`, `invariants`, `retrieval`) with v1-compat reading.
  - from: §3 Wave 1, C2, C5 | done when: waiver positive/negative tests, consumer-repo CI check, and v2 profile tests pass | verify: `python3 -m unittest src/context/tests/test_verify.py && bash scripts/test-pqc-dist.sh`
- [ ] **W2-1** Add Wave 2 research semantics to `sim/v2`: problem lifecycle `status`, Table 8 `transfer_class`, ModularRSI `module`, AHE `predicted_at`/`evaluated_at` + hit-rate stats, RRSI `cost_delta` + rejected-direction guard, and optional SkillHone `sim_problem:` frontmatter on staged skills.
  - from: §3 Wave 2 | done when: schema validation, `sim-show`, and `SimMatch` tests cover every new enum and lifecycle filter | verify: `python3 -m unittest src/context/tests/test_sim.py`
- [ ] **W3-1** Prototype and probe provenance-aware `SimMatch` + age decay and build the Harmony Harness multi-objective Pareto + Source-Retention `--compare-baseline` gate in `scripts/bench-context.py`; adopt weighting only if paired probes prove measurable gain without regression.
  - from: §3 Wave 3 | done when: paired probe ledger records before/after Pareto vector and source retention with zero regressions | verify: `python3 scripts/bench-context.py --json`
- [ ] **W4-1** Synchronize `AGENTS.md` (`<= 160` lines), `llms.txt`, `src/templates/llms.txt`, `.agents/` DOX, and `research/sim-crsi-2611.18856/` dossier; verify fleet with `--rules-verify` and `--security-posture`; cut separate `chore/airpc-to-airpa-rename` PR only on explicit operator confirmation.
  - from: §3 Wave 4, C1 | done when: all docs agree with code, `test-pqc-dist.sh` passes, and operator decides on `aiRPC` skill rename | verify: `bash scripts/test-pqc-dist.sh && ainish-coder --security-posture`

## 6. Verification

- Every wave PR must pass: `python3 -m unittest discover -s src/context/tests -p 'test_*.py'`, `python3 scripts/bench-context.py`, `ainish-context sim-validate`, `bash scripts/test-pqc-dist.sh`, `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`, and `ainish-coder --context-verify --base origin/main`.
- Wave 0 additionally verifies `opsec-pr-gate.yml` succeeds cleanly inside a scratch consumer repository lacking `src/context/engine.py`.
- Wave 1 additionally verifies real ML-DSA-65 signature rejection when a single byte of `sim.json` or its signature is flipped, and explicit degradation when the verifier is absent.
- Every merge requires green CI and explicit human approval; zero self-merges.

## 7. Open Decisions

- **PR #88 disposition during Wave 0** — operator decides whether to merge PR #88 as historical decision record or fold its three §4 clarifications into this synthesis plan and close #88 cleanly.
- **Consumer-repo `sim-gate.py` distribution in Wave 1** — operator decides whether enrolled consumer repos should only skip the root `engine.py` CI check (Wave 0 guard) or also receive a vendored stdlib `.github/scripts/opsec/sim-gate.py` validator.
- **`aiRPC → aiRPA` skill directory rename in Wave 4** — operator confirms whether to execute `chore/airpc-to-airpa-rename` as its own PR alongside a `~/.config/ainish-coder/skills-selection.json` migration note.
