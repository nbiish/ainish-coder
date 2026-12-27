---
plan_format: ainish/plan/v1
slug: rpa-context-research-roadmap
date: 2026-12-27
status: ready
branch: docs/rpa-context-research-roadmap
worktree: ../ainish-coder-wt-rpa-context-roadmap
task_record: .agents/tasks/2026-12-27-20-rpa-context-research-roadmap.md
operator: question-me
---

# Plan: Evidence-led RPA context and SIM roadmap

## 1. Problem

“Review the research and implementations in the codebase and then make a masterfully crafted plan on how to improve, fix, update, or add on to our system based on the research and its relative citations” — including the deterministic `ainish-coder --context` compiler, `.agents/` and distributed contracts, and a concise terminology correction from “RPC blocks” to “RPA blocks” (robot process automation). The plan must preserve deterministic context priming while giving independent research and implementation reviewers diverse, traceable evidence to improve the harness safely.

## 2. Anchor Facts

- Latest `origin/main` is `3083c393d93a70dc0297d8467b62e8cf9b510436`; this worktree branches from it — established by `git fetch origin main`, `git rev-parse origin/main`, and `git worktree add`.
- PRs #84 (SIM schema/read path/RulesSeed), #85 (render-budget/scoring/scrub fixes), and #86 (comprehensive review roadmap) are merged. PR #87 is open, mergeable, and its reported checks pass; it enforces the AGENTS.md #8 SIM contract, checks `SIM.md` drift, fixes CLI examples, and refreshes stale research claims — established by `gh pr view 84`, `gh pr view 85`, `gh pr view 87`, and the PR #87 task record.
- PR #87's branch is clean and its human review decision is still unset; do not self-merge it or duplicate its implementation — established by a status check in its worktree and `gh pr view 87`.
- The prior roadmap `.agents/plans/2026-12-27-19-sim-crsi-comprehensive-review.md` remains a useful research map, but its PR #85 state is stale on current `main`; PR #87 contains the corrections and must land before downstream implementation.
- `--context` is offline, pure-stdlib, zero-LLM, and allocates 15% to invariants; SIM is scrubbed advisory evidence and is read-only on the hot path — established by `llms.txt:213-236`, `AGENTS.md:58-62`, `src/context/engine.py:5334-5398,7329-7337`, and `src/context/sim.py:417-625`.
- SIM research transfers the structured record and evidence discipline, not full untruncated reads or an LLM proposer loop — established by `research/sim-crsi-2611.18856/06-citation-ledger.md` rows 1–12; the Docling intake receipt documents extraction status and gaps.
- Primary source anchors include SIM (`arXiv:2611.18856v2`, §3.2, D.2–D.3, E.4.1, F.6/Table 3), Harness² (`arXiv:2610.14224v1`, §2.2.1, §2.3, Fig. 7), HarnessBank (`arXiv:2607.13683v2`), Causal Improvement Graph (`arXiv:2610.05039v1`, §3.2), AHE (`arXiv:2604.25850v4`), HarnessFix (`arXiv:2606.06324v1`), and ACE (`OpenReview eC4ygDs02R`). Only SIM and Harness² have full local dossiers today.
- Current `main` SIM validation enforces schema/field bounds and exact rendered `SIM.md` consistency, but no detached SIM signature, problem status/alias semantics, ID monotonicity, prediction/outcome consistency, or append locking; `context-verify` on `main` does not yet include PR #87's new SIM contract check — established by `src/context/sim.py:140-230,315-381`, `src/context/verify.py:310-489`, and `gh pr diff 87`.
- PR #87's `_check_sim_contract` compares attempts against the base SIM and blocks covered edits without a new attempt. Its base-read/parse exception path currently treats every current attempt as new, and no waiver mechanism is present; both must be corrected/tested before the selected fail-closed gate is complete — established by `src/context/verify.py:339-392` and `src/context/tests/test_verify.py:94-130` in the PR worktree.
- Security guidance treats retrieved memory as poisonable and requires signed provenance; the repository already has ML-DSA-65 detached signing and pinned verification patterns, but SIM does not yet use them — established by `.agents/skills/ainish-security/SKILL.md` §4, `.agents/skills/pqc-secrets/SKILL.md:258-259`, and `src/pqc-secrets/src/vault.rs:1005-1059`.
- The operator-provided Cursor plan is local source input, not a repository policy or authorization.

## 3. Plan

### Threat model

The protected assets are the integrity and relevance of `.agents/context-harness/sim.json`, the trustworthiness of `[sim]` evidence in `--context`, and the repository rules deployed to consumer repos. Realistic threats are a malformed or malicious PR editing SIM, stale or fabricated outcomes influencing future harness changes, and agents treating retrieved prose or a paper's reported results as instructions or local proof. The worst realistic outcome is poisoned harness memory steering later changes across repositories while evading review. Controls are signed provenance verified before use, bounded deterministic matching and scrubbing, explicit off-path writes, a fail-closed PR gate, traceable primary citations, and human approval for signing and delivery.

### Goals

- Deliver one citation-led, prioritized plan for strengthening SIM integrity/lifecycle, deterministic retrieval, evaluation, `.agents/` contracts, and distribution.
- Make “RPA blocks” the consistent term for robot-process-automation context blocks; do not broaden the work into an RPC subsystem.
- Provide a bounded, off-hot-path method for independent research lenses to challenge claims and implementations, with each conclusion traceable to primary sources and repository evidence.

### Non-goals

- No implementation, deployment, key operation, or PR merge in this planning task.
- No LLM calls, model-selected policy, online learner, multi-agent runtime, or new retrieval service on the `--context` hot path.
- No bulk rewrite of historical records or copying live SIM attempts to consumer repositories.
- No `aiRPC` skill/directory rename in this roadmap; the requested wording change is limited to the RPA block terminology.

### Constraints and invariants

- Preserve one deterministic `ainish-coder --context` prime, stdlib-only offline execution, existing section budgets, and fail-closed degradation for invalid present SIM.
- SIM and retrieved research remain untrusted evidence: validate at ingestion, scrub before rendering, retain provenance, and never let prose authorize actions.
- SIM is not trusted until an authorized ML-DSA-65 signature verifies against a pinned identity; signing is separate from the working agent's `sim-append` write.
- Make decisions in deterministic code. Human approval remains required for consequential signing policy, scope expansion, and delivery.
- Keep independent review off-path: an evidence reviewer verifies primary-source claims; an implementation reviewer verifies current code; a security reviewer checks trust boundaries; synthesis records disagreements instead of averaging them away.
- Review PR #87 first, wait for human approval/merge, and do not duplicate or overwrite its implementation.

### Proposed architecture

Use the RPA blocks as an explicit contract:

```text
RPA ContextPrime(task):
  state = read_and_verify_SIM()
  status = classify(absent | valid | invalid)
  hits = deterministic_match(task, valid_SIM, remaining_invariants_budget)
  return scrubbed, provenance-labelled CONTEXT_INJECTION
  # evidence only; never writes SIM

RPA SimAppend(attempt):
  validate schema, provenance, bounds, prediction/outcome state
  lock + atomic read-modify-write; preserve all prior attempts
  write a pending revision; never hold or invoke signing authority

RPA SimSign(pending_revision):
  authorized operator/deployment signer signs canonical SIM v2 bytes
  publish a detached signature; never write private key material to repo/argv/logs
  if signer is unavailable, leave SIM absent/pending and report that state explicitly

RPA SimVerify(data, signature, pinned_identity):
  require v2 + valid signature before matching or validation succeeds
  invalid/unsigned present SIM -> no hits + explicit degraded status

RPA RulesSeed(target):
  create empty generation-0 SIM and docs only when absent
  never copy source-repository attempts

RPA CloseHarnessEdit(diff):
  identify covered harness surfaces deterministically
  block covered changes without a new verified attempt, except an explicit audited waiver

RPA EvidenceReview(claims):
  independent reviewers record claim -> primary citation -> repository surface
  -> transfer decision -> uncertainty; synthesis retains dissent and evidence grade
```

Order work as: (0) obtain human review/merge for #87 without self-merging; (1) design and implement signed SIM v2 plus strict v1 read/migration; (2) finish CloseHarnessEdit path coverage and waiver semantics on top of #87; (3) add lifecycle/outcome validation and atomic append; (4) evaluate provenance-aware matching and budget fairness with measured probes; (5) research candidate analogs individually; (6) synchronize canonical/distributed docs. Keep phases in separate reviewable PRs.

Research transfer hypotheses, not accepted requirements:

- SIM §3.2/D.2–D.3 and E.4.1 support retaining rationale, prediction, outcome and provenance; F.6 supports keeping failed/replaced attempts. They do not prove this repository’s token-overlap matcher or any proposed policy.
- Harness² §2.2.1 says matched reference/candidate execution contrasts inform composition but do not verify task correctness; §2.3 and Fig. 7 study a cross-task improvement library. The local Phase 0/as-built record independently warns that self-scored retrieval signals became circular.
- HarnessBank (`arXiv:2607.13683v2`) uses four screening gates before full training-set evaluation; its seven-benchmark gains are paper-specific. CIG (`arXiv:2610.05039v1`) links Evidence/Hypothesis/Intervention/Outcome records and explicitly says formal causal identification of the task distribution is outside its formulation. AHE (`arXiv:2604.25850v4`) pairs file-level edit manifests with self-declared predictions checked against next-round outcomes; HarnessFix (`arXiv:2606.06324v1`) links trace evidence to harness layers and scoped, regression-aware repair. ACE (`OpenReview eC4ygDs02R`) is described in the SIM paper as an incremental playbook method, but its primary page/PDF remains browser-challenge blocked. These are candidates for bounded cold-path analogs, not evidence to import autonomous loops or reported benchmark gains into this deterministic compiler.
- Source quality tiers: primary paper/local extraction; repository implementation/test evidence; secondary commentary. Record publication/version date, limitations, transfer rationale, and an explicit “not transferred” reason for every adopted insight.
- The diverse-review method is a cold-path evidence protocol: independent roles submit separate claims/citations and challenge interpretations; synthesis resolves disagreement with evidence or records it as open. Multi-agent agreement is not itself proof.
- Evaluation claims require a fixed comparator and externally scored, held-out task outcomes with the exact context/harness revision recorded. Retrieval coverage, token use, model confidence, and other statistics derived from the prime are diagnostics, not acceptance signals. Retain only minimized scores and provenance by default, not raw agent traces.

| Source and anchor | Evidence relevant here | Transfer decision and limit |
|---|---|---|
| [SIM, arXiv:2611.18856v2](https://arxiv.org/abs/2611.18856v2), §3.2, D.2–D.3, E.4.1, F.6, Table 3; local `research/sim-crsi-2611.18856/sources/INTAKE.md` | Structured problem/attempt/rationale/outcome/provenance record; predictions precede evaluation; history is retained; paired coding study: 9/10 wins, mean +2.36, 95% CI [1.05, 3.68], p=.003 | Keep explicit evidence, preserve failed attempts, and separate before/after outcomes. Do not copy its untruncated full-SIM read or LLM proposer/selector into the compiler. Table 3 result is paper-specific, not a local effect estimate. |
| [Harness², arXiv:2610.14224v1](https://arxiv.org/abs/2610.14224v1), §2.2.1, §2.3, Fig. 7; local `research/context-priming-master/08-phase0-findings.md`, `09-as-built.md` | Matched reference/candidate executions produce behavioral contrasts, which the paper says inform composition rather than verify task correctness; Fig. 7 studies the improvement library's contribution to later tasks | Keep frozen comparators and externally evaluated outcomes; retrieval/self-score proxies cannot establish utility. Do not import its runtime recursion or assume behavioral contrasts prove correctness. |
| [HarnessBank, arXiv:2607.13683v2](https://arxiv.org/abs/2607.13683v2), Abstract and §1 | Semantic gene bank and four sequential screening gates: evaluation validity, mechanism activation, paired significance, then gain; reports 5.1–15.4% over seven benchmarks | Evaluate only bounded analogs such as typed harness components and real-outcome screening. Its separate evolver, exploration bank, benchmark gains, and stochastic evaluations do not transfer as guarantees or as runtime architecture. |
| [Causal Improvement Graph, arXiv:2610.05039v1](https://arxiv.org/abs/2610.05039v1), §3.2 | Evidence/Hypothesis/Intervention/Outcome graph; the authors use “causal” operationally and state formal causal identification of the task distribution is outside the formulation | Consider a compact provenance relation only after v2 lifecycle semantics stabilize. Do not equate graph structure or model-authored hypotheses with identified causal effects. |
| [AHE, arXiv:2604.25850v4](https://arxiv.org/abs/2604.25850v4), Abstract, §3.3 | File-level component observability, layered evidence, and a change manifest pairing edits with predictions checked against next-round task outcomes | Candidate for a cold-path edit/outcome receipt with external measures and a reversible diff. Do not treat self-declared predictions or the paper's benchmark gains as local evidence; no autonomous edit loop enters `--context`. |
| [HarnessFix, arXiv:2606.06324v1](https://arxiv.org/abs/2606.06324v1), Abstract, §III | HTIR normalizes trace provenance/control flow; recurring flaw records map to scoped repair operators and regression-aware validation | Candidate for future, human-reviewed failure-analysis records. Do not persist raw task traces by default or automate harness repairs from probabilistic attribution. |
| [ACE, OpenReview eC4ygDs02R](https://openreview.net/forum?id=eC4ygDs02R); also cited in SIM paper Related Work | Search-indexed snippets describe Generator/Reflector/Curator and incremental playbook deltas, but direct OpenReview API/PDF fetch is blocked by a browser challenge | Candidate only: snippets are discovery leads, not a full primary-source review. No ACE-specific design or result is accepted until the paper is directly read; keep task-solving playbooks separate from harness-edit SIM. |

### Interfaces and data

- Preserve existing `ainish-coder --context` and `ainish-context sim-{status,validate,append}` interfaces unless evidence proves a necessary compatible change.
- Use `ainish-rag/sim/v2`; retain a strict v1 reader and an explicit, non-mutating v1→v2 migration that preserves the source and requires authorized signing before the migrated record is trusted.
- On `--rules` targets without access to the authorized signer, do not emit an unsigned-success seed: leave SIM absent/pending and report the missing signing step explicitly.
- The RPA read path remains budgeted, deterministic, scrubbed, and non-mutating; write and evaluation paths remain explicit and off-path.

### Files and symbols

- `.agents/context-harness/`, `src/context/sim.py`, and existing PQC tooling — signed v2 integrity, strict v1 migration, lifecycle/IDs/aliases, outcome state, safe paths, and atomic concurrent append.
- `src/context/engine.py` — bind signature verification/degradation to `render_invariants_section`; preserve bounded adaptive matches and the no-write hot-path invariant.
- `src/context/verify.py`, tests, and `.github/workflows/` — refine PR #87's hard CloseHarnessEdit gate, exact path coverage, explicit waiver, and signed-attempt requirement.
- `research/sim-crsi-2611.18856/` and `research/context-priming-master/` — keep as-built claims current and expand the citation ledger with verified external candidates and evidence limits.
- `AGENTS.md`, `llms.txt`, `.agents/llms.txt`, `.agents/context-log/llms.txt`, and `scripts/test-pqc-dist.sh` — align the signed-read/off-path-write/waiver contract while preserving the 160-line gate and seed behavior.

### Alternatives considered

| Alternative | Why rejected |
|---|---|
| Put SIM matching or research-agent orchestration on the `--context` hot path | Violates zero-LLM/offline determinism, latency, context budget, and the task/policy boundary. |
| Adopt every recent paper’s mechanism at once | Their empirical settings and autonomous loops differ; the local SIM paper itself warns about transfer and evaluation limits. |
| Treat a successful schema parse or Git history as proof of record authenticity | Valid-looking fields can still be forged; security guidance requires signed provenance for retrieved memory. |
| Reimplement PR #87's contract gate and documentation fixes | The PR is open with passing reported checks; wait for human review and build on the merged result instead of duplicating its changes. |

### Risks and mitigations

| Risk | Mitigation |
|---|---|
| Signature controls make ordinary agent appends unusable or require secrets in prompts/argv | Agent append writes pending data; a separate authorized signer signs at runtime; private key material never enters files, argv, prompts, or logs. |
| Mandatory SIM recording rewards filler or fabricates predictions | Require evidence-backed attempts; distinguish unevaluated from evaluated outcomes; allow a narrow, auditable waiver. |
| SIM hits starve other invariants or suppress smaller useful hits | Reserve sibling budgets and test default/compact route behavior with deterministic adversarial-size fixtures. |
| Multi-agent review creates false consensus or repeats claims | Separate lenses, primary citations, confidence/limits, contradiction register, and human adjudication. |
| Research extraction mistakes a paper’s reported gain for a local guarantee | Keep source claims separate from local transfer hypotheses and validate local behavior with paired/reproducible probes. |

## 4. Clarifications

### 4.1 SIM signing authority and read eligibility

- **Question:** Where should the authorization boundary sit for signing a SIM revision so that `--context` never treats an unsigned or tampered memory as trusted?
- **Options:** 1. (Recommended) `sim-append` creates a pending revision; a separately authorized operator/deployment identity signs the canonical bytes with the existing ML-DSA-65 tooling, and `--context` exposes matches only after verification — least privilege and no signing authority silently granted to every working agent, at the cost of an explicit sign step. 2. Let `sim-append` request a signature from an authorized runtime signer after validation, with signing attributed and auditable per append — smoother agent workflow, but expands signer authority into the writer path and needs a strict confirmation/policy boundary.
- **Selected:** `sim-append` creates a pending revision; a separately authorized operator/deployment identity signs the canonical bytes; `--context` surfaces matches only after verification.
- **Trade-off accepted:** An explicit sign step is required; working agents do not receive signing authority by default.
- **asked:** operator
- **resolved by:** operator selected `separate-operator-sign`.

### 4.2 CloseHarnessEdit enforcement

- **Question:** Should the repository block a PR when a covered harness/context surface changes without a verified SIM attempt?
- **Options:** 1. (Recommended) Make `--context-verify` and CI block covered changes without a valid signed attempt, with a narrow, documented waiver for edits that do not alter harness behavior — this makes the existing `AGENTS.md` requirement enforceable, but requires precise path detection. 2. Keep the check warning-only and require human review — fewer false blocks, but the existing requirement remains a convention and can be missed.
- **Selected:** Block covered changes in `--context-verify` and CI when there is no verified SIM attempt; allow only a narrow documented waiver.
- **Trade-off accepted:** Precise deterministic path detection and an auditable waiver mechanism are required to control false positives. PR #87 implements the first gate; path coverage and waiver semantics remain a review target.
- **asked:** operator
- **resolved by:** operator selected `block-with-waiver`.

### 4.3 SIM schema evolution

- **Question:** How should the plan evolve SIM for lifecycle, outcome, and integrity metadata while preserving existing v1 records?
- **Options:** 1. (Recommended) Introduce `ainish-rag/sim/v2` with a strict, read-only v1 parser and an explicit deterministic migration that preserves the original and requires the authorized signer — clear semantics and auditable migration, at the cost of a migration step. 2. Add optional fields to v1 and retain the current format identifier — less immediate churn, but risks older readers silently assigning different meaning to new records.
- **Selected:** Introduce `ainish-rag/sim/v2`, retain strict v1 reading, and require explicit signed migration that preserves the original.
- **Trade-off accepted:** A migration step and compatibility tests are required; context reads never mutate old records.
- **asked:** operator
- **resolved by:** operator selected `v2-explicit-migration`.

## 5. Todos

- [ ] **T1** Review PR #87 and wait for human approval/merge before basing follow-on work on it.
  - from: §2, §3 | done when: #87 is merged after human review and `main` contains the SIM contract gate, drift check, and stale-doc fixes | verify: `gh pr view 87 --json state,mergedAt,reviewDecision,statusCheckRollup`
- [ ] **T2** Specify signed SIM v2 and the authorized signing/verification boundary in `src/context/sim.py` and existing PQC tooling.
  - from: §3, §4.1, §4.3 | done when: canonical serialization, pinned verification identity, pending state, v2 schema, and signed v1 migration are defined without secrets in repo/argv/logs | verify: focused signature-format and migration tests
- [ ] **T3** Implement SIM v2 verification and explicit v1 migration across `src/context/sim.py`, `src/context/engine.py`, and `ainish-context`.
  - from: §3, §4.1, §4.3 | done when: unsigned/tampered records degrade and produce zero hits; valid signed v2 records match; v1 migration preserves its input and requires signing before trust | verify: `python3 -m unittest src/context/tests/test_sim.py src/context/tests/test_index.py`
- [ ] **T4** Complete CloseHarnessEdit coverage in `src/context/verify.py` and PR CI on top of #87.
  - from: §3, §4.2 | done when: covered harness paths are explicit; a base read/parse failure cannot satisfy the gate; missing verified attempts block; valid signed attempts pass; a narrow reasoned waiver leaves an audit trail; uncovered surfaces are added or explicitly excluded | verify: `python3 -m unittest src/context/tests/test_verify.py` and PR-gate negative tests
- [ ] **T5** Add schema lifecycle and append integrity in `src/context/sim.py`.
  - from: §3, §4.3 | done when: status/alias/carried_from semantics, monotonic IDs, prediction/outcome states, safe repo-relative paths, locking/atomic writes, and deterministic SIM.md rendering are covered by v1/v2 and concurrent-writer tests | verify: `python3 -m unittest src/context/tests/test_sim.py`
- [ ] **T6** Evaluate provenance-aware matching and invariants-budget fairness without changing the hot-path contract.
  - from: §3, SIM D.2, Harness² §2.2.1 | done when: deterministic probes cover domain/benchmark/generation mismatch, stale evidence, oversized best hit with smaller later hit, reserved sibling budget, default/compact caps, and no hot-path writes; any utility claim uses a fixed comparator and externally scored held-out tasks rather than prime-derived proxies; adopt weighting only if paired probes show measurable benefit | verify: `python3 -m unittest src/context/tests/test_sim.py src/context/tests/test_index.py` plus a privacy-minimized paired evaluation protocol
- [ ] **T7** Extend the research ledger with independent primary-source reviews of HarnessBank, CIG, AHE, HarnessFix, ACE, and any additional candidates selected by evidence.
  - from: §3 research hypotheses | done when: every retained mechanism has exact primary citation/version, method/evaluation limits, local analog, transfer decision, and dissent/confidence record; reported benchmark gains are not presented as local guarantees | verify: source-linked citation/read-back review
- [ ] **T8** Synchronize `.agents/`, `AGENTS.md`, `llms.txt`, distribution docs/seed behavior, and the RPA block terminology.
  - from: §3 | done when: root and deployed contracts state the same signed-read/off-path-write/waiver behavior, no stale claim remains, the AGENTS.md 160-line gate passes, and only block terminology—not the `aiRPC` skill name—was renamed | verify: `bash scripts/test-pqc-dist.sh`
- [ ] **T9** Run owning tests and repository security/delivery gates; record verified outcomes and limits.
  - from: §6 | done when: context/SIM tests, distribution and OpSec gates, context verify, signed read-back, and `git diff --check` pass on implementation PRs after human review | verify: commands in §6

## 6. Verification

- `git status --short --branch` and `git worktree list` — the source worktree remains untouched; this plan worktree is isolated from latest `origin/main`.
- Read back every research citation against the cited primary/local source; record any extraction/version limitation rather than silently substituting a secondary source.
- `gh pr view 87 --json state,mergedAt,reviewDecision,statusCheckRollup` — PR #87 receives human review and is merged before dependent work; never self-merge.
- At implementation completion, run `python3 -m unittest src/context/tests/test_sim.py src/context/tests/test_index.py src/context/tests/test_verify.py`, `bash scripts/test-pqc-dist.sh`, `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`, and `ainish-coder --context-verify --base origin/main`; all must pass with signed/migration/waiver negative paths.
- Signed, unsigned, tampered, and migrated read-back fixtures — only verified records surface; invalid present records degrade explicitly; default/compact primes remain budget-bounded and do not mutate SIM.

## 7. Open Decisions

- Exact pinned public identity and canonical signature format for local/distributed SIM — settle in T2 by reusing the repository's existing PQC signing/verification contract; no new key provisioning or secret transport is authorized by this plan.
- Exact waiver representation and full path allowlist for CloseHarnessEdit — settle in T4 with deterministic positive/negative cases and a human-reviewed, reasoned waiver.
- Which candidate research analogs warrant an implementation phase — settled only after primary-source review and a local proof-of-value, not by citation count.
