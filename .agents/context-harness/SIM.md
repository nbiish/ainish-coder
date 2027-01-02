# Self-Improvement Memory

- format: `ainish-rag/sim/v2`
- next_id: 12
- problems: 11

This file is generated from `sim.json`. Do not edit it by hand.
Memory belongs to the harness optimizer, not the task-solving policy.

## P1: --context could not see past harness edits, so a fresh agent repeated or second-guessed them

- opened_round: 1
- status: active
- attempts: 4

### Attempt 1 (round 1)

- accepted: true
- what: Add a deterministic SimMatch read path to --context (matched [sim] hits in invariants, sim: status line in orientation, sim-invalid degradation) and seed empty sim.json from context-seed/--rules
- rationale: arXiv 2611.18856 3.2/E.4.1: rationale and outcomes must travel with the diagnosis; the paper's untruncated full read violates the envelope budget, so matched budgeted hits only. Research dossier 06-citation-ledger row 5, 07-rpa-design.md (RPA blocks).
- files: src/context/sim.py, src/context/engine.py, src/context/context_harness.py, AGENTS.md, llms.txt, .agents/llms.txt, scripts/test-pqc-dist.sh
- predicted: sim-read-path-tests, dist-gate-sim-seed, agpats-160-line-gate
- fixed: sim-read-path-tests, dist-gate-sim-seed, agpats-160-line-gate
- missed: (none)
- passed/total: 3/3
- metadata: outcome_state=evaluated
- provenance: domain=context-compiler; benchmark=unittest test_sim.py+test_index.py; scripts/test-pqc-dist.sh; policy=deterministic-v2; harness_generation=0; recorded_at=2026-12-26T21:55:00Z

### Attempt 2 (round 2)

- accepted: true
- what: De-duplicate SimMatch token scoring (MATCH_MIN_SCORE 4), add a compact hit tier that fits the 15% invariants cap at default/compact budgets, and pass SIM text through the injection scrubber
- rationale: Post-merge end-to-end verification on main @ 9be042991 found a matched 211-token hit block could never fit the 180-token default-route (1200x15%) or 135-token compact (900x15%) invariants cap, and per-field token accumulation let one generic token score up to 6 over threshold 2. Paper 3.2/E.4.1 requires budgeted hits carrying evidence; untrusted SIM prose must cross the same scrubber as sibling invariants.
- files: src/context/sim.py, src/context/engine.py, src/context/tests/test_sim.py, src/context/tests/test_index.py, scripts/test-pqc-dist.sh
- predicted: hit-visible-at-default-route, hit-visible-at-compact-profile, generic-single-token-no-hit, untrusted-sim-scrubbed, dist-471-pass
- fixed: hit-visible-at-default-route, hit-visible-at-compact-profile, generic-single-token-no-hit, untrusted-sim-scrubbed, dist-471-pass
- missed: (none)
- passed/total: 5/5
- metadata: outcome_state=evaluated
- provenance: domain=context-compiler; benchmark=unittest 23/23 + 156/156; scripts/test-pqc-dist.sh 471/471; end-to-end default route [sim] hit; opsec-gate [pr] PASS; policy=deterministic-v2; harness_generation=0; recorded_at=2026-12-27T19:48:00Z

### Attempt 3 (round 3)

- accepted: true
- what: Enforce AGENTS.md #8 in --context-verify and the managed PR OpSec workflow; fail sim-validate on SIM.md drift; repair wrong sim-append CLI examples and stale post-#84 dossier/plan claims
- rationale: Comprehensive review found CloseHarnessEdit was convention-only with no CI/verify gate, sim.json/SIM.md drift unchecked, and both documented sim-append examples wrong. Deterministic verification now compares SIM attempt signatures against the base ref and requires a new off-compiler attempt whenever harness-surface files change; SIM.md must equal render_markdown(sim.json).
- files: src/context/verify.py, src/context/sim.py, src/context/engine.py, src/context/context_harness.py, .github/workflows/opsec-pr-gate.yml, .agents/context-harness/README.md
- predicted: verify-blocks-harness-edit-without-sim, sim-validate-detects-md-drift, dist-471-pass, own-pr-passes-sim-contract
- fixed: verify-blocks-harness-edit-without-sim, sim-validate-detects-md-drift, dist-471-pass, own-pr-passes-sim-contract
- missed: (none)
- passed/total: 4/4
- metadata: outcome_state=evaluated
- provenance: domain=context-compiler; benchmark=unittest 159/159; scripts/test-pqc-dist.sh 471/471; --context-verify sim_contract PASS; sim-validate drift negative test; policy=deterministic-v2; harness_generation=0; recorded_at=2026-12-27T20:15:00Z

### Attempt 4 (round 4)

- accepted: true
- what: Guard opsec-pr-gate.yml SIM step for consumer repos lacking src/context/engine.py; fix dead invalid-SIM guard, fail-open git show fallback, missing HARNESS_SURFACE_PATHS, and ghost-layer-injector regex in verify.py; sweep retired aiRPC packs in deploy_skills.sh/skills_selection.sh; re-home PR #95 aiRPA attempt verbatim to P2
- rationale: Masters Council inspection of merged PR #87 and PR #95 found: (1) deploy_opsec_ci.sh copies opsec-pr-gate.yml verbatim to consumer repos without src/context/engine.py; (2) verify.py checked `data is not None and errors` (dead branch), fell open on git show errors, omitted 9 harness/dist paths, and matched ghost-layer-injector as an API token; (3) deploy_skills.sh did not sweep renamed aiRPC packs; (4) PR #95 had displaced P1 latest attempt with a cosmetic skill rename.
- files: .github/workflows/opsec-pr-gate.yml, src/context/verify.py, src/context/tests/test_verify.py, src/deploy_skills.sh, src/skills_selection.sh, scripts/test-pqc-dist.sh
- predicted: consumer-ci-sim-step-guarded, verify-blocks-invalid-sim-and-bad-base-ref, verify-covers-expanded-harness-surfaces, deploy-sweeps-retired-airpc, p1-latest-restored-and-p2-preserved
- fixed: consumer-ci-sim-step-guarded, verify-blocks-invalid-sim-and-bad-base-ref, verify-covers-expanded-harness-surfaces, deploy-sweeps-retired-airpc, p1-latest-restored-and-p2-preserved
- missed: (none)
- passed/total: 5/5
- metadata: outcome_state=evaluated
- provenance: domain=context-compiler; benchmark=unittest test_verify.py+discover; scripts/test-pqc-dist.sh; --context-verify sim_contract PASS; policy=deterministic-v2; harness_generation=0; recorded_at=2026-12-29T22:36:00Z

## P2: Distributed skill aiRPC carried legacy RPC naming instead of RPA

- opened_round: 4
- status: active
- attempts: 1

### Attempt 1 (round 4)

- accepted: true
- what: Rename distributed aiRPC skill to aiRPA (directory, brand/env/state/shape identifiers, both skill indexes, memory and task records); keep wire /rpc endpoints
- rationale: Operator-confirmed verbiage correction: RPA (robot process automation), never RPC, is the acronym for the deterministic context-priming blocks and the shipped skill. Rebrand without breaking protocol v1 HTTP endpoints.
- files: skills-to-distribute/skills/aiRPA/SKILL.md, skills-to-distribute/skills/aiRPA/references/bridge.mjs, skills-to-distribute/skills/aiRPA/references/canvas-app.tsx, skills-to-distribute/skills/aiRPA/references/protocol.md, skills-to-distribute/skills/llms.txt, .agents/skills/llms.txt
- predicted: no-live-airpc-brand-refs, bridge-live-smoke-pass, dist-471-pass, sim-contract-pass
- fixed: no-live-airpc-brand-refs, bridge-live-smoke-pass, dist-471-pass, sim-contract-pass
- missed: (none)
- passed/total: 4/4
- metadata: outcome_state=evaluated
- provenance: domain=context-compiler; benchmark=node --check bridge.mjs; live serve/status/stop smoke under AIRPA_HOME; scripts/test-pqc-dist.sh 471/471; --context-verify sim_contract PASS; policy=deterministic-v2; harness_generation=0; recorded_at=2026-12-29T03:40:00Z

## P3: SimMatch compact hits regressed to Problem-Only Memory with a dead sim-status pointer, could starve sibling gotchas, and Goldfish review packets lacked SIM history

- opened_round: 1
- status: active
- attempts: 1

### Attempt 1 (round 1)

- accepted: true
- what: Add ainish-context sim-show [P<id>] fast-path drill-down with alias resolution, upgrade compact [sim] hits to an E.4.1 micro-evidence tier, add non-starving invariants sub-budget + true unused surplus rollover + single read_state(), extend SimMatch with exact-file/rationale/prior-file scoring and unresolved prior-missed tracking, narrow ACCEPTANCE_MARKERS, wire GoldfishSimSelector into --context-review-packet, index SIM.md/EXPERIENCE.md in Cold Tier, and add SIM/non-starvation probes to bench-context.py
- rationale: arXiv:2611.18856v2 E.4.1 proves root-cause-only memory underperforms Full SIM; F.2/F.4/F.6 require rationale, prior files, and unresolved predictions to travel; F.3 requires selector visibility (Goldfish review packet); arXiv:2607.08938 requires SLM compact-cap fairness without starving live repo gotchas; prior sim-status pointer printed only counts and broad ACCEPTANCE_MARKERS blocked recording dox_freshness or test-coverage edits.
- files: src/context/sim.py, src/context/engine.py, src/context/verify.py, src/context/index.py, bin/ainish-context, scripts/bench-context.py, llms.txt, .agents/context-log/llms.txt
- predicted: sim-show-drilldown-works, compact-hit-carries-micro-evidence, invariants-non-starvation-at-135-tok, goldfish-review-packet-surfaces-sim, cold-tier-indexes-sim-md, bench-5-of-5-v2-probes
- fixed: sim-show-drilldown-works, compact-hit-carries-micro-evidence, invariants-non-starvation-at-135-tok, goldfish-review-packet-surfaces-sim, cold-tier-indexes-sim-md, bench-5-of-5-v2-probes
- missed: (none)
- passed/total: 6/6
- metadata: outcome_state=evaluated
- provenance: domain=context-compiler; benchmark=unittest 162/162; bench-context.py 9/9 recall=1.000 + 5/5 v2 probes; policy=deterministic-v2; harness_generation=0; recorded_at=2026-12-28T05:35:00Z

## P4: Ambiguous AGENTS.md worktree/PR lifecycle caused hanging PRs across iterative chats, and dead non-deterministic Hermes/pi remnants remained in context tooling

- opened_round: 1
- status: active
- attempts: 1

### Attempt 1 (round 1)

- accepted: true
- what: Update AGENTS.md (160/160 lines) and templates/worktree-merge.md for single-main iterative PR reuse, pre-branch merged-worktree sweep, and operator-authorized merge + canonical-unlock teardown; add local sibling-worktree orientation hints in engine.py; remove dead PI_* constants, scripts/consolidation-skills/, and bin/ainish-context.cmd hermes uv fallback; migrate context_harness.py and prime-profile.json section_caps (v2 w/ v1 compat) while preserving deterministic Elephant + Goldfish + SIM
- rationale: Masters Council audit found AGENTS.md previously instructed pre-merge worktree removal + git branch -d (which fails on unmerged branches) and lacked a same-chat PR continuation rule, causing hanging PRs and stale worktrees across repos; non-deterministic Hermes/pi constants and consolidation-skills docs were dead baggage while operator explicitly retains deterministic Elephant + Goldfish + SIM in situ.
- files: AGENTS.md, .agents/templates/worktree-merge.md, src/context/engine.py, src/context/context_harness.py, .agents/context-harness/prime-profile.json, bin/ainish-context.cmd, src/context/tests/test_index.py, scripts/test-pqc-dist.sh
- predicted: agents-md-stays-at-160-lines, orientation-flags-active-and-merged-worktrees, dead-hermes-pi-remnants-removed-keeping-egm-sim, context-harness-v2-v1-compat-caps-pass, dist-gate-and-unittest-pass
- fixed: agents-md-stays-at-160-lines, orientation-flags-active-and-merged-worktrees, dead-hermes-pi-remnants-removed-keeping-egm-sim, context-harness-v2-v1-compat-caps-pass, dist-gate-and-unittest-pass
- missed: (none)
- passed/total: 5/5
- metadata: outcome_state=evaluated
- provenance: domain=context-compiler; benchmark=unittest discover; bench-context.py; scripts/test-pqc-dist.sh; context-verify; opsec-gate; policy=deterministic-v2; harness_generation=0; recorded_at=2026-12-30T01:52:00Z

## P5: SIM lacked signed v2 integrity, atomic write locking, audited CloseHarnessEdit waivers, lifecycle/Wave 2 semantics, paired Pareto benchmarking, and aiRPA harness projection

- opened_round: 1
- status: active
- attempts: 1

### Attempt 1 (round 1)

- accepted: true
- what: Add FIPS 204 ML-DSA-65 sim_crypto.py (separate operator sim-sign vs working-agent pending sim-append, pinned sim-signer.mldsa65.pub, zero silent sha256 downgrade + honest AGENTS.sig status), opt-in sim/v2 with backup-preserving sim-migrate, O_EXCL locking, monotonic next_id/safe-path checks, Wave 2 semantics (status/superseded_by+--history, transfer_class, module, AHE disjoint fixed/missed+hit_rate, RRSI cost_delta, D.2 revisit notice, SkillHone sim_problem:), audited time-bounded waivers.json in verify.py, Harmony Harness --compare-baseline + Probe 6 in bench-context.py, and aiRPA lane 9 harness projection for SIM.md
- rationale: Operator-adjudicated rulings (separate-operator-sign, block-with-waiver, v2-explicit-migration) in .agents/plans/2026-12-28-05-cross-agent-sim-rpa-synthesis.md require fail-closed cryptographic integrity without silent downgrade (AGENTS.md #11), safe multi-harness appends, narrow auditable waivers for non-behavioral harness refactors, paired non-regression Pareto screening, and read-only aiRPA SIM.md visibility excluding raw sim.json/.sig/.priv.
- files: src/context/sim_crypto.py, src/context/sim.py, src/context/verify.py, src/context/engine.py, src/context/context_harness.py, bin/ainish-context, scripts/bench-context.py, skills-to-distribute/skills/aiRPA/references/bridge.mjs, skills-to-distribute/skills/aiRPA/references/protocol.md, skills-to-distribute/skills/aiRPA/SKILL.md, src/context/tests/test_sim.py, src/context/tests/test_verify.py, scripts/test-pqc-dist.sh
- predicted: signed-sim-v2-verifies-and-rejects-tamper, unverified-host-never-downgrades-to-sha256, audited-waiver-passes-valid-blocks-expired, bench-6-of-6-probes-and-pareto-gate-pass, airpa-lane9-projects-sim-md-excludes-raw-json, unittest-dist-opsec-verify-all-green
- fixed: signed-sim-v2-verifies-and-rejects-tamper, unverified-host-never-downgrades-to-sha256, audited-waiver-passes-valid-blocks-expired, bench-6-of-6-probes-and-pareto-gate-pass, airpa-lane9-projects-sim-md-excludes-raw-json, unittest-dist-opsec-verify-all-green
- missed: (none)
- passed/total: 6/6
- metadata: transfer_class=inherited_and_extended; module=invariants_sim; outcome_state=evaluated
- provenance: domain=context-compiler; benchmark=unittest discover; bench-context.py 6/6+--compare-baseline; aiRPA live smoke; test-pqc-dist.sh; context-verify; opsec-gate; policy=deterministic-v2; harness_generation=0; recorded_at=2026-12-30T03:18:00Z

## P6: Collective review lacked multi-lens EGM Goldfish packets, deterministic drift/synthesis checks, consumer sim-gate CI, frozen Pareto CI baseline, and signed repo sim/v2

- opened_round: 1
- status: active
- attempts: 1

### Attempt 1 (round 1)

- accepted: true
- what: Add src/context/collective.py (9 specialized read-only Goldfish lenses across review/brainstorm/drift phases, deterministic --context-drift, --context-synthesis-check enforcing Preserved Dissent, operator-only abstract sim-promote-lesson), remove dead save/load_elephant_session helpers, ship optional collective-review skill, distribute zero-dep consumer scripts/opsec/sim-gate.py via deploy_opsec_ci.sh, add Probe 7 + frozen .agents/rag/bench-baseline.json CI gate + provenance tie-breaking in sim.py, fix test-pqc-dist.sh HOME leak, harden run_gate ML-DSA-65 audit receipt checks, link staged skills with sim_problem:, consolidate aged .agents/ records, refresh .agents/wiki/, and migrate+sign repo sim/v2
- rationale: Final 9-Master Council deliberation combining Google EGM (7 personas + Synthesizer + Drift), Harness2, SIM/CRSI Table 8 + D.2/F.5, arXiv:2604.14004 abstract transfer boundary, Harmony Harness Pareto gating, and Domas security auditing with live post-PR #98 audit findings; operator approved A1-A4.
- files: src/context/collective.py, src/context/verify.py, src/context/engine.py, src/context/sim.py, bin/ainish-context, bin/ainish-coder, scripts/opsec/sim-gate.py, src/deploy_opsec_ci.sh, .github/workflows/opsec-pr-gate.yml, scripts/bench-context.py, .agents/rag/bench-baseline.json, skills-to-distribute/skills/collective-review/SKILL.md, scripts/test-pqc-dist.sh, src/context/tests/test_collective.py, src/context/tests/test_sim.py
- predicted: multi-lens-goldfish-drift-and-synthesis-tests-pass, consumer-sim-gate-validates-and-fails-closed, bench-7-of-7-probes-and-frozen-pareto-baseline-pass, dist-suite-hermetic-with-zero-targets-leak, repo-sim-v2-signed-and-verified-fips204, unittest-verify-opsec-ci-all-green
- fixed: multi-lens-goldfish-drift-and-synthesis-tests-pass, consumer-sim-gate-validates-and-fails-closed, bench-7-of-7-probes-and-frozen-pareto-baseline-pass, dist-suite-hermetic-with-zero-targets-leak, repo-sim-v2-signed-and-verified-fips204, unittest-verify-opsec-ci-all-green
- missed: (none)
- passed/total: 6/6
- metadata: transfer_class=reused_with_adaptation; module=verify_completion; outcome_state=evaluated
- provenance: domain=context-compiler; benchmark=unittest discover; bench-context.py 7/7+--compare-baseline; sim-gate.py; test-pqc-dist.sh; sim-validate --require-signed; context-verify; context-drift; opsec-gate; policy=deterministic-v2; harness_generation=0; recorded_at=2026-12-30T06:45:00Z

## P7: index.py MAX_CODE_FILE_BYTES (512 KiB) silently skipped indexing engine.py once it crossed 524,288 bytes

- opened_round: 1
- status: active
- attempts: 1

### Attempt 1 (round 1)

- accepted: true
- what: Raise MAX_CODE_FILE_BYTES in src/context/index.py from 512 KiB to 1 MiB (matching MAX_DOC_FILE_BYTES)
- rationale: Harmony Harness source-retention benchmark caught fileless-consolidation-bug recall dropping from 1.00 to 0.00 the moment src/context/engine.py reached 524,582 bytes (+294 bytes over 512 KiB); raising the code-file ceiling prevents silent index drops on large source modules.
- files: src/context/index.py
- predicted: fileless-consolidation-bug-recall-1.000, bench-7-of-7-probes-pass
- fixed: fileless-consolidation-bug-recall-1.000, bench-7-of-7-probes-pass
- missed: (none)
- passed/total: 2/2
- metadata: transfer_class=reused_directly; module=retrieval_index; outcome_state=evaluated
- provenance: domain=context-compiler; benchmark=scripts/bench-context.py --compare-baseline .agents/rag/bench-baseline.json; policy=deterministic-v2; harness_generation=0; recorded_at=2026-12-30T06:46:00Z

## P8: Windows/WSL rules-sync --all silently skipped live targets after fd-0 stdin drain and cross-env source_repo path mismatch

- opened_round: 1
- status: active
- attempts: 1

### Attempt 1 (round 1)

- accepted: true
- what: Isolated registry while-read loops onto fd 3 with </dev/null, CRLF/no-EOF safety, POSIX resolve_src() for WSL/Git-Bash/drive paths, AINISH_SOURCE_REPO fallback, strict mode, UNREADABLE diagnostics, and rules_doctor source_opsec_ci_sha256 parity
- rationale: On windows-128gb, rules_sync_all read targets.txt on fd 0 without detaching child stdin, causing a child refresher to drain stdin and abort the loop after target 2 with exit 0; manifests carrying /d/... paths also silently no-oped when refreshed from WSL
- files: src/deploy_rules_sync.sh, scripts/test-pqc-dist.sh, .agents/suggestions/2026-12-25-23-windows-rules-sync-all-skip.md
- predicted: rules-sync-all-visits-all-targets, cross-env-resolve-src, strict-mode-fail-closed, unreadable-diagnostic
- fixed: rules-sync-all-visits-all-targets, cross-env-resolve-src, strict-mode-fail-closed, unreadable-diagnostic
- missed: (none)
- passed/total: 521/521
- provenance: domain=fleet-rules-sync; benchmark=scripts/test-pqc-dist.sh; policy=deterministic-v2; harness_generation=0; recorded_at=2026-12-30T22:27:17Z

## P9: Distributable skill payload lacked a security-hardened TailRemote remote desktop skill for federated cross-machine work

- opened_round: 1
- status: active
- attempts: 1

### Attempt 1 (round 1)

- accepted: true
- what: Add hardened selectable tailremote distributable skill pack (skills-to-distribute/skills/tailremote/SKILL.md) including Windows-over-SSH Session 0 launch guidance, update mirrored skill indexes (skills-to-distribute/skills/llms.txt and .agents/skills/llms.txt), update src/help.sh catalog, and add regression assertions in scripts/test-pqc-dist.sh
- rationale: Operator requested TailRemote packaged as a selectable distributable skill for cross-machine federation while keeping local .agents/skills at 5/6 packs. Upstream tailremote.com/SKILL.md conflicted with AGENTS.md English-only policy and lacked ainish-security fail-closed checksum/signature, Direct token redaction, Windows-over-SSH Session 0 isolation recovery, and explicit operator-approval stop conditions.
- files: skills-to-distribute/skills/tailremote/SKILL.md, skills-to-distribute/skills/llms.txt, .agents/skills/llms.txt, src/help.sh, scripts/test-pqc-dist.sh
- predicted: tailremote-selectable-pack, mirrored-skill-indexes-byte-identical, dist-pass, opsec-gate-pass, sim-contract-pass
- fixed: tailremote-selectable-pack, mirrored-skill-indexes-byte-identical, dist-pass, opsec-gate-pass, sim-contract-pass
- missed: (none)
- passed/total: 5/5
- provenance: domain=skills-distribution; benchmark=scripts/test-pqc-dist.sh; unittest; bench-context.py; security_gate.py; opsec-gate.mjs --pr; policy=deterministic-v2; harness_generation=0; recorded_at=2027-01-02T03:57:56Z

## P10: Sibling worktree sprawl, zombie branch resurrection via watcher --branches, unguarded worktree/temp enrollment, unbounded AGENTS.md backups, and timestamped license-sync branches caused persistent multi-lane buildup

- opened_round: 1
- status: active
- attempts: 1

### Attempt 1 (round 1)

- accepted: true
- what: Enforce single-lane Step N -> N+1 iteration in AGENTS.md (160/160 lines) and deploy templates/worktree-merge.md; route worktrees to managed external state dir (~/.local/state/ainish-coder/worktrees/) with defense-in-depth /.worktrees/ skip-lists across .gitignore and 4 walkers; add WORKTREE_HYGIENE, STALE_MERGED_RECORD, and fail-closed cleanup --sweep; drop --branches from machine_watch/machine_link and add two-stage ancestry+squash non-resurrection in machine_sync; block linked-worktree/temp enrollment in deploy_rules_sync/skills_selection; dedup+cap deploy_agents backups; switch license-sync.yml to rolling branch; close PR #101 records and consolidate .agents/
- rationale: 5-Master Council 2-round deliberation (5-0 unanimous on V1-V7) proved nested .worktrees/ exposes **/.agents/skills to third-party harness auto-discovery (llms.txt:142), watcher --branches resurrected deleted branches across peers within 30s, deploy_rules_sync enrolled disposable worktrees, _backup_agents_copy had zero retention cap, and license-sync.yml spawned 33 timestamped branches.
- files: AGENTS.md, llms.txt, .agents/llms.txt, .agents/templates/worktree-merge.md, bin/ainish-coder, bin/security_gate.py, .gitignore, src/context/index.py, src/context/scaffold.py, src/context/invariants.py, src/context/verify.py, src/context/collective.py, src/context/engine.py, src/machine_sync.sh, src/machine_watch.sh, src/machine_link.sh, src/deploy_rules_sync.sh, src/skills_selection.sh, src/deploy_agents.sh, .github/workflows/license-sync.yml
- predicted: agents-md-160-lines-single-lane, worktree-merge-deployed, option-a-managed-worktree-container, zero-two-peer-branch-resurrection, linked-worktree-rules-refused, backup-ring-capped, rolling-license-sync-branch, pareto-and-all-tests-green
- fixed: agents-md-160-lines-single-lane, worktree-merge-deployed, option-a-managed-worktree-container, zero-two-peer-branch-resurrection, linked-worktree-rules-refused, backup-ring-capped, rolling-license-sync-branch, pareto-and-all-tests-green
- missed: (none)
- passed/total: 8/8
- metadata: transfer_class=reused_with_adaptation; module=rules_distribution
- provenance: domain=fleet-governance; benchmark=unittest 187/187; test-pqc-dist 544/544; test-machine-sync 114/114; test-machine-watch 47/47; bench-context --compare-baseline; policy=deterministic-v2; harness_generation=0; recorded_at=2027-01-02T06:18:00Z

## P11: Distributed OpSec privacy checks blocked canonical legal instruments that intentionally carry Rights Holder contact details

- opened_round: 1
- status: active
- attempts: 1

### Attempt 1 (round 1)

- accepted: true
- what: Exempt canonical legal filenames from privacy-opsec scanning/cleaning while keeping secrets and gitleaks fail-closed; parse AGENTS.md.sha256 column 1 in snapshot_canonical_contract; drop uninstantiated federation protocol template headers and sanitize non-canonical CLAIM-MISMATCH tokens.
- rationale: Enrolled OpSec gates failed closed on intentional Rights Holder emails inside canonical legal instruments (Privacy-Policy.md and LICENSE). Exempting those root filenames from privacy-opsec keeps CI flows active without rewriting legal text. Gitleaks path allowlists were rejected because they would hide smuggled credentials. snapshot_canonical_contract compared sha256sum filename-bearing hashes incorrectly, and federation receive crashed on a truncated protocol example.
- files: scripts/opsec/opsec-engine.mjs, scripts/opsec/opsec-clean.mjs, scripts/opsec/opsec-ci.test.mjs, config/opsec-rules.json, src/agents_protection.sh, src/federation_pqc.py, src/context/tests/test_federation_pqc.py, scripts/test-pqc-dist.sh, llms.txt
- predicted: legal-privacy-opsec-exemption, legal-files-still-secret-scanned, snapshot-hash-col1-idempotent, federation-template-placeholder-dropped
- fixed: legal-privacy-opsec-exemption, legal-files-still-secret-scanned, snapshot-hash-col1-idempotent, federation-template-placeholder-dropped
- missed: (none)
- passed/total: 4/4
- metadata: transfer_class=reused_with_adaptation; module=rules_distribution; outcome_state=evaluated
- provenance: domain=fleet-governance; benchmark=node --test scripts/opsec/opsec-ci.test.mjs; node scripts/opsec/opsec-gate.mjs --paths LICENSE,... --no-baseline; python3 -m unittest src/context/tests/test_federation_pqc.py; bash scripts/test-pqc-dist.sh; policy=deterministic-v2; harness_generation=0; recorded_at=2027-01-02T09:12:25Z
