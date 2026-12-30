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

Seven distinct agent passes across multiple models and harnesses have now analyzed `arXiv:2611.18856v2` (SIM/CRSI), its relative citations, and this repository's deterministic context tooling — producing five merged PRs on `main` (#84, #85, #86, #87, #95), Draft PR #88 (`docs/rpa-context-research-roadmap`), this precision implementation PR (#89, `feat/rpa-sim-precision-and-plans`), and the Masters Council's Lane 0 hotfix PR (#96, `fix/lane0-fleet-ci-sim-contract`). Each attempt uncovered novel strengths and left different gaps or contradictions (including an active consumer-repo fleet-CI defect merged in PR #87, retired `aiRPC` sweep & SIM `P1` hygiene gaps from PR #95, and five architectural disagreements across plans). Before launching full `sim/v2` implementation across the repository and enrolled `--rules` fleet, we need a single, rigorous cross-agent review and synthesis plan that inventories every agent's work, harvests every best and novel mechanism, folds in PR #88's three operator-adjudicated decisions verbatim, adjudicates contradictions with code/citation evidence, and locks in the Masters Council 3-lane implementation sequence.

## 2. Anchor Facts

- Merged baseline on `origin/main` is `5ede3db89` covering PR #84 (`9be042991`: Docling intake, `src/context/sim.py`, initial `SimMatch`, `RulesSeed`, `AGENTS.md` #8), PR #85 (`13e589870`: de-duplicated scoring, compact hit tier, scrub hook, dist `HOME` pin), PR #86 (`3083c393d`: `.agents/plans/2026-12-27-19-sim-crsi-comprehensive-review.md`), PR #87 (`c8bd15bc0`: `_check_sim_contract` in `src/context/verify.py`, `check_sim_md_drift` in `src/context/sim.py`, PR CI step in `.github/workflows/opsec-pr-gate.yml`, CLI doc fixes in `.agents/context-harness/README.md` / `src/context/context_harness.py`, stale-claim fixes in `research/sim-crsi-2611.18856/`, and SIM `P1` attempt 3), and PR #95 (`5ede3db89`: renamed `skills-to-distribute/skills/aiRPA/SKILL.md` from `aiRPC` while keeping wire `/rpc` endpoints, logged as SIM `P1` attempt 4) — established by `git log` and `gh pr list`.
- Open ready Lane 0 hotfix PR #96 (branch `fix/lane0-fleet-ci-sim-contract`, opened off `5ede3db89`) addresses the post-#87/#95 regressions: guards `.github/workflows/opsec-pr-gate.yml` when `src/context/engine.py` is absent, fixes fail-open/dead-branch/surface-coverage gaps in `src/context/verify.py`, adds retired `aiRPC` cleanup to `src/deploy_skills.sh` and `src/skills_selection.sh`, adds 5 assertions to `scripts/test-pqc-dist.sh`, and restores SIM `P1` hygiene by re-homing PR #95's `aiRPA` attempt verbatim to its own problem entry — established by `gh pr view 96`.
- Open Draft PR #88 (branch `docs/rpa-context-research-roadmap`) contributes three operator-adjudicated `question-me` decisions (`separate-operator-sign`, `block-with-waiver`, `v2-explicit-migration`), a 7-paper evidence table, and a cold-path diverse-review protocol, with zero code changes; its three operator decisions are folded verbatim into §4.2–§4.4 below so this plan is the single binding execution roadmap — established by inspecting that ref via `git show`.
- Our companion Plan 1 (`.agents/plans/2026-12-28-05-rpa-sim-precision-architecture.md`) and precision implementation slice on `feat/rpa-sim-precision-and-plans` (PR #89, merged cleanly with `origin/main` `5ede3db89`) add 14 relative citations from `arXiv:2611.18856v2`, `ainish-context sim-show [P<id>]`, 3-tier E.4.1 micro-evidence compact rendering, non-starving invariants budget + true surplus rollover, single `read_state()`, exact-file (`+4`) + rationale + multi-attempt file scoring, unresolved prior-missed tracking, narrowed `ACCEPTANCE_MARKERS`, `GoldfishSimSelector` in `src/context/verify.py`, Cold-Tier `SIM.md`/`EXPERIENCE.md` indexing in `src/context/index.py`, and SIM/non-starvation probes in `scripts/bench-context.py` — established by direct implementation and test verification on this branch.
- `src/deploy_opsec_ci.sh` copies `.github/workflows/opsec-pr-gate.yml` verbatim into every enrolled consumer repository on `--rules` / `--rules-sync --all`, while consumer repositories do not vendor `src/context/engine.py` — established by reading `src/deploy_opsec_ci.sh` and logged in `.agents/suggestions/2026-12-28-05-pr87-fleet-ci-and-sim-gaps.md` (fixed in Lane 0 PR #96).
- `.agents/context-harness/prime-profile.json` and `src/context/context_harness.py` retain retired v1 `elephant`/`goldfish` `section_caps` keys ignored by `src/context/engine.py` — established by reading those three files.
- `src/context/engine.py` currently validates `.agents/canonical/AGENTS.sig` by matching the envelope's `sha256` field without calling cryptographic ML-DSA-65 signature verification on the fast path — established by reading `src/context/engine.py`.
- `skills-to-distribute/skills/aiRPA/SKILL.md` is the live distributed skill after PR #95 (`5ede3db89`), using RPA (robot process automation) branding while preserving wire `/rpc` protocol v1 endpoints — established by reading `skills-to-distribute/skills/aiRPA/SKILL.md`.

## 3. Plan

### Threat model

**Asset:** Integrity and availability of the `ainish-coder` context compiler, `.agents/context-harness/sim.json`, and every consumer repository receiving rules and managed CI via `--rules`.
**Threats:** (1) Leaving PR #87's unguarded `opsec-pr-gate.yml` step on `main` breaks PR CI across all enrolled consumer repos on the next `--rules-sync`; (2) silently conflating competing agent designs leaves split contracts, duplicated logic, or `sim.json` ID/attempt merge conflicts; (3) implementing `sim/v2` signing with a `sha256`-only check creates false cryptographic assurance (`AGENTS.md` #11 violation); (4) unvalidated research transfers introduce complexity or circular metrics without measured utility.
**Controls:** Strict Masters Council 3-lane sequence (Lane 0 hotfix PR #96 → Lane 1 precision/synthesis PR #89 → Lane 2 `sim/v2` waves); explicit Cross-Agent Audit Matrix & Contradiction Register; real FIPS 204 ML-DSA-65 signature verification (never hash-field-only); matched-budget paired offline regression + source-retention gates (`scripts/bench-context.py`, `scripts/test-pqc-dist.sh`, `opsec-gate.mjs`); and human approval on every wave PR (zero self-merges).

### Goals

1. Provide an exhaustive, honest side-by-side audit of **all seven agent attempts** (PRs #84, #85, #86, #87, #88, #89, and #95) identifying every best/novel contribution to harvest and every defect fixed in Lane 0 or queued for Lane 2.
2. Explicitly adjudicate all **five cross-agent contradictions** and preserve PR #88's **three operator-adjudicated `question-me` decisions** verbatim in §4 so Draft PR #88 can be retired cleanly without losing any operator ruling.
3. Lock in the **Masters Council 3-lane execution sequence** (Lane 0 PR #96 → Lane 1 PR #89 → Lane 2 Waves 1–4) so every PR merges cleanly under human review without breaking the consumer fleet.

### Non-goals

- Executing Lane 2 (Waves 1–4) inside this PR (each wave lands as its own scoped, human-reviewed PR after Lane 0 PR #96 and Lane 1 PR #89 merge).
- Restoring any autonomous LLM proposer/selector loop or full-SIM hot-path prompt dump.
- Self-merging PR #96, PR #89, or closing PR #88 without operator confirmation.

### Cross-agent audit & best-of-breed harvest matrix

| Attempt | Branch / PR / State | Best & Novel Parts to **KEEP** | Defects / Gaps to **FIX or REJECT** |
|---|---|---|---|
| **A — Intake & Seed** | `docs/sim-crsi-review` / PR #84 (**Merged** `9be042991`) | Verified reloadable `DoclingDocument` JSON+MD+hash receipt (`sources/INTAKE.md`); stdlib `sim.json` v1 schema; exact-name merge; deterministic read-only `--context` read path; `RulesSeed` empty gen-0 seeding; `AGENTS.md` #8 within 160-line gate; `06-citation-ledger.md` & `07-rpa-design.md` RPA blocks. | Hit block exceeded 180/135 caps (fixed in #85); copied overly broad `ACCEPTANCE_MARKERS` (`coverage`/`freshness` — fixed in F); omitted `sim-show` drill-down (fixed in F). |
| **B — Budget & Scrub Fix** | `fix/sim-hit-render-budget` / PR #85 (**Merged** `13e589870`) | Real post-merge read-back discipline; per-problem de-duplicated token scoring (`MATCH_MIN_SCORE = 4`); untrusted-text scrubber hook + `flag_sink`; `HOME`-pinned dist-gate test fix; `P1` attempt 2. | Compact tier stripped rationale/outcome/provenance (E.4.1 Problem-Only regression) and pointed at `sim-status` (fixed in F); greedy `break` and invariants starvation remained (fixed in F). |
| **C — Gap Audit Roadmap** | `docs/sim-crsi-comprehensive-review` / PR #86 (**Merged** `3083c393d`) | Complete 5-block RPA as-built deviation table; prioritized P0–P3 gap register (enforcement, signing, lifecycle, provenance matching, concurrency locking, `next_id`/path validation, eval ledger); clear operator decision framing. | Snapshot of PR #85 state went stale after merge (fixed in #87); did not extract `arXiv:2611.18856v2`'s Table 8 or full 14-paper citation network (completed in F). |
| **D — Enforcement & Drift** | `feat/sim-enforcement-and-docs` / PR #87 (**Merged** `c8bd15bc0`) | Fail-closed `_check_sim_contract()` concept in `verify.py`; `check_sim_md_drift()` in `sim.py` + `sim_md_current` in `sim-validate`; repaired `sim-append` CLI examples in `README.md` & `context_harness.py`; stale-doc corrections across dossier; dogfooded `P1` attempt 3. | **Active regressions fixed in Lane 0 PR #96:** (1) unguarded `python3 src/context/engine.py` in `opsec-pr-gate.yml` breaks consumer repos via `deploy_opsec_ci.sh`; (2) dead `if data is not None and errors:` branch + fail-open `git show` exception + collapsed untracked dirs in `verify.py`; (3) `HARNESS_SURFACE_PATHS` missed 9 context/dist files; lacks audited waiver (queued for Lane 2 Wave 1). |
| **E — Operator-Adjudicated Roadmap** | `docs/rpa-context-research-roadmap` / PR #88 (**OPEN — Draft; decisions folded into §4.2–§4.4 here**) | Three binding operator-adjudicated `question-me` decisions: (1) `separate-operator-sign` (pending `SimAppend` vs authorized ML-DSA-65 `SimSign`), (2) `block-with-waiver` (`CloseHarnessEdit`), (3) `v2-explicit-migration` (`ainish-rag/sim/v2`); strict primary-source evidence discipline; cold-path diverse-review protocol preserving dissent; externalized evaluation standard. | Zero code landed; `CONFLICTING` after #87/#95; did not catch PR #87's fleet-breaking `opsec-pr-gate.yml` bug, `sim-status` dead pointer, E.4.1 compact regression, `prime-profile.json` dead keys, or `engine.py:8848` hash-only `AGENTS.sig` anti-pattern; surveyed 6 external papers vs Attempt F's 14. Folded into this master plan so PR #88 can be retired cleanly after PR #89 merges. |
| **F — Precision Synthesis & Slice** | `feat/rpa-sim-precision-and-plans` / PR #89 (**Lane 1 — Updated onto `5ede3db89`**) | 14-citation relative-literature extraction (Table 8 transferability taxonomy, SkillHone, ModularRSI, Harmony Harness, Life-Harness, Better Harnesses/SLMs, Memory Transfer Learning, Rethinking Evaluation/Forgetting); `ainish-context sim-show [P<id>]` fast-path drill-down + alias resolution; 3-tier E.4.1 micro-evidence compact hit; non-starving invariants allocator + true surplus rollover; single `read_state()`; exact-file (`+4`) + rationale + multi-attempt file scoring; unresolved prior-missed retention; narrowed `ACCEPTANCE_MARKERS`; `GoldfishSimSelector` in `--context-review-packet`; Cold-Tier `SIM.md`/`EXPERIENCE.md` indexing; `bench-context.py` SIM/non-starvation probe; `P2` attempt 1; caught PR #87 fleet-CI blocker and `AGENTS.sig` hash-only warning. | Intentionally leaves Lane 0 hotfixes in PR #96 and defers `sim/v2` ML-DSA-65 signing, `O_EXCL` locking, waivers, `prime-profile.json` v2 migration, and Wave 2–4 semantics to Lane 2 scoped PRs so diffs stay cleanly reviewable. |
| **G — `aiRPA` Skill Rebrand** | `chore/airpa-rename` / PR #95 (**Merged** `5ede3db89`) | Clean operator-confirmed rename of `skills-to-distribute/skills/aiRPC` → `aiRPA` (directory, brand/env/state/shape identifiers, both skill indexes) while preserving wire `/rpc` protocol v1 endpoints and live smoke verification (`AIRPA_HOME`). | **Fixed in Lane 0 PR #96:** omitted `aiRPC` from `src/deploy_skills.sh` retired-pack sweep and `src/skills_selection.sh` exclusions (leaving stale `aiRPC` copies on enrolled machines); forced cosmetic skill rebrand into SIM `P1` Attempt 4 due to missing waiver/problem separation (re-homed verbatim to its own problem in Lane 0 PR #96). |

### Cross-agent contradiction & adjudication register

Every disagreement across attempts A–G is recorded explicitly below instead of being smoothed over:

| # | Conflict | Competing Positions | Evidence-Backed Adjudication |
|---|---|---|---|
| **C1** | **`aiRPC → aiRPA` skill directory rename** | Plan `2026-12-26-23` & PR #86 queued `aiRPC → aiRPA` on a dedicated PR; PR #88 §3 excluded renaming `aiRPC`; operator confirmed and merged PR #95 (`5ede3db89`) renaming `skills-to-distribute/skills/aiRPC` → `aiRPA`. | **Resolved on `main` (`5ede3db89`) + completed in Lane 0 PR #96.** Standardize "RPA blocks (robot process automation)" across all context docs/plans, keep wire `/rpc` HTTP endpoints intact, and sweep legacy `aiRPC` in `src/deploy_skills.sh` & `src/skills_selection.sh` (Lane 0 PR #96). |
| **C2** | **Managed CI workflow vs consumer repos (`opsec-pr-gate.yml`)** | PR #87 merged root-only `python3 src/context/engine.py` into managed `opsec-pr-gate.yml`; `deploy_opsec_ci.sh` copies that workflow verbatim to consumer repos that lack `src/context/`. | **Guarded in Lane 0 PR #96; optional standalone gate in Lane 2.** PR #96 wraps the step in `if [ -f "src/context/engine.py" ]; then ... fi` with fail-closed JSON error handling and adds a scratch consumer-repo test to `scripts/test-pqc-dist.sh`. Lane 2 decides whether to also ship a tiny stdlib `.github/scripts/opsec/sim-gate.py` for consumer repos. |
| **C3** | **ML-DSA-65 signature verification on `--context` hot path** | PR #88 (operator-selected `separate-operator-sign`) mandates ML-DSA-65 verification before `--context` trusts `sim.json`; `bin/ainish-context` keeps `--context` on bare `python3` (no `cryptography>=47` `uv` startup latency of ~1.4s), and `engine.py:8848` only checks the envelope's `sha256` field. | **No silent downgrade (`AGENTS.md` #11).** In Lane 2 Wave 1, choose ONE honest cryptographic mechanism for `sim/v2`: verify via the compiled Rust `pqc-secrets` binary (`< 20ms`, zero `uv` overhead) or pre-installed `cryptography>=47` in Python, returning `sim-sig-unverified` (degraded, zero hits) when neither verifier is present — NEVER fake ML-DSA verification with a `sha256`-field match. |
| **C4** | **`ACCEPTANCE_MARKERS` scope in `sim.py`** | PR #84 copied all 8 Phase-0 tokens including `"coverage"` and `"freshness"`; Attempt F (PR #89) removed `"coverage"` and `"freshness"` while keeping `concentration`, `redundancy`, `win_rate`, `winrate`, `noul`, `decision_score`. | **Adopt Attempt F's narrowed list (PR #89).** Working agents must be able to document edits to `verify.py`'s `dox_freshness` check and unit test coverage without false rejections, while actual scorer/gate tokens stay blocked. |
| **C5** | **`prime-profile.json` `section_caps` schema** | Existing `prime-profile.json` and `context_harness.py` validate/seed v1 keys (`elephant`, `goldfish`) that `engine.py` ignores; PRs #84–#88/#95 left this untouched. | **Migrate cleanly in Lane 2 Wave 1.** Update `prime-profile.json` and `context_harness.py` to v2 keys (`orientation`, `scaffold`, `invariants`, `retrieval`), keep a strict v1-compat reader for older consumer repos, and wire `engine.py` cleanly so `prime-profile.json` never lies about live caps. |

### Masters Council 3-lane unified execution roadmap (Lanes 0–2 / Waves 0–4)

```mermaid
flowchart TD
  L0["Lane 0 (Wave 0a — PR #96, OPEN/Ready)<br/>Guard consumer opsec-pr-gate.yml · Fail-closed verify.py · Sweep retired aiRPC · Restore SIM P1 hygiene"]
  L1["Lane 1 (Wave 0b — PR #89, Updated onto 5ede3db89)<br/>sim-show + E.4.1 micro-evidence + non-starving invariants + Goldfish SIM + Cold-Tier SIM.md + unified Plan 2 folding #88"]
  L2W1["Lane 2 / Wave 1 — Signed SIM v2, Locking, Waivers & Profile v2<br/>Real ML-DSA-65 SimSign/SimVerify · O_EXCL append lock · Audited CloseHarnessEdit waiver · prime-profile v2"]
  L2W2["Lane 2 / Wave 2 — Rich Research Semantics<br/>Lifecycle status · Table 8 transfer_class · ModularRSI module · AHE predicted_at/evaluated_at · RRSI cost_delta · SkillHone lineage"]
  L2W3["Lane 2 / Wave 3 — Provenance Matching & Pareto Eval Ledger<br/>Provenance-weighted/decaying SimMatch (probe-gated) · Harmony Harness Pareto + Source-Retention bench ledger"]
  L2W4["Lane 2 / Wave 4 — Contract Sync & Fleet Rollout<br/>AGENTS.md <=160 sync · test-pqc-dist fleet CI test · --rules-verify · --security-posture"]
  L0 --> L1 --> L2W1 --> L2W2 --> L2W3 --> L2W4
```

#### Lane 0 (Wave 0a) — Fleet-CI & SIM Contract Hotfix (PR #96 — OPEN & Ready)

1. Guard `.github/workflows/opsec-pr-gate.yml` SIM step with `if [ -f "src/context/engine.py" ]; then ... fi` and fail-closed `try/except ValueError` on `json.loads`.
2. Fix `src/context/verify.py:_check_sim_contract()` dead `if data is not None and errors:` → `if errors:`, fail closed on unresolvable `base_ref` and corrupted base `sim.json`, switch `_collect_changed_files()` to `git status --porcelain -uall`, tighten `api_token_literal`, and expand `HARNESS_SURFACE_PATHS` (+9 context/dist files).
3. Add `aiRPC` retired-pack sweep to `src/deploy_skills.sh` & `src/skills_selection.sh` and add 5 assertions (including consumer-repo CI guard test) to `scripts/test-pqc-dist.sh`.
4. Restore SIM `P1` hygiene by re-homing PR #95's `aiRPA` attempt verbatim to `P2` and recording Lane 0 as `P1` Attempt 4.
5. Wait for green CI and human merge of PR #96 first.

#### Lane 1 (Wave 0b) — Precision Slice & Unified Synthesis (PR #89 — Updated onto `5ede3db89`)

1. Merge `origin/main` (`5ede3db89`) cleanly into `feat/rpa-sim-precision-and-plans`, preserving PR #87's `check_sim_md_drift` + `_check_sim_contract` and PR #95's `aiRPA` rename alongside PR #89's `sim-show`, E.4.1 micro-evidence compact hit, non-starving invariants, `GoldfishSimSelector`, Cold-Tier `SIM.md` indexing, and `bench-context.py` Probe 5.
2. Fold PR #88's three verbatim operator-adjudicated decisions (§4.2–§4.4 below) into this master plan so there is one unambiguous execution roadmap on `main` (allowing Draft PR #88 to be closed cleanly once PR #89 merges).
3. Note: If PR #96 merges before PR #89 (recommended order), PR #89 needs only a 1-file `sim.json`/`SIM.md` renumber (`P2 -> P3`) on top of PR #96 with zero code conflicts.

#### Lane 2 / Wave 1 — Signed `sim/v2`, Concurrency Safety, Waivers & `prime-profile` v2 (1–2 Scoped PRs)

- **Schema `ainish-rag/sim/v2` + Explicit v1 Migration (`src/context/sim.py`, `src/context/engine.py`):**
  - Non-mutating `ainish-context sim-migrate` preserves v1 source backup and writes canonical v2 pending operator signature (per §4.4 `v2-explicit-migration`).
  - Separate `ainish-context sim-append` (working agent → writes unsigned/pending revision) from `ainish-context sim-sign` (authorized operator/deployment ML-DSA-65 signer using `pqc-secrets` runtime memory, emitting `.agents/context-harness/sim.json.sig`, per §4.2 `separate-operator-sign`).
  - Real FIPS 204 ML-DSA-65 verification against a pinned public key in `SimVerify` (Rust `pqc-secrets` fast-path or `cryptography>=47`; NEVER `sha256`-field-only!). Unsigned/tampered present `sim.json` → zero hits + explicit `degraded: sim-sig-invalid|sim-pending`.
  - Consumer repos without signer access: `--rules` / `context-seed` leaves `sim.json` absent or explicitly pending and reports the missing sign step cleanly.
- **Append Integrity & Concurrency (`src/context/sim.py`):**
  - `O_EXCL` atomic lock around read-modify-write (reusing `context_harness.acquire_lock` pattern); validate `next_id > max(existing IDs)`; reject `..` / absolute paths in `attempt.files`; sanitize `carried_from` values before rendering `SIM.md`; pre-validate caps before mutating in-memory structure.
- **Audited `CloseHarnessEdit` Waiver (`src/context/verify.py`, `src/deploy_opsec_ci.sh`):**
  - Add narrow, human-reviewed waiver format (e.g., `.agents/context-harness/waivers.json` or PR-scoped signed waiver referencing exact commit + reason) for non-behavioral refactors (per §4.3 `block-with-waiver`); require signed attempt for non-waived edits under `v2`.
- **`prime-profile.json` v2 Section Caps (`src/context/context_harness.py`, `.agents/context-harness/prime-profile.json`, `src/context/engine.py`):**
  - Migrate `CAP_KEYS` and `BASE_PROFILE["section_caps"]` to `("orientation", "scaffold", "invariants", "retrieval")` (`0.15 / 0.25 / 0.15 / 0.45`) with backwards-compatible v1 reader for legacy consumer targets.

#### Lane 2 / Wave 2 — Research-Backed SIM Semantics (1 Scoped PR)

- **Problem Lifecycle & Alias Normalization (`sim/v2`):** `status: active | resolved | superseded | stale`, optional `superseded_by: P<id>`, active alias merge (`P6 -> P5`), and `SimMatch` filtering/demotion of `resolved`/`superseded` problems unless `--history`.
- **Table 8 Transferability Taxonomy & ModularRSI Tagging (`arXiv:2611.18856v2` Table 8, `arXiv:2609.14857`):** Add `transfer_class` (`reused_directly | reused_with_adaptation | inherited_and_extended | setting_dependent`) and `module` enum (`orientation_context | retrieval_index | scaffold_gts | invariants_sim | verify_completion | evergreen_memory | rules_distribution | federation_pqc`).
- **AHE Pre-Eval Accounting & RRSI Cost Deltas (`arXiv:2604.25850`, `arXiv:2609.24972`):** Add `predicted_at` vs `evaluated_at`, explicit `outcome_state` (`unevaluated | evaluated`), consistency check (`fixed ∩ missed == ∅`), computed prediction hit-rate in `sim-show`, and optional `cost_delta` (`tokens_delta`, `latency_ms_delta`). Surface rejected attempts with a `D.2` rule-6 revisit notice (`revisit only with new evidence`).
- **SkillHone Lineage (`EMNLP 2026`):** Optional `sim_problem: P<id>` frontmatter key in `.agents/context-harness/skills/<slug>/SKILL.md`, validated against `sim.json` when present.

#### Lane 2 / Wave 3 — Provenance-Aware Matching & Harmony Harness Pareto Eval Ledger (1 Scoped PR)

- **Provenance-Aware `SimMatch` + Evidence Decay (`D.2` rules 2/8, `F.5`):** Weight hits by `harness_generation` match, `domain`/`module` match, and deterministic age decay from `recorded_at` — **adopted ONLY if paired offline probes show measurable precision/recall gain without regressing source retention** (`arXiv:2607.12227` + PR #88 T6 external held-out rule).
- **Multi-Objective Pareto & Source-Retention Evaluation Ledger (`arXiv:2610.15150`, `arXiv:2611.03219`, `arXiv:2607.13683`):** Extend `scripts/bench-context.py` with `--compare-baseline <json>` enforcing HarnessBank's 4 deterministic screening gates (schema/syntax validity → mechanism activation → paired non-regression on all frozen source-retention tasks → net Pareto gain with `opsec_findings == 0` and budget compliance). Persist minimized score/provenance snapshots only (no raw agent traces).

#### Lane 2 / Wave 4 — Contract Synchronization & Fleet Verification (1 Scoped PR)

- Synchronize `AGENTS.md` (byte-neutral, strictly `<= 160` lines), `llms.txt`, `src/templates/llms.txt`, `.agents/llms.txt`, `.agents/context-log/llms.txt`, and `research/sim-crsi-2611.18856/{06-citation-ledger,07-rpa-design}.md` with as-built v2 behavior and extended relative citations.
- Verify fleet readiness with `bash scripts/test-pqc-dist.sh`, `ainish-coder --rules-verify`, and `ainish-coder --security-posture`.

### Files and symbols (across Lanes 0–2)

- Lane 0 (PR #96): `.github/workflows/opsec-pr-gate.yml`, `src/context/verify.py`, `src/deploy_skills.sh`, `src/skills_selection.sh`, `scripts/test-pqc-dist.sh`, `.agents/context-harness/{sim.json,SIM.md}`.
- Lane 1 (PR #89): `src/context/sim.py`, `src/context/engine.py`, `src/context/verify.py`, `src/context/index.py`, `bin/ainish-context`, `scripts/bench-context.py`, `llms.txt`, `.agents/context-log/llms.txt`, `.agents/context-harness/{sim.json,SIM.md}`.
- Lane 2 / Wave 1: `src/context/sim.py`, `src/context/engine.py`, `src/context/verify.py`, `src/context/context_harness.py`, `.agents/context-harness/prime-profile.json`, `src/deploy_opsec_ci.sh`, `scripts/test-pqc-dist.sh`.
- Lane 2 / Wave 2: `src/context/sim.py`, `src/context/engine.py`, `.agents/context-harness/skills/*/SKILL.md`, `src/context/tests/test_sim.py`.
- Lane 2 / Wave 3: `src/context/sim.py`, `scripts/bench-context.py`, `src/context/tests/test_sim.py`, `src/context/tests/test_index.py`.
- Lane 2 / Wave 4: `AGENTS.md`, `llms.txt`, `src/templates/llms.txt`, `.agents/llms.txt`, `.agents/context-log/llms.txt`, `research/sim-crsi-2611.18856/`.

### Risks and mitigations

| Risk | Mitigation |
|---|---|
| Leaving PR #87's unguarded `opsec-pr-gate.yml` on `main` halts consumer-repo CI across the fleet | Fixed immediately in Lane 0 PR #96 with a scratch consumer-repo assertion in `scripts/test-pqc-dist.sh`. |
| Merge conflict in `.agents/context-harness/sim.json` when Lane 0 PR #96 merges before Lane 1 PR #89 | PR #89 has zero code conflicts with PR #96; only `sim.json`/`SIM.md` needs a 1-file renumber (`P2 -> P3`) and `SIM.md` regeneration if #96 merges first. |
| Real ML-DSA-65 verification adds latency to `--context` hot path | Use compiled `pqc-secrets` Rust verifier or cached pinned-key check in Python (`cryptography>=47`) with explicit benchmark budget (`< 250ms` p50) and zero `uv` cold-start penalty; never downgrade silently to hash-only. |
| Over-engineering v2 fields creates ceremony that discourages working agents from recording SIM | Keep only load-bearing fields required (`rationale`, `predicted`, `fixed`, `missed`, `provenance`); make Wave 2 metadata (`transfer_class`, `module`, `cost_delta`) clean validated enums with sensible defaults where appropriate. |

## 4. Clarifications

### 4.1 Merge sequencing across Lanes 0–2 (Masters Council adjudication)

- **Question:** In what order should the hotfix, PR #89, PR #88, and `sim/v2` waves land now that PR #87 and PR #95 are merged?
- **Options:** 1. (Recommended) Land Lane 0 hotfix PR #96 first → land Lane 1 precision/synthesis PR #89 (folding PR #88's three operator decisions into §4.2–§4.4 so Draft PR #88 can be closed cleanly) → execute Lane 2 (`sim/v2` Waves 1–4) in scoped PRs; 2. Combine Lane 0, Lane 1, and Lane 2 into one mega-PR — delays urgent consumer-repo CI fix and produces an unreviewable diff.
- **Selected:** Option 1 — 3-lane sequence approved by operator following the Masters Council debate.
- **Trade-off accepted:** One tiny `sim.json`/`SIM.md` renumber on PR #89 if PR #96 merges first.
- **asked:** operator
- **resolved by:** operator approved proceeding with the Masters Council 3-lane sequence (`PR #96` → `PR #89` → Lane 2).

### 4.2 SIM signing authority and read eligibility (carried verbatim from PR #88 §4.1)

- **Question:** Where should the authorization boundary sit for signing a SIM revision so that `--context` never treats an unsigned or tampered memory as trusted?
- **Options:** 1. (Recommended) `sim-append` creates a pending revision; a separately authorized operator/deployment identity signs the canonical bytes with the existing ML-DSA-65 tooling, and `--context` exposes matches only after verification — least privilege and no signing authority silently granted to every working agent, at the cost of an explicit sign step. 2. Let `sim-append` request a signature from an authorized runtime signer after validation, with signing attributed and auditable per append — smoother agent workflow, but expands signer authority into the writer path and needs a strict confirmation/policy boundary.
- **Selected:** `sim-append` creates a pending revision; a separately authorized operator/deployment identity signs the canonical bytes; `--context` surfaces matches only after verification.
- **Trade-off accepted:** An explicit sign step is required; working agents do not receive signing authority by default.
- **asked:** operator (via `question-me` in PR #88)
- **resolved by:** operator selected `separate-operator-sign`.

### 4.3 CloseHarnessEdit enforcement (carried verbatim from PR #88 §4.2)

- **Question:** Should the repository block a PR when a covered harness/context surface changes without a verified SIM attempt?
- **Options:** 1. (Recommended) Make `--context-verify` and CI block covered changes without a valid signed attempt, with a narrow, documented waiver for edits that do not alter harness behavior — this makes the existing `AGENTS.md` requirement enforceable, but requires precise path detection. 2. Keep the check warning-only and require human review — fewer false blocks, but the existing requirement remains a convention and can be missed.
- **Selected:** Block covered changes in `--context-verify` and CI when there is no verified SIM attempt; allow only a narrow documented waiver.
- **Trade-off accepted:** Precise deterministic path detection and an auditable waiver mechanism are required to control false positives. PR #87 landed the initial gate, PR #96 closes its fail-open and path-coverage gaps, and Lane 2 Wave 1 adds the audited waiver + signed-attempt check.
- **asked:** operator (via `question-me` in PR #88)
- **resolved by:** operator selected `block-with-waiver`.

### 4.4 SIM schema evolution (carried verbatim from PR #88 §4.3)

- **Question:** How should the plan evolve SIM for lifecycle, outcome, and integrity metadata while preserving existing v1 records?
- **Options:** 1. (Recommended) Introduce `ainish-rag/sim/v2` with a strict, read-only v1 parser and an explicit deterministic migration that preserves the original and requires the authorized signer — clear semantics and auditable migration, at the cost of a migration step. 2. Add optional fields to v1 and retain the current format identifier — less immediate churn, but risks older readers silently assigning different meaning to new records.
- **Selected:** Introduce `ainish-rag/sim/v2`, retain strict v1 reading, and require explicit signed migration that preserves the original.
- **Trade-off accepted:** A migration step and compatibility tests are required; context reads never mutate old records.
- **asked:** operator (via `question-me` in PR #88)
- **resolved by:** operator selected `v2-explicit-migration`.

## 5. Todos

- [ ] **W0-1** Land Lane 0 hotfix PR #96 (`fix/lane0-fleet-ci-sim-contract`): consumer-repo `opsec-pr-gate.yml` guard, fail-closed `verify.py` + expanded `HARNESS_SURFACE_PATHS` + `-uall`, retired `aiRPC` sweep in `deploy_skills.sh`/`skills_selection.sh`, 5 new `test-pqc-dist.sh` assertions, and SIM `P1` hygiene (`aiRPA` moved to `P2`); verify CI and obtain human merge.
  - from: §3 Lane 0 | done when: PR #96 merged to `main` with green CI and fleet-safe consumer guard | verify: `gh pr view 96 --json state,mergedAt,statusCheckRollup`
- [ ] **W0-2** Land Lane 1 PR #89 (`feat/rpa-sim-precision-and-plans`, updated onto `5ede3db89` with PR #88's three operator decisions folded into §4.2–§4.4) and retire superseded Draft PR #88 per operator confirmation.
  - from: §3 Lane 1 | done when: `main` contains #87/#95/#96 + PR #89 precision slice + unified master plan with all tests and probes green | verify: `python3 -m unittest discover -s src/context/tests -p 'test_*.py' && python3 scripts/bench-context.py`
- [ ] **W1-1** Implement `ainish-rag/sim/v2` with separate `sim-append` (pending) vs `sim-sign` (authorized operator ML-DSA-65 signer), real FIPS 204 cryptographic verification (no hash-only downgrade), strict non-mutating v1→v2 migration, `O_EXCL` append lock, monotonic `next_id`, and safe `files`/`carried_from` validation.
  - from: §3 Lane 2 Wave 1, §4.2, §4.4, C3 | done when: signed/unsigned/tampered/migrated/concurrent negative tests pass and `--context` degrades on unverified SIM | verify: `python3 -m unittest src/context/tests/test_sim.py src/context/tests/test_index.py`
- [ ] **W1-2** Complete `CloseHarnessEdit` audited waiver mechanism and migrate `prime-profile.json` + `src/context/context_harness.py` to v2 `section_caps` (`orientation`, `scaffold`, `invariants`, `retrieval`) with v1-compat reading.
  - from: §3 Lane 2 Wave 1, §4.3, C5 | done when: waiver positive/negative tests and v2 profile tests pass | verify: `python3 -m unittest src/context/tests/test_verify.py && bash scripts/test-pqc-dist.sh`
- [ ] **W2-1** Add Wave 2 research semantics to `sim/v2`: problem lifecycle `status`, Table 8 `transfer_class`, ModularRSI `module`, AHE `predicted_at`/`evaluated_at` + hit-rate stats, RRSI `cost_delta` + rejected-direction guard, and optional SkillHone `sim_problem:` frontmatter on staged skills.
  - from: §3 Lane 2 Wave 2 | done when: schema validation, `sim-show`, and `SimMatch` tests cover every new enum and lifecycle filter | verify: `python3 -m unittest src/context/tests/test_sim.py`
- [ ] **W3-1** Prototype and probe provenance-aware `SimMatch` + age decay and build the Harmony Harness multi-objective Pareto + Source-Retention `--compare-baseline` gate in `scripts/bench-context.py`; adopt weighting only if paired probes prove measurable gain without regression.
  - from: §3 Lane 2 Wave 3 | done when: paired probe ledger records before/after Pareto vector and source retention with zero regressions | verify: `python3 scripts/bench-context.py --json`
- [ ] **W4-1** Synchronize `AGENTS.md` (`<= 160` lines), `llms.txt`, `src/templates/llms.txt`, `.agents/` DOX, and `research/sim-crsi-2611.18856/` dossier; verify fleet with `--rules-verify` and `--security-posture`.
  - from: §3 Lane 2 Wave 4 | done when: all docs agree with code and `test-pqc-dist.sh` + `--security-posture` pass | verify: `bash scripts/test-pqc-dist.sh && ainish-coder --security-posture`

## 6. Verification

- Every wave PR must pass: `python3 -m unittest discover -s src/context/tests -p 'test_*.py'`, `python3 scripts/bench-context.py`, `ainish-context sim-validate`, `bash scripts/test-pqc-dist.sh`, `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`, and `ainish-coder --context-verify --base origin/main`.
- Lane 0 (PR #96) additionally verifies `opsec-pr-gate.yml` succeeds cleanly inside a scratch consumer repository lacking `src/context/engine.py`.
- Lane 2 Wave 1 additionally verifies real ML-DSA-65 signature rejection when a single byte of `sim.json` or its signature is flipped, and explicit degradation when the verifier is absent.
- Every merge requires green CI and explicit human approval; zero self-merges.

## 7. Open Decisions

- **PR #88 disposition after PR #89 merges** — operator confirms closing superseded Draft PR #88 now that its three §4 operator decisions are preserved verbatim in §4.2–§4.4 here.
- **Exact pinned ML-DSA-65 verification identity & runtime verifier path (Lane 2 Wave 1)** — operator confirms reusing the local Rust `pqc-secrets` verifier vs `cryptography>=47` and pinned key location (no silent hash-only downgrade).
- **Consumer-repo standalone `sim-gate.py` distribution (Lane 2 Wave 1)** — operator decides whether enrolled consumer repos should only skip the root `engine.py` CI check (Lane 0 PR #96 guard) or also receive a vendored stdlib `.github/scripts/opsec/sim-gate.py` validator.
