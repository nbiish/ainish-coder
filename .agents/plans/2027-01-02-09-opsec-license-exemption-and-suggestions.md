---
plan_format: ainish/plan/v1
slug: opsec-license-exemption-and-suggestions
date: 2027-01-02
status: implementing
branch: fix/opsec-license-exemption-and-suggestions
worktree: ~/.local/state/ainish-coder/worktrees/ainish-coder-3375a3ff/opsec-license-and-suggestions
task_record: .agents/tasks/2027-01-02-09-opsec-license-exemption-and-suggestions.md
operator: nbiish
---

# Plan: Canonical Legal-File Exemption in Distributed OpSec/CI & Audit Suggestion Fixes

## 1. Problem

Distributed OpSec privacy checks (`opsec-gate.mjs`, `opsec-rules.json`, `opsec-clean.mjs`, `opsec-crawl-prs.mjs`) and `.gitleaks.toml` flag intentional legal contact information inside canonical Rights Holder legal instruments (`LICENSE`, `Privacy-Policy.md`, `Terms-of-Service.md`, `CONTRIBUTING*.md`, `Tribal-Consulting-Agreement.md`, `LICENSE-OPEN-FAIR-SHARE.md`, `critical.md`), blocking PRs across enrolled repositories. Meanwhile, two background defects recorded in `.agents/suggestions/` remain open: `snapshot_canonical_contract` re-signs `.agents/canonical/AGENTS.sig` on every sync due to a `sha256sum` filename parsing bug, and `src/federation_pqc.py` crashes when a legacy truncated CoD file contains the uninstantiated `<ISO-8601-UTC> <machine>` protocol example.

## 2. Anchor Facts

- `scripts/opsec/opsec-gate.mjs:50-61` and `config/opsec-rules.json:158-178` apply `opsec-personal-email` and other `privacy-opsec` rules to `**` without exempting canonical legal instruments (reproduced live: `Privacy-Policy.md:1752` fails `opsec-gate --no-baseline`).
- `src/deploy_opsec_ci.sh:93-146` and `src/deploy_rules_sync.sh:459,636` distribute `scripts/opsec/*`, `config/opsec-rules.json`, and `config/gitleaks.dist.toml` to every enrolled consumer repository and track their combined digest in `source_opsec_ci_sha256`.
- `src/agents_protection.sh:174` parses `.agents/canonical/AGENTS.md.sha256` with `tr -d '[:space:]'` (yielding `<sha>AGENTS.md`), whereas `verify_canonical_contract` at line 240 uses `awk 'NR==1 {print $1}'`, causing every sync/hourly job to re-sign `.agents/canonical/AGENTS.sig` even when `AGENTS.md` is byte-identical.
- `src/federation_pqc.py:348-354` accepts `### [<ISO-8601-UTC>] <machine>` from truncated legacy `2026-11-25.md` files into `sender_stamp` (`:318-328`), raising `ValueError: stamp is not canonical: '... CLAIM-MISMATCH: header says <machine>'` on every watcher cycle.

## 3. Plan

### Goals

- Exempt canonical legal/license instruments from `privacy-opsec` scanning/cleaning/crawling while keeping all CI workflows active. Gitleaks and critical `secrets`/`code-security`/`ci-hardening` rules stay fail-closed even on legal files, because a path allowlist would hide a smuggled credential.
- Fix `snapshot_canonical_contract` (`src/agents_protection.sh:174`) so unchanged `AGENTS.md` never dirties `.agents/canonical/AGENTS.sig`.
- Harden `src/federation_pqc.py` (`scrub_entry_block` + `sender_stamp`) so legacy uninstantiated `<PROTOCOL>` example headers are dropped cleanly instead of crashing federation sync.
- Resolve `.agents/suggestions/2026-12-25-23-federation-cod-windows-stamp.md` and update `.agents/suggestions/2027-01-02-05-watch-and-hourly-resign.md`, record signed SIM `P11`, and prepare separate-repo PR in `nbiish/license-for-all-works`.

### Non-goals

- Do not weaken `secrets`, `code-security`, or `ci-hardening` checks on any file.
- Do not bundle `nbiish/license-for-all-works` commits into `ainish-coder` (separate repo PR).
- Do not silently edit `goal-first-trillion`'s `STATE/opportunity-radar.csv` business data without operator consent.

### Files and symbols

- `scripts/opsec/{opsec-engine.mjs,opsec-clean.mjs,opsec-ci.test.mjs}` — `CANONICAL_LEGAL_FILES`, `isCanonicalLegalFile`, `ruleAppliesToFile`, `discoverCandidatePatterns`.
- `config/opsec-rules.json` — declarative `privacy-opsec` email excludePaths for canonical legal filenames, distributed via `deploy_opsec_ci.sh`. Gitleaks configs stay unchanged so secret scanning still covers legal files.
- `src/agents_protection.sh` — `snapshot_canonical_contract` digest parsing (`awk 'NR==1 {print $1}'`).
- `src/federation_pqc.py` — `scrub_entry_block`, `sender_stamp`.
- `src/context/tests/test_federation_pqc.py`, `scripts/test-pqc-dist.sh`, `llms.txt`, `.agents/suggestions/`.

## 4. Clarifications

### 4.1 Scope of legal-file OpSec exemption

- **Selected:** Exempt canonical legal instruments from `privacy-opsec` rules and `opsec-clean` writes (`AGENTS.md` #14). Keep gitleaks and `secrets` / `code-security` / `ci-hardening` active everywhere, including legal files, so an attacker cannot smuggle real API keys or private keys into `LICENSE`. Live gitleaks scan of `LICENSE`, `Privacy-Policy.md`, and `critical.md` found no secret leaks; the blocker is `opsec-personal-email`.
- **asked:** resolved from operator directive + security-first posture (`AGENTS.md` #14).

## 5. Todos

- [x] **T1** Add `CANONICAL_LEGAL_FILES` + `isCanonicalLegalFile` in `scripts/opsec/opsec-engine.mjs`, guard `scripts/opsec/opsec-clean.mjs`, update `config/opsec-rules.json`, and add tests in `scripts/opsec/opsec-ci.test.mjs`. Leave gitleaks path allowlists unchanged.
  - from: §3 | done when: legal contact info passes OpSec while non-legal leaks and smuggled secrets in `LICENSE` still fail closed, and gitleaks still scans legal files | verify: `node --test scripts/opsec/opsec-ci.test.mjs`
- [x] **T2** Fix `snapshot_canonical_contract` hash parse bug in `src/agents_protection.sh:174` and add idempotency regression test in `scripts/test-pqc-dist.sh`.
  - from: §3 | done when: repeat `snapshot_canonical_contract` leaves `AGENTS.sig` untouched | verify: `bash scripts/test-pqc-dist.sh`
- [x] **T3** Harden `src/federation_pqc.py` (`scrub_entry_block` drops uninstantiated template timestamps; `sender_stamp` sanitizes non-canonical `claimed_machine`) and add regression test in `src/context/tests/test_federation_pqc.py`.
  - from: §3 | done when: truncated `2026-11-25.md` with leaked `<machine>` example ingests real entry without crashing | verify: `python3 -m unittest src/context/tests/test_federation_pqc.py`
- [x] **T4** Update `llms.txt`, correct suggestion status against live evidence, close PR #102 records, record signed SIM `P11`, pass local gates, and open PR.
  - from: §3 | done when: all tests, Pareto benchmark, security, OpSec, and signed SIM gates pass | verify: `python3 scripts/bench-context.py --compare-baseline .agents/rag/bench-baseline.json`

## 6. Verification

- `node --test scripts/opsec/opsec-ci.test.mjs` — PASS.
- `node scripts/opsec/opsec-gate.mjs --paths LICENSE,critical.md,LICENSE-OPEN-FAIR-SHARE.md,CONTRIBUTING-OPEN.md,CONTRIBUTING.md,Privacy-Policy.md,Terms-of-Service.md,Tribal-Consulting-Agreement.md --no-baseline` — PASS (0 findings).
- `python3 -m unittest discover -s src/context/tests -p 'test_*.py'` — PASS.
- `bash scripts/test-pqc-dist.sh && bash scripts/test-machine-sync.sh && bash scripts/test-machine-watch.sh` — PASS.
- `python3 scripts/bench-context.py --compare-baseline .agents/rag/bench-baseline.json` — `verdict=pass`.
- `./bin/ainish-context sim-validate --require-signed --json && python3 scripts/opsec/sim-gate.py --require-signed` — PASS.

## 7. Open Decisions

- Whether to scrub the 4 local volume paths in `goal-first-trillion`'s `STATE/opportunity-radar.csv` or opt `goal-first-trillion` out of watcher auto-commit (`.agents/no-watcher-autocommit`) — surfaced to operator without mutating business CSV unasked.
