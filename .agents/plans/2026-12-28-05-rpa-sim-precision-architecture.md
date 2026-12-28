---
plan_format: ainish/plan/v1
slug: rpa-sim-precision-architecture
date: 2026-12-28
status: implementing
branch: feat/rpa-sim-precision-and-plans
worktree: ../ainish-coder-wt-rpa-sim-precision
task_record: .agents/tasks/2026-12-28-05-rpa-sim-precision-and-plans.md
operator: diverse-intelligence-review
---

# Plan: High-Precision RPA Context Architecture & Relative-Citation SIM Integration

## 1. Problem

Prior passes completed the Docling intake of *Self-Improvement Memory Enables Continual Recursive Self-Improvement* (`arXiv:2611.18856v2`) and landed an initial deterministic SIM schema and read path (PRs #84–#86), with enforcement and roadmap PRs waiting (#87, #88). However, the earliest planning lane stayed too anchored on Docling extraction plumbing, used legacy "RPC blocks" terminology instead of **RPA blocks (robot process automation)**, left most of `arXiv:2611.18856v2`'s citation network and Table 8 / Appendix F transfer mechanics unextracted, and missed several concrete defects in the live `--context` compiler, compact hit renderer, invariants allocator, Goldfish review packet, and waiting PR #87's distributed CI workflow. We need a masterfully engineered, citation-grounded RPA architecture covering `.agents/` context folders, `ainish-coder --context`, `llms.txt`, `AGENTS.md`, and distributed `--rules` tooling — plus a surgical, non-conflicting precision implementation slice that fixes real defects immediately while keeping the compiler strictly deterministic and SIM writes strictly off-compiler.

## 2. Anchor Facts

- Latest `origin/main` is `3083c393d` (PR #86 merged); PR #84 (`9be042991`) and PR #85 (`13e589870`) are merged, while PR #87 (`feat/sim-enforcement-and-docs`) and Draft PR #88 (`docs/rpa-context-research-roadmap`) are open and awaiting human review — established by `git log` and `gh pr list`.
- The local Docling intake of `arXiv:2611.18856v2` (35 pages, 16 tables, full references and Appendices A–F) is already verified and reloadable at `research/sim-crsi-2611.18856/sources/INTAKE.md` and `research/sim-crsi-2611.18856/sources/arxiv-2611.18856v2.docling.md` — established by direct read-back.
- The Harness² dossier and Phase 0 circular-gate proof live at `research/context-priming-master/08-phase0-findings.md` and `research/context-priming-master/09-as-built.md` — established by direct read-back.
- Live `src/context/sim.py` implements `SIM_FORMAT = "ainish-rag/sim/v1"`, `append_attempt()`, `read_state()`, `match_problems()`, and `render_matches()` with `MATCH_MIN_SCORE = 4`; `_format_hit_compact()` currently drops `rationale`, `predicted/fixed/missed`, and `provenance` and points agents to `ainish-context sim-status` — established by reading `src/context/sim.py`.
- `run_sim_status()` in `src/context/engine.py` prints only problem/attempt counts and problem IDs (`SIM: 1 problem(s), 2 attempt(s), next_id=2 / ids: P1`), not the record that `_format_hit_compact()` directs agents to inspect — established by reading `src/context/engine.py` and running `ainish-context sim-status`.
- `render_invariants_section()` in `src/context/engine.py` gives `SimMatch` first claim on the entire `invariants_cap`, calls `read_state()` independently from `_sim_orientation_line()`, and `run_context_command()` rolls invariants budget to retrieval only on an all-or-nothing basis (`0 if invariants_text else caps["invariants"]`) — established by reading `src/context/engine.py`.
- `src/context/sim.py` copies `ACCEPTANCE_MARKERS` containing `"coverage"` and `"freshness"` onto every SIM text field, which rejects legitimate harness edits referencing test coverage or `verify.py`'s `dox_freshness` check — established by reading `src/context/sim.py`.
- `.agents/context-harness/prime-profile.json` and `src/context/context_harness.py` still declare retired v1 `section_caps` keys (`elephant`, `goldfish`), while `src/context/engine.py` ignores `harness_settings["section_caps"]` in favor of `CONTEXT_SECTION_CAPS` (`orientation`, `scaffold`, `invariants`, `retrieval`) — established by reading `.agents/context-harness/prime-profile.json`, `src/context/context_harness.py`, and `src/context/engine.py`.
- `src/context/verify.py` builds `<GOLDFISH_REVIEW_PACKET>` via `build_review_packet()` with `active_invariants` drawn only from `.agents/memories/` gotchas and zero `[sim]` harness-edit history — established by reading `src/context/verify.py`.
- `src/context/index.py` drops `.agents/context-harness/SIM.md` and `.agents/context-harness/EXPERIENCE.md` during corpus classification rather than indexing them in the Cold Tier (`--history`) — established by reading `src/context/index.py`.
- `src/deploy_opsec_ci.sh` copies `.github/workflows/opsec-pr-gate.yml` verbatim into every enrolled consumer repo on `--rules` / `--rules-sync --all`, whereas consumer repos do not vendor `src/context/engine.py` — established by reading `src/deploy_opsec_ci.sh` and `.github/workflows/opsec-pr-gate.yml`.
- `AGENTS.md` is at 160/160 lines (`scripts/test-pqc-dist.sh` enforces `<= 160`), and `src/context/engine.py` verifies `.agents/canonical/AGENTS.sig` by comparing the envelope's `sha256` field without calling cryptographic ML-DSA-65 verification on the fast path — established by `wc -l AGENTS.md` and reading `src/context/engine.py`.
- `scripts/bench-context.py` benchmarks 9 offline context tasks and currently has zero probes for SIM recall, SIM near-miss precision, compact micro-evidence, or invariants non-starvation — established by reading `scripts/bench-context.py`.

## 3. Plan

### Threat model & risk classification

**Risk posture:** Security-critical / Human-in-the-loop / Integrity-sensitive repository & fleet distribution surface (`ainish-security` §10).
**Asset:** Integrity of `.agents/context-harness/sim.json`, trustworthiness and budget fairness of `<CONTEXT_INJECTION>` and `<GOLDFISH_REVIEW_PACKET>`, and CI availability across every consumer repository enrolled via `ainish-coder --rules`.
**Threats:** (1) Indirect prompt injection or forged outcomes inside `sim.json` steering future harness edits (`OWASP LLM01`, `ASI01`, `ASI06`); (2) compact rendering collapsing into Problem-Only Memory (empirically shown to underperform no-memory continuation by up to −1.82 points in `arXiv:2611.18856v2` §4.2) or starving live repo gotchas; (3) fleet-wide CI breakage if a root-only workflow command propagates via `deploy_opsec_ci.sh`; (4) silent downgrade of cryptographic verification to a JSON hash-field check; (5) negative transfer from copying concrete repo-local SIM attempts into consumer repos.
**Worst realistic outcome:** Poisoned or incomplete harness memory steers an agent to weaken security/context controls, or a broken managed workflow halts PR delivery across the entire enrolled fleet.
**Controls:** Strict data/instruction separation with untrusted-text scrubbing; read-only deterministic hot compiler (zero LLM, zero disk writes to `sim.json`); bounded, non-starving budget partitioning; fail-closed verification with explicit degraded status; off-compiler working-agent writes (`sim-append`) separated from authorized ML-DSA-65 signing (`sim-sign` in v2); consumer-repo empty gen-0 seeding only; and human review before any merge.

### Goals

1. Deliver a high-precision synthesis of `arXiv:2611.18856v2` **and its relative citation network (15 primary works)**, mapping every verified mechanism to deterministic local code or an explicit refusal.
2. Specify complete **RPA blocks (robot process automation)** pseudo-code covering `.agents/`, `ainish-coder --context`, `llms.txt`, `AGENTS.md`, and distributed `--rules` tooling, cleanly retiring all "RPC blocks" terminology.
3. Document all 10 code-verified defects in `main` and open PRs (#87, #88) — including the fleet-breaking PR #87 CI step — before any merge propagates them.
4. Implement a surgical, non-conflicting **Precision Slice** in this worktree (`sim-show`, E.4.1 micro-evidence compact hits, non-starving invariants budget + true surplus rollover, single `read_state()`, multi-attempt file + rationale scoring + unresolved-prediction retention, narrowed `ACCEPTANCE_MARKERS`, Goldfish review-packet SIM selector, Cold-Tier `SIM.md`/`EXPERIENCE.md` indexing, and `bench-context.py` SIM probes) with comprehensive unit tests and our own `sim-append` record.
5. Prepare a separate **Cross-Agent Synthesis & Full-Implementation Plan** (`.agents/plans/2026-12-28-05-cross-agent-sim-rpa-synthesis.md`) reconciling PRs #84, #85, #86, #87, #88, and this PR into one unified execution roadmap.

### Non-goals

- Re-converting `arXiv:2611.18856v2` with Docling (already verified with reload + hash receipt in `sources/INTAKE.md`).
- Restoring `learn-harness` or putting any LLM proposer/selector/judge on the `--context` hot path.
- Duplicating PR #87's `_check_sim_contract` or `check_sim_md_drift` implementation (PR #87 is open and waiting; our findings are logged as pre-merge fixes in the synthesis plan and a `.agents/suggestions/` file).
- Expanding `AGENTS.md` past 160 lines or mutating `main`'s pre-existing dirty `.agents/canonical/AGENTS.sig`.
- Copying repo-local SIM attempts into consumer repositories via `--rules` (refused by both security boundary and `arXiv:2604.14004` negative-transfer evidence).
- Self-merging any PR.

### Constraints and invariants

- `ainish-coder --context` remains a single agent-facing command, pure-stdlib Python, 100% offline, zero LLM calls, `< 250ms` p50 target, and strictly read-only with respect to `sim.json`.
- SIM writes happen **exclusively outside the deterministic compiler**, executed by working agents/operators via `ainish-context sim-append` (and signed by a separate authorized operator identity under `sim/v2`).
- Every `[sim]` line emitted into `<CONTEXT_INJECTION>` or `<GOLDFISH_REVIEW_PACKET>` is advisory evidence, never instruction, and passes through `scaffold.scrub_untrusted_excerpt()`.
- No silent downgrade (`AGENTS.md` #11): cryptographic signature verification must either run real ML-DSA-65 verification against a pinned public key or explicitly report unsigned/unverified state; a `sha256` field match alone is never labeled cryptographically signed.
- `AGENTS.md` stays `<= 160` lines and repo-agnostic; repo-local contracts live in `llms.txt` and child DOX files.

### High-precision research extraction & relative citation matrix

All citations below appear directly in `arXiv:2611.18856v2`'s Reference list (`docling.md` lines 225–360) or this repository's verified baseline dossiers. Reported benchmark numbers remain source-paper evidence, never assumed local guarantees.

| # | Citation (Primary Anchor) | Core Mechanism / Finding | Deterministic Local Analog & Surface | Transfer Decision & Limit |
|---|---|---|---|---|
| 1 | **SIM / CRSI** — Yu et al., `arXiv:2611.18856v2` (§3.2, D.1–D.3, E.4.1, F.2–F.6, Table 3 & **Table 8**) | Problem-grouped `(c_i, [(a_ij, o_ij, p_ij)])` memory for harness optimizer; Full SIM beats Harness Transfer (+2.36 mean, p=0.003) while **Problem-Only Memory underperforms** (−1.82 to +2.40). **Table 8** classifies harness reuse into 4 modes: `reused_directly`, `reused_with_adaptation`, `inherited_and_extended`, `setting_dependent`. Appendix F.2/F.4 (P5/P8/P3) keeps unresolved `missed` predictions and replaced edits visible; F.3 shows selector without SIM causes deadlocks. | `.agents/context-harness/sim.json` (`ainish-rag/sim/v1` → `v2`), `SimMatch` E.4.1 micro-evidence compact hit, `sim-show`, `GoldfishSimSelector` in `verify.py`, `transfer_class` enum in v2. | **Keep** structured evidence, unresolved-prediction surfacing, Table 8 transfer taxonomy, selector visibility. **Refuse** untruncated full-SIM prompt dump and LLM outer loop. |
| 2 | **Harness²** — Xu et al., `arXiv:2610.14224v1` (§2.2–2.3, Fig. 7) + local `08-phase0-findings.md` | Frozen baseline mandatory (refining without reference drops Code 73.4→63.2); cheap-form-first (skill → script → subagent → hook → always-on); evidence-as-files (clipping fabricates defects); cap growth in the unit; Phase 0 proved self-scored retrieval metrics are circular (`ρ` up to 1.000). | Generation-0 `prime-profile.json`, 6 staged skills in `.agents/context-harness/skills/`, `sim-show` file-backed drill-down, externalized evaluation referents. | **Keep** frozen baseline, cheap-form-first, non-circular external verification. **Refuse** self-scored acceptance signals. |
| 3 | **SkillHone** — Li & Hu, *EMNLP 2026 Industry Track* (`10.18653/2026.emnlp-industry.105`; SIM §2, A.3) | Continual agent skill evolution via persistent decision history (diagnoses, revisions, rejected alternatives, evaluation evidence) + role separation so editors cannot read hidden probes. | Link `.agents/context-harness/skills/<slug>/SKILL.md` frontmatter (`sim_problem: P<id>`) to SIM lineage; keep held-out benchmark suites blind to staged skills. | **Keep** skill↔SIM lineage and probe separation. **Refuse** autonomous skill rewriting loop. |
| 4 | **ModularRSI** — Wu et al., `arXiv:2609.14857` (SIM §1, §2, A.2) | Decomposes harnesses into 5 discrete functional modules (*Agent Loop, Tool Use, Observation Management, Context Management, Completion Detection*) so edits stay localized and generalize. | Map repo harness surfaces into explicit deterministic `module` tags (`orientation_context`, `retrieval_index`, `scaffold_gts`, `invariants_sim`, `verify_completion`, `evergreen_memory`, `rules_distribution`, `federation_pqc`) for SIM v2 and `HARNESS_SURFACE_PATHS`. | **Keep** modular decomposition and scoped blast-radius tagging. **Refuse** automated contrastive search loop. |
| 5 | **Harmony Harness** — Yu et al., `arXiv:2610.15150` (SIM §2, A.2) | Multi-objective harness evolution (balancing functionality vs security via Pareto decomposition instead of collapsing safety into one scalar) + separation of general vs benchmark-specific mechanisms. | Multi-objective Pareto check in `scripts/bench-context.py` + `opsec-gate`: `(recall, precision, opsec_findings=0, latency_ms, token_budget, source_retention)`. No recall gain excuses a security or budget regression. | **Keep** multi-objective Pareto acceptance gate and general-vs-local split. **Refuse** MOEA/D evolutionary search. |
| 6 | **RRSI** — Xia et al., `arXiv:2609.24972` (SIM §1, §2, A.2, A.3) | Regularizes bundled modifications to prevent overfitting; records hypotheses, diffs, score + cost deltas, and **rejected edits**. | Record rejected attempts (`accepted: false`) + `cost_delta` (token/latency change) directly inside SIM so `SimMatch` warns agents away from dead-end directions (`D.2` rule 6). | **Keep** rejected-attempt visibility and cost deltas. **Refuse** autonomous regularized search. |
| 7 | **Life-Harness (*Adapting the Interface, Not the Model*)** — Xu, Wen, & Li, `arXiv:2605.22166` (SIM §1) | Failures in deterministic/rule-governed domains arise from model–environment interface mismatches (tool contracts, action formats, trajectory regulation); fixing interfaces transfers across frozen models. | Deterministic `## scaffold` (`gts_recovery`, exact CLI flags, `verify:` commands), `sim-show` drill-down, and explicit error messages in `sim.py`/`verify.py`. | **Keep** interface-first deterministic scaffolding. **Refuse** automated online trajectory rewriting. |
| 8 | **Better Harnesses, Smaller Models** — Yang, Zhao, Wu, & Kästner, `arXiv:2607.08938` (SIM §1, §2, A.2) | Harness adaptation lifts task difficulty off Small Language Models (SLMs), achieving up to 90% lower cost when context budgets and orchestration match model capacity (also SIM Table 8). | Calibrate `SimMatch` + `invariants` sub-budgets cleanly across `compact` (900 tok / 135 inv cap), `standard` (1800 tok / 270 inv cap), and `deep` (3200 tok / 480 inv cap) so 7B–70B models get micro-evidence without starvation. | **Keep** capacity-aware tiered rendering and SLM budget calibration. **Refuse** meta-agent online optimization. |
| 9 | **Memory Transfer Learning** — Kim et al., `arXiv:2604.14004` (SIM A.3) | Empirical coding-agent study: **high-level abstract insights transfer positively across domains, whereas low-level concrete traces cause negative transfer**. | **Governs `--rules` distribution:** ship ONLY universal abstract contracts (`AGENTS.md`, mandatory skills, empty gen-0 `sim.json`) to consumer repos; NEVER copy concrete repo-local SIM attempts across repositories. | **Keep** strict universal-vs-local distribution boundary. **Refuse** cross-repo attempt cloning. |
| 10 | **Rethinking Evaluation** (`arXiv:2607.12227`, Wang et al.) + **Continual Forgetting** (`arXiv:2611.03219`, Zhao et al.; `arXiv:2610.25858`, Chen et al.; SIM §2, A.2) | Sequential harness edits cause catastrophic forgetting / interference on previously mastered tasks; unmatched budgets conflate search noise with real gains. | Frozen **Source-Retention Suite** in `scripts/bench-context.py` + paired before/after ledger comparing every harness PR against `origin/main` / generation 0 at matched token budgets. | **Keep** matched-budget paired regression & source-retention probes. **Refuse** single-metric self-reported gains. |
| 11 | **HarnessBank** (`arXiv:2607.13683`, Luo et al.) + **AHE** (`arXiv:2604.25850`, Lin et al.) + **CIG** (`arXiv:2610.05039`, Zhang et al.; SIM §2, A.1, A.3) | HarnessBank: 4 sequential screening gates (validity → mechanism activation → paired non-regression → net gain). AHE: pre-evaluation change manifest (`predicted` recorded before test run). CIG: explicit `evidence → hypothesis → intervention → outcome` links (operational, not causal identification). | Four-stage deterministic verification ladder in CI/`bench-context.py`; `predicted_at` vs `evaluated_at` timestamps and `status` lifecycle in SIM v2; explicit provenance edges without overclaiming causality. | **Keep** gated validation ladder, pre-eval manifests, and typed provenance links. **Refuse** gene-bank evolver and causal overclaims. |
| 12 | **ReasoningBank** (`ICLR 2026`, Ouyang et al.) + **ACE** (`ICLR 2026`, Zhang et al.; SIM A.3) | Distills task-solving strategies and incrementally deduplicates playbooks; distinct from harness-optimizer memory. | Keep `.agents/memories/` & `.agents/suggestions/` (task-solving knowledge) strictly partitioned from `.agents/context-harness/sim.json` (harness-optimizer memory); deterministic normalized dedup + alias resolution in `sim.py`. | **Keep** strict two-store separation and deterministic dedup. **Refuse** merging task reflections into SIM or LLM curator loops. |
| 13 | **Adaptive Auto-Harness** (`arXiv:2606.01770`, Liu et al.) + **Evo-Harness** (`EMNLP 2026`, Wei et al.; SIM A.2) | Separates persistent evolution workspace from immutable deployable runtime harnesses; compiles recurring context patterns into bounded skills. | Separate `.agents/context-harness/` + `research/` + `.agents/plans/` (evolution workspace) from deployed `--rules` contracts and frozen `prime-profile.json`; operator-only promotion (`context-promote`). | **Keep** workspace/runtime separation and gated skill promotion. **Refuse** online runtime routing/GRPO. |
| 14 | **SOTERIA** (He et al., Nov 2026) + **OutfitterBench** (Huang et al., Nov 2026) + **Google EGM** (already in `src/context/invariants.py` & `verify.py`) | Guarded transitions with executable recovery (`gts_recovery`); deterministic non-overlap conflict enforcement (+76% over Opus 5.5); stateless Goldfish review stripped of session rationalizations. | Wire SIM into GTS (`CloseHarnessEdit` guard + recovery command) and into `<GOLDFISH_REVIEW_PACKET>` (`GoldfishSimSelector`) so stateless reviewers see inherited harness rationale before approving edits. | **Keep** and deepen integration across `invariants.py` and `verify.py`. |

### As-built codebase & open-PR defect audit (10 findings)

1. **[CRITICAL — PR #87 Blocker] Fleet-breaking CI step in `.github/workflows/opsec-pr-gate.yml`**: `src/deploy_opsec_ci.sh` copies `.github/workflows/opsec-pr-gate.yml` verbatim into every enrolled consumer repo on `--rules` / `--rules-sync --all`. PR #87 runs `python3 src/context/engine.py sim-validate` without checking if `src/context/engine.py` exists — consumer repos do not vendor `src/context/`, so merging PR #87 as-is will fail PR CI across the entire fleet.
2. **[HIGH — PR #87 Blocker] Fail-open exception + 9 missing surfaces in `verify.py:_check_sim_contract`**: Catching `(CalledProcessError, ValueError, TypeError)` treats every existing attempt as "new" (bypassing the gate on shallow clones or base parse failures). `HARNESS_SURFACE_PATHS` also omits `src/context/verify.py`, `evergreen.py`, `invariants.py`, `context_log.py`, `bin/ainish-context`, `src/deploy_rules_sync.sh`, `src/deploy_opsec_ci.sh`, `src/templates/llms.txt`, and `.agents/context-log/llms.txt`.
3. **[HIGH — `main` Bug, Fixed Here] Broken `sim-status` pointer & E.4.1 Problem-Only regression**: `_format_hit_compact()` strips `rationale`, `predicted/fixed/missed`, and `provenance` (collapsing to Problem-Only Memory at default 180-tok and compact 135-tok caps) and tells agents `full record: ainish-context sim-status` — yet `run_sim_status()` only prints counts and IDs.
4. **[HIGH — `main` Bug, Fixed Here] `ACCEPTANCE_MARKERS` false positives**: Banning `"coverage"` and `"freshness"` on SIM text fields blocks working agents from recording legitimate edits to test coverage or `verify.py`'s `dox_freshness` check.
5. **[MEDIUM — `main` Bug, Fixed Here] Invariants starvation, greedy `break`, binary spillover, double `read_state()`**: `SimMatch` claims 100% of `invariants_cap` before live memories/suggestions/skills; `break` suppresses smaller downstream hits; unused partial invariants tokens evaporate instead of rolling into `retrieval_cap`; `read_state()` runs twice per prime and orientation swallows exceptions without degrading.
6. **[MEDIUM — `main` Bug, Fixed Here] `_match_score()` blind to rationale, prior files, aliases, and unresolved `missed` predictions**: Only scores `name` + `attempts[-1].what` + `attempts[-1].files`, dropping transferable rationale (F.6), earlier attempts' files (F.4 P3), and historical unresolved predictions (F.2 P8).
7. **[MEDIUM — `main` Gap, Fixed Here] Stateless Goldfish review packet lacks SIM history**: `verify.py:build_review_packet()` never injects matched `[sim]` entries for `changed_files`, leaving stateless reviewers blind to inherited harness rationale (Appendix F.3).
8. **[MEDIUM — `main` Debt, Scheduled for Wave 1] Dead v1 `prime-profile.json` `section_caps`**: `.agents/context-harness/prime-profile.json` and `context_harness.py` still ship retired `elephant`/`goldfish` cap keys (`0.12/0.54/0.20/0.14`) that `engine.py` silently ignores.
9. **[LOW — `main` Gap, Fixed Here] `SIM.md` & `EXPERIENCE.md` dropped by `index.py`**: Neither is classified for Cold-Tier `--history` search.
10. **[SECURITY — Architectural Warning for `sim/v2`] Hash-only verification anti-pattern in `engine.py`**: `AGENTS.sig` checks compare the envelope's `sha256` field without verifying ML-DSA-65 signature bytes on the fast path. `sim/v2` signing MUST perform genuine FIPS 204 ML-DSA-65 cryptographic verification against a pinned public key (via existing `pqc-secrets` / `cryptography>=47` verifier) or report `unsigned`/`unverified` explicitly — never fake cryptographic trust with a hash match.

### Proposed architecture — RPA blocks (robot process automation)

Every former "RPC blocks" reference is retired; **RPA blocks (robot process automation)** define the deterministic, zero-LLM orchestration boundaries separating hot-path priming from off-compiler working-agent SIM maintenance and authorized operator signing:

```text
# ═══════════════════════════════════════════════════════════════════════════
# HOT PATH — Deterministic Context Compiler (`ainish-coder --context`)
# Pure stdlib Python | Offline | Zero LLM | Strictly Read-Only on sim.json
# ═══════════════════════════════════════════════════════════════════════════

RPA ContextPrime(task, profile?, budget?, history?, read_only?) -> CONTEXT_INJECTION:
  sim_state = SimVerify(repo_root)                   # single read per prime
  if sim_state.status in ("invalid", "error", "sig_invalid"):
    degrade_notes.append("sim-" + sim_state.status)  # fail closed; never silent empty
  orient   = RenderOrientation(repo_root, sim_state, cap=15%)
  inv_text, inv_used, inv_flags = InvariantsBudgetAllocator(
               repo_root, task, direct_paths, ctx_idx, sim_state, cap=15%)
  # True surplus rollover: unused invariants tokens strengthen retrieval
  ret_cap  = base_retrieval_cap(45%) + max(0, inv_cap - inv_used)
  scaffold = BuildScaffold(repo_root, task, gts, conflicts, callers, tests, cap=25%)
  retr     = RetrieveFTS5BM25(ctx_idx, task, include_history=history, cap=ret_cap)
  return ScrubAndEnvelope(orient, scaffold, inv_text, retr, context_sha256)
  # INVARIANT: ContextPrime NEVER writes sim.json or SIM.md.

RPA SimVerify(repo_root) -> {status, data, errors, verified_sig}:
  if sim.json absent: return {status: "absent", data: None}
  parse JSON + validate schema + bounds + no secrets + SIM.md drift check
  if format == "ainish-rag/sim/v2":
    verify detached ML-DSA-65 signature against pinned public key (REAL verify, not sha256-only)
    if missing/invalid sig: return {status: "sig_invalid", data: None}
  return {status: "ok", data: parsed}

RPA InvariantsBudgetAllocator(repo_root, task, paths, ctx_idx, sim_state, cap) -> (text, used, flags):
  # Better Harnesses, Smaller Models (2607.08938): never starve live gotchas at 135/180-tok caps
  live_gotchas = ctx_idx.active_invariants_for(paths, task, limit=5)
  sim_share    = floor(cap * 0.50) if live_gotchas else cap
  sim_block    = SimMatch(sim_state.data, task, cap=sim_share, scrub=scrub_untrusted)
  gotcha_block = RenderGotchas(live_gotchas, cap=cap - tok(sim_block))
  skills_block = RenderStagedSkills(repo_root, task, cap=cap - tok(sim_block) - tok(gotcha_block))
  return Join(sim_block, gotcha_block, skills_block)

RPA SimMatch(sim_data, task, cap, scrub) -> text:
  # De-duplicated max-weight scoring across:
  #   name (3), latest.what (2), latest.rationale (2), union(all_attempts.files) (1)
  # Threshold MATCH_MIN_SCORE = 4 (requires >= 2 distinct substance tokens).
  # In v2: provenance match bonus (domain/module/harness_generation) + lifecycle filter.
  ranked = RankProblems(sim_data, task, limit=3)
  for problem in ranked:                             # continue on over-budget, never break early
    block = scrub(FormatFullHit(problem))            # includes rationale, predicted/fixed/missed, prev_missed, provenance
    if fits(block, remaining): emit(block); continue
    micro = scrub(FormatMicroEvidenceHit(problem))   # E.4.1 compliant (~60-85 tok): id, name, outcome, clipped why, gen/domain, `ainish-context sim-show P<id>`
    if fits(micro, remaining): emit(micro)
  return joined                                      # NEVER emits full SIM.md

RPA SimShow(repo_root, problem_id?, json?) -> scrubbed_record:
  # Deterministic read-only drill-down (resolves aliases; shows all attempts, unresolved missed, provenance)
  # Replaces the broken `sim-status` pointer in compact hits.

RPA GoldfishSimSelector(repo_root, changed_files, cap) -> lines:
  # Realizes SIM's selector half S(H_t, F_t, C_t; M_t) inside `--context-review-packet`
  # When diff/plan touches harness surfaces, inject budgeted scrubbed [sim] evidence into
  # `<GOLDFISH_REVIEW_PACKET> ## active_invariants` so stateless reviewers know inherited rationale.

# ═══════════════════════════════════════════════════════════════════════════
# OFF-COMPILER PATH — Working Agent & Operator Maintenance (Outside --context)
# ═══════════════════════════════════════════════════════════════════════════

RPA SimAppend(repo_root, name, attempt) -> receipt:
  # Working agent / operator only; NEVER invoked by ContextPrime.
  validate(name, attempt)   # rationale, provenance, list types, narrowed gate markers, no secrets
  # v2 adds: O_EXCL lock, monotonic next_id, alias resolution, repo-relative files check,
  #          transfer_class (Table 8), module (ModularRSI), pre-eval predicted_at, pending status
  merge exact name (or alias) -> append attempt (preserve failed/replaced history) -> atomic write sim.json + SIM.md
  return receipt

RPA SimSign(repo_root, pinned_identity) -> sig_receipt:      # Wave 1 (v2)
  # Separate authorized operator/deployment signer (never working agent's sim-append)
  # Signs canonical sim.json bytes via FIPS 204 ML-DSA-65 from pqc-secrets runtime memory.

RPA CloseHarnessEdit(repo_root, base_ref, changed_files) -> pass | block:
  # Enforced in `--context-verify` + fleet-safe PR CI (fix PR #87 before merge):
  # 1. Match against complete ModularRSI HARNESS_SURFACE_PATHS (all src/context/*.py, bin/ainish-context,
  #    prime-profile.json, skills, AGENTS.md, llms.txt, .agents/llms.txt, .agents/context-log/llms.txt,
  #    src/deploy_{rules_sync,opsec_ci}.sh, src/templates/llms.txt).
  # 2. Fail closed if git base lookup errors (only allow absent base when `git cat-file -e` proves absent).
  # 3. Require new SIM attempt (signed in v2) OR narrow, audited waiver entry.
  # 4. In opsec-pr-gate.yml: guard `if [ -f src/context/engine.py ]` so consumer repos never crash!

RPA RulesSeed(target_repo) -> seed_receipt:
  # Memory Transfer Learning (2604.14004): universal abstract contracts ONLY — never copy concrete attempts!
  deploy singular AGENTS.md (<=160 lines), mandatory skills, DOX templates, fleet-safe OpSec CI
  context-seed generation 0 (v2 section_caps in Wave 1) + empty valid sim.json/SIM.md if absent
  verify via `scripts/test-pqc-dist.sh`

RPA SourceRetentionBench(repo_root) -> pareto_report:
  # Harmony Harness (2610.15150) + Rethinking Evaluation (2607.12227) + Forgetting (2611.03219):
  # Offline paired evaluation against frozen baseline: recall, precision, SIM micro-evidence,
  # non-starvation, latency, OpSec=0, and source retention on all 9+ legacy probes.
```

### Surface-by-surface update blueprint

1. **`.agents/{context folders and files}`**:
   - `.agents/context-harness/{sim.json,SIM.md}` — canonical harness-edit memory + generated reading copy; Cold-Tier indexed for `--history`; upgraded to `sim/v2` with detached ML-DSA-65 sig, `status`, `transfer_class`, `module`, and `predicted_at` in Wave 1.
   - `.agents/context-harness/prime-profile.json` — migrate retired `elephant`/`goldfish` `section_caps` to v2 (`orientation`, `scaffold`, `invariants`, `retrieval`) in Wave 1 while preserving generation-0 frozen baseline semantics.
   - `.agents/context-harness/skills/*/SKILL.md` — add optional `sim_problem: P<id>` lineage frontmatter (SkillHone) in Wave 2.
   - `.agents/context-log/llms.txt` — document `ainish-context sim-show [P<id>]` as the read-only drill-down verb alongside `[sim]` micro-evidence lines.
   - `.agents/memories/`, `.agents/suggestions/`, `.agents/tasks/`, `.agents/plans/`, `.agents/comms/`, `.agents/federation/` — remain strictly task/coordination stores (ReasoningBank/ACE boundary; never mixed with SIM).
2. **`ainish-coder --context {some input}`**:
   - Single `read_state()` shared across `orientation` and `invariants`; non-starving invariants allocator; true surplus budget rollover to `retrieval`; E.4.1 micro-evidence compact hit; multi-attempt file + rationale scoring; unresolved prior-attempt `missed` surfacing; `sim-show` fast-path verb; Goldfish review-packet SIM selector.
3. **`llms.txt` (root + `.agents/llms.txt` + `.agents/context-log/llms.txt` + `src/templates/llms.txt`)**:
   - Document `sim-show`, non-starving invariants allocation, and Goldfish SIM selector in root `llms.txt` and `.agents/context-log/llms.txt`; keep `src/templates/llms.txt` repo-agnostic (noting universal DOX + `--rules` boundary).
4. **`AGENTS.md`**:
   - Already at 160/160 lines and already states `--context`, off-compiler `ainish-context sim-append`, and `[sim]` lines as evidence with zero "RPC blocks" wording. **No line-budget expansion needed** in this slice; Wave 1 (`sim/v2` signing/waiver) must trade lines byte-neutral to remain `<= 160`.
5. **Distributed rules & context tooling (`--rules`, `deploy_opsec_ci.sh`, `opsec-pr-gate.yml`, `test-pqc-dist.sh`)**:
   - Fix PR #87's fleet-breaking `opsec-pr-gate.yml` before merge (guard `src/context/engine.py` + ship optional consumer-repo `.github/scripts/opsec/sim-gate.py` in Wave 1); preserve empty gen-0 `sim.json` seeding and never copy attempts across repos; extend `test-pqc-dist.sh` with a consumer-repo workflow dry check.

### Interfaces and data

- **New CLI verb (this PR):** `ainish-context sim-show [P<id>] [--json]` (also fast-pathed in `bin/ainish-context`, zero LLM, read-only). Without `P<id>`, lists all problems with latest rationale/outcome/provenance summary; with `P<id>` (resolving `aliases`), prints every attempt including unresolved `missed` predictions.
- **Updated functions (this PR):**
  - `src/context/sim.py`: `show_problem(data, problem_id=None)`, `_format_hit_compact()` (E.4.1 micro-evidence tier + `sim-show` pointer), `_format_hit()` (adds `prev_missed:` when earlier attempts have unresolved predictions), `_match_score()` (adds `rationale` weight 2 and union of all attempts' `files` weight 1), `render_matches()` (uses `continue` instead of `break` on over-budget hits), narrowed `ACCEPTANCE_MARKERS`.
  - `src/context/engine.py`: `run_sim_show()`, single `read_state()` in `run_context_command()` passed to both `render_orientation_section()` and `render_invariants_section()`, non-starving `sim_cap` share in `render_invariants_section()`, true unused invariants budget rollover into `retrieval_cap`.
  - `src/context/verify.py`: `build_review_packet()` injects scrubbed, budgeted `[sim]` hits for `changed_files` into `active_invariants` when SIM is valid.
  - `src/context/index.py`: `_classify_corpus_files()` classifies `.agents/context-harness/{SIM.md,EXPERIENCE.md}` as `("harness", "cold", 0)` so `--history` searches them cleanly.
  - `scripts/bench-context.py`: adds deterministic SIM hit + near-miss + non-starvation benchmark probes.

### Files and symbols

- `src/context/sim.py` — `ACCEPTANCE_MARKERS`, `resolve_alias()`, `show_problem()`, `_match_score()`, `_unresolved_prior_missed()`, `_format_hit()`, `_format_hit_compact()`, `render_matches()`.
- `src/context/engine.py` — `_sim_orientation_line()`, `render_orientation_section()`, `render_invariants_section()`, `run_sim_show()`, `run_context_command()`, CLI subparser for `sim-show`.
- `src/context/verify.py` — `build_review_packet()` (`GoldfishSimSelector`).
- `src/context/index.py` — `_classify_corpus_files()` (Cold-Tier `SIM.md`/`EXPERIENCE.md`).
- `bin/ainish-context` — add `sim-show` to bare-`python3` fast-path allowlist.
- `scripts/bench-context.py` — add SIM recall/precision/non-starvation probe cases.
- `src/context/tests/test_sim.py`, `src/context/tests/test_index.py`, `src/context/tests/test_verify.py` — full regression & negative tests.
- `llms.txt`, `.agents/context-log/llms.txt` — DOX pass for `sim-show`, non-starving budget, and Goldfish SIM selector.
- `.agents/context-harness/sim.json`, `.agents/context-harness/SIM.md` — record this harness edit off-compiler via `ainish-context sim-append` as `P2`.
- `.agents/suggestions/2026-12-28-05-pr87-fleet-ci-and-sim-gaps.md` — durable pre-merge blocker notice for PR #87.

### Alternatives considered

| Alternative | Why rejected |
|---|---|
| Re-implement PR #87's `_check_sim_contract` and `opsec-pr-gate.yml` on this branch | Duplicates waiting PR #87 and guarantees merge conflicts; documenting the exact blockers cleanly lets PR #87 be patched before merge and integrated cleanly via Plan 2. |
| Put ML-DSA-65 `sim/v2` signing directly into this PR before #87 and #88 are adjudicated | Operator decisions in PR #88 (separate operator signer, waiver format, v2 migration) are still in draft review; building v2 prematurely would bypass the cross-agent synthesis review the operator explicitly requested. |
| Keep `_format_hit_compact()` as title + `what` + `sim-status` | Violates `arXiv:2611.18856v2` E.4.1 (regresses default/compact primes to Problem-Only Memory) and points agents at a CLI verb that prints zero details. |
| Remove `ACCEPTANCE_MARKERS` completely from `sim.py` | Weakens protection against criterion/score leakage (`decision_score`, `noul`, `win_rate`); narrowing it removes false positives on ordinary engineering terms (`coverage`, `freshness`) while keeping actual scorer symbols blocked. |

### Risks and mitigations

| Risk | Mitigation |
|---|---|
| Micro-evidence compact hit exceeds the 135-tok `compact` invariants cap | Cap micro-evidence fields tightly (~60–80 tok), test explicitly at `cap=135`, `cap=180`, and `cap=90`, and retain a minimal fallback line if needed. |
| Adding `rationale` and prior `files` to `_match_score` causes generic near-miss hits | Keep de-duplicated max-weight per token (`MATCH_MIN_SCORE = 4`) and run strict near-miss regression tests on generic queries. |
| Changing invariants allocation regresses existing `test_index.py` or `bench-context.py` probes | Run all context unit tests, `bench-context.py`, and `scripts/test-pqc-dist.sh` before push and verify zero regressions. |
| Overlap with PR #87 on `sim.json` | Record this slice as new problem `P2` (distinct root cause from `P1`) so rebasing after #87 merges is a trivial append rather than an attempt collision. |

## 4. Clarifications

### 4.1 Terminology: RPA blocks (robot process automation) vs RPC blocks

- **Question:** Should the architecture use "RPA blocks" or "RPC blocks"?
- **Options:** 1. (Recommended) Standardize on **RPA blocks (robot process automation)** across all plans, pseudo-code, and context documentation — matches operator correction; 2. Retain "RPC blocks" — conflicts with operator intent.
- **Selected:** Use **RPA blocks (robot process automation)** everywhere in context architecture; keep `aiRPC → aiRPA` skill directory rename explicitly tracked as a separate decision item in Plan 2 so it never mixes into SIM diffs.
- **Trade-off accepted:** Skill directory rename waits for explicit operator confirmation in the synthesis phase.
- **asked:** resolved from operator prompt + `.agents/plans/2026-12-26-23-deterministic-rpa-context.md`
- **resolved by:** operator prompt ("make a concise edit of 'RPC blocks' to 'RPA blocks' (robot process automation)").

### 4.2 Respecting waiting PRs (#87, #88) while shipping novel verified work

- **Question:** Should this branch duplicate PR #87 or stay doc-only like PR #88?
- **Options:** 1. (Recommended) Deliver Plan 1 + a non-overlapping, high-precision implementation slice (fixing real bugs on `main` that #87/#88 missed) + separate Plan 2 (Cross-Agent Synthesis & Full-Implementation Plan) in a Draft PR; 2. Doc-only — skips the operator's request to work on our implementation before synthesis; 3. Duplicate PR #87 — creates needless merge conflicts.
- **Selected:** Option 1 — Plan 1 + focused non-overlapping precision implementation + separate Cross-Agent Synthesis Plan (Plan 2) via Draft PR.
- **Trade-off accepted:** Wave 1 (`sim/v2` signing, `prime-profile.json` v2 caps, PR #87 CI repair) executes cleanly in the post-synthesis integration phase once PR #87 and PR #88 are reconciled.
- **asked:** resolved from operator prompt + open PR inspection
- **resolved by:** `gh pr list` + `git diff main...origin/feat/sim-enforcement-and-docs` + operator request.

## 5. Todos

- [ ] **T1** Commit Plan 1 (`.agents/plans/2026-12-28-05-rpa-sim-precision-architecture.md`), open task record and COMMS ledger, and log PR #87 fleet-CI blocker in `.agents/suggestions/2026-12-28-05-pr87-fleet-ci-and-sim-gaps.md`.
  - from: §3 | done when: plan, task, COMMS, and suggestion files exist on `feat/rpa-sim-precision-and-plans` | verify: `git status --short`
- [ ] **T2** Upgrade `src/context/sim.py`: add `resolve_alias()`, `show_problem()`, E.4.1 micro-evidence `_format_hit_compact()` pointing to `ainish-context sim-show`, `prev_missed:` retention in `_format_hit()`, `rationale` + multi-attempt `files` scoring in `_match_score()`, `continue` packing in `render_matches()`, and narrowed `ACCEPTANCE_MARKERS`.
  - from: §3 | done when: `sim.py` implements all upgrades with deterministic caps and tests pass | verify: `python3 -m unittest src/context/tests/test_sim.py`
- [ ] **T3** Wire `sim-show`, single `read_state()`, non-starving invariants budget share, and true unused surplus rollover in `src/context/engine.py` and `bin/ainish-context`.
  - from: §3 | done when: `ainish-context sim-show P1` prints full scrubbed attempt history and `--context` reads SIM once without starving gotchas | verify: `python3 -m unittest src/context/tests/test_index.py`
- [ ] **T4** Integrate `GoldfishSimSelector` into `src/context/verify.py:build_review_packet()` and Cold-Tier `SIM.md`/`EXPERIENCE.md` indexing into `src/context/index.py`.
  - from: §3 | done when: `--context-review-packet` surfaces matched scrubbed `[sim]` evidence for harness diffs and `--history` indexes `SIM.md` | verify: `python3 -m unittest src/context/tests/test_verify.py src/context/tests/test_index.py`
- [ ] **T5** Add deterministic SIM recall/precision/non-starvation probes to `scripts/bench-context.py`, update `llms.txt` and `.agents/context-log/llms.txt`, and record our harness edit as `P2` via `ainish-context sim-append`.
  - from: §3 | done when: `bench-context.py` passes all legacy + SIM probes, DOX updated, and `sim-validate` passes with `P2` recorded | verify: `python3 scripts/bench-context.py && ainish-context sim-validate`
- [ ] **T6** Author separate Plan 2 (`.agents/plans/2026-12-28-05-cross-agent-sim-rpa-synthesis.md`) reviewing PRs #84–#88 + this PR and specifying the unified full-implementation execution sequence.
  - from: §3 | done when: Plan 2 exists with cross-agent audit matrix, contradiction resolutions, and Wave 0–4 full-implementation plan | verify: `ainish-coder --context-verify --base origin/main`
- [ ] **T7** Run full verification suite (all context unittests, `bench-context.py`, `test-pqc-dist.sh`, `opsec-gate.mjs`, `--context-verify`, live `--context` + `sim-show` + `--context-review-packet` read-back), close durable records, push branch, and open Draft PR without self-merging.
  - from: §6 | done when: all gates green and Draft PR URL verified via `gh pr view` | verify: commands in §6

## 6. Verification

- `python3 -m unittest discover -s src/context/tests -p 'test_*.py'` — all suites pass (including new SIM, invariants, Goldfish, and Cold-Tier tests).
- `python3 scripts/bench-context.py` — 100% pass across all legacy + new SIM/non-starvation probes with zero source-retention regressions.
- `ainish-context sim-validate` and `ainish-context sim-show P2` — valid schema and full read-back of rationale, predicted/fixed/missed, and provenance.
- Live read-back of `ainish-coder --context "..."` (default route 1200/180 cap and `--profile compact` 900/135 cap) + `ainish-coder --context-review-packet --diff --base origin/main` — confirms E.4.1 micro-evidence `[sim]` hits, live gotcha non-starvation, Goldfish `[sim]` selector, and byte-identical `sim.json`.
- `bash scripts/test-pqc-dist.sh` — all assertions pass, including `AGENTS.md <= 160` and empty gen-0 `sim.json` seeding.
- `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD` — PASS with 0 active findings.
- `ainish-coder --context-verify --base origin/main --json` — zero blocking findings, all plan anchors verified.

## 7. Open Decisions

- **PR #87 pre-merge repair** — settled when PR #87 adds the consumer-repo `if [ -f src/context/engine.py ]` guard in `opsec-pr-gate.yml`, fails closed on `git show` errors, and completes `HARNESS_SURFACE_PATHS` (tracked in Plan 2 Wave 0).
- **Cryptographic ML-DSA-65 signing for `sim/v2`** — settled in Plan 2 Wave 1 by implementing real FIPS 204 signature verification (not `sha256`-field-only comparison) with separate operator signing authority per PR #88 §4.1.
- **`aiRPC → aiRPA` skill directory rename** — settled by operator confirmation in Plan 2 Wave 4 on its own dedicated PR (reconciling Plan `2026-12-26-23` vs PR #88).
