---
plan_format: ainish/plan/v1
slug: distribute-opsec-pr-ci-and-pqc-rekey
date: 2026-12-16
status: done
branch: feat/distribute-opsec-pr-ci-and-pqc-rekey
worktree: ../ainish-coder-opsec-dist
task_record: .agents/tasks/2026-12-16-20-distribute-opsec-pr-ci-and-pqc-rekey.md
operator: antigravity
---

# Plan: Distribute Fail-Closed PR CI OpSec/Privacy/Code-Security Suite, Past-PR Crawler, and `pqc-secrets vault rekey` Fleet-Wide

## 1. Problem

The fail-closed PR CI OpSec/privacy/code-security gate, deterministic scrubber, past-PR rule-learning crawler, custom gitleaks rules, and `pqc-secrets vault rekey` + eval-free bootstrap fixes currently live in `local-router` only. `ainish-coder --rules` and `--rules-sync --all` distribute rules and skills across all 37 enrolled repositories, but do not yet distribute or auto-sync the upgraded PR CI security workflows, OpSec engine/rulebook, local staged pre-commit gate, or `pqc-secrets` vault rekey fixes.

## 2. Anchor Facts

- `bin/ainish-coder` `deploy_rules_bundle()` is the canonical distribution entry point invoked by both `ainish-coder --rules <target>` and `.agents/bin/ainish-rules-sync` (`--rules-sync --all`) — established from `bin/ainish-coder` and `src/deploy_rules_sync.sh`.
- `src/deploy_github_actions.sh` still references retired workflow filenames (`auto-sanitize.yml`, `detect-secrets.yml`, `reusable-secret-scan.yml`) that no longer exist in `.github/workflows/` — established from `src/deploy_github_actions.sh` and `ls .github/workflows/`.
- `bin/security_gate.py` enforces PQC/classical-crypto compliance across `.py/.ts/.js/.toml/.yml/.yaml/.json`, shell LF line endings, and `AGENTS.md` SHA-256 integrity — established from `bin/security_gate.py`.
- `skills-to-distribute/skills/pqc-secrets/` and `bin/pqc-secrets` are the upstream source of truth synced to enrolled targets by `--pqc-sync-targets` and `--rules` — established from `src/pqc_dist.sh`.

## 3. Plan

### Goals

- Add the universal, zero-dependency OpSec/Privacy/Code-Security/CI-Hardening payload under `scripts/opsec/` (`opsec-engine.mjs`, `opsec-gate.mjs`, `opsec-clean.mjs`, `opsec-crawl-prs.mjs`, `opsec-ci.test.mjs`), `config/opsec-rules.json`, `config/gitleaks.dist.toml`, and distributable workflows (`.github/workflows/opsec-pr-gate.yml`, `.github/workflows/opsec-pr-crawler.yml`).
- Build `src/deploy_opsec_ci.sh` to deploy and merge-update the OpSec CI payload, workflows, `.gitleaks.toml`, and local staged `pre-commit` hook block into any git repository without clobbering repo-local baselines or crawler-learned rules.
- Wire `deploy_opsec_ci` into `deploy_rules_bundle()` (`bin/ainish-coder`), `deploy_github_actions()` (`src/deploy_github_actions.sh`), and `deploy_rules_sync.sh` (adding `source_opsec_ci_sha256` to `.agents/ainish-deploy.json`, `.agents/bin/ainish-rules-sync`, and the root `post-commit` fast-path regex so every future OpSec rule or workflow upgrade propagates fleet-wide).
- Commit the verified `pqc-secrets` improvements (`vault rekey [--no-mirror]`, eval-free `pqc_bootstrap`, `set`/`del`/`store`/`pack --merge` bootstrap coverage, and 6/6 sandboxed `test_vault_parity.py` parity tests) cleanly in `bin/pqc-secrets` and `skills-to-distribute/skills/pqc-secrets/`.
- Run `ainish-coder`'s own security gates (`bin/security_gate.py`, `.github/scripts/scan_secrets.sh`, `bash -n`, `opsec-ci.test.mjs`, `test_vault_parity.py`) plus a full sandbox deployment test verifying `ainish-coder --rules <sandbox-repo>` deploys working workflows, engine, merged rules, and staged pre-commit hook cleanly.

### Non-goals

- Do not automatically mutate all 37 enrolled repositories on disk in this PR — deliver via a verified PR on `ainish-coder` so `--rules-sync --all` / `--rules` propagates cleanly once merged.
- Do not modify `AGENTS.md` (preserving `.agents/canonical/AGENTS.md.sha256` integrity).

### Constraints and invariants

- Zero external npm dependencies in distributed `.github/scripts/opsec/*.mjs` so workflows run identically in Node, Python, Rust, Go, or docs-only repositories.
- Zero secondary disclosure: all reports, logs, and hashed baselines redact/hash matched values; critical secrets can never be baselined.
- Human-in-the-loop rule learning: `opsec-pr-crawler.yml` opens/updates a Draft PR (`chore/opsec-crawler-rules`) and self-tests rules first — never auto-commits to `main`.
- Merge-safe rulebook deployment: re-running `--rules` updates canonical rules from `ainish-coder` while preserving any target-repo-specific `crawler:PR#*` rules already approved in that target.
- All shell scripts use LF line endings and pass `bash -n`.

### Files and symbols

- `config/opsec-rules.json`, `config/gitleaks.dist.toml`, `gitleaks.toml` — canonical universal OpSec rulebook and gitleaks extensions.
- `scripts/opsec/{opsec-engine,opsec-gate,opsec-clean,opsec-crawl-prs,opsec-ci.test}.mjs` — universal zero-dependency OpSec engine, CLIs, and self-tests (supports custom `--rules`/`--baseline`/`--state` paths and works from `.github/scripts/opsec/` in any target repo).
- `.github/workflows/opsec-pr-gate.yml`, `.github/workflows/opsec-pr-crawler.yml`, `.github/workflows/security.yml` — fail-closed PR OpSec gate + weekly/post-merge/manual past-PR crawler workflow.
- `src/deploy_opsec_ci.sh` — new distribution molecule deploying `.github/scripts/opsec/`, workflows, `.gitleaks.toml`, merge-preserving target rules, and local staged `pre-commit` hook.
- `bin/ainish-coder`, `src/deploy_github_actions.sh`, `src/deploy_rules_sync.sh` — wire `deploy_opsec_ci` into `--rules`, `--secure`/GitHub Actions, and `source_opsec_ci_sha256` auto-sync staleness tracking.
- `bin/security_gate.py` — exclude `opsec-rules.json` regex definitions from self-flagging.
- `bin/pqc-secrets`, `skills-to-distribute/skills/pqc-secrets/{SKILL.md,scripts/pqc_secrets.py,tests/test_vault_parity.py}` — `vault rekey`, eval-free bootstrap, `set`/`del`/`store`/`pack --merge` fix, and 6/6 sandboxed parity tests.

## 4. Clarifications

### 4.1 Fleet-wide CI/PR security distribution via `ainish-coder`
- **Question:** Operator directed: distribute all PR/CI security and `pqc-secrets` improvements through `ainish-coder`'s main rules rail to all enrolled repos.
- **Selected:** Wire `src/deploy_opsec_ci.sh` directly into `deploy_rules_bundle()`, `deploy_github_actions()`, and `deploy_rules_sync.sh` with `source_opsec_ci_sha256` drift tracking, plus commit the `pqc-secrets` updates in `skills-to-distribute/skills/pqc-secrets/` and `bin/pqc-secrets`.
- **asked:** operator

## 5. Todos

- [x] **T1** Stage universal `scripts/opsec/*`, `config/opsec-rules.json`, `config/gitleaks.dist.toml`, updated `gitleaks.toml`, and distributable `.github/workflows/opsec-pr-gate.yml` + `opsec-pr-crawler.yml`.
  - from: §3 | done when: `node --test scripts/opsec/opsec-ci.test.mjs` and `opsec-gate.mjs --paths .github/workflows` pass | verify: `node --test scripts/opsec/opsec-ci.test.mjs`
- [x] **T2** Author `src/deploy_opsec_ci.sh` and wire it into `bin/ainish-coder`, `src/deploy_github_actions.sh`, `src/deploy_rules_sync.sh`, and `bin/security_gate.py`.
  - from: §3 | done when: all shell scripts pass `bash -n` and `bin/security_gate.py .` passes | verify: `python3 bin/security_gate.py .`
- [x] **T3** Stage the verified `pqc-secrets` updates (`bin/pqc-secrets` + `skills-to-distribute/skills/pqc-secrets/`) in the worktree and run `test_vault_parity.py`.
  - from: §3 | done when: 6/6 sandboxed Rust+Python parity tests pass | verify: `uv run --script skills-to-distribute/skills/pqc-secrets/tests/test_vault_parity.py`
- [x] **T4** Run end-to-end sandbox deployment test (`deploy_opsec_ci` + pre-commit hook + rule-merge preservation), run `scan_secrets.sh` + `security_gate.py` + `bash -n`, commit, open PR to `ainish-coder/main`, and verify CI green.
  - from: §3 | done when: sandbox deploy passes and GitHub Actions CI is green on the PR | verify: `gh pr checks`

## 6. Verification

- `node --test scripts/opsec/opsec-ci.test.mjs` — all OpSec engine, redaction, cleaner, and crawler tests pass.
- `uv run --script skills-to-distribute/skills/pqc-secrets/tests/test_vault_parity.py` — 6/6 sandboxed Rust+Python parity tests pass.
- `python3 bin/security_gate.py .` — passes with zero compliance errors.
- `bash .github/scripts/scan_secrets.sh` — passes with zero secret hits.
- `find bin scripts src -type f -name '*.sh' -print0 | xargs -0 -n1 bash -n && bash -n bin/ainish-coder bin/pqc-secrets` — zero syntax errors.
- End-to-end sandbox deploy test: `deploy_opsec_ci` deploys into a throwaway git repo, merges canonical rules while preserving repo-local crawler rules, passes `opsec-ci.test.mjs` inside the target repo, and blocks a leaked secret on staged `pre-commit` check.
- GitHub Actions CI on `nbiish/ainish-coder` PR — all green.

## 7. Open Decisions

- None.
