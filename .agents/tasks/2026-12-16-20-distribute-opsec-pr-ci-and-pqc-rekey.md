---
task_format: ainish/task/v1
slug: distribute-opsec-pr-ci-and-pqc-rekey
date: 2026-12-16
status: done
branch: feat/distribute-opsec-pr-ci-and-pqc-rekey
plan: .agents/plans/2026-12-16-20-distribute-opsec-pr-ci-and-pqc-rekey.md
---

# Task: Distribute PR CI OpSec/Privacy/Code-Security Suite, Past-PR Crawler, and `pqc-secrets vault rekey`

## Threat Model

- **Assets:** Public repository privacy and OpSec across all 37 enrolled repositories (preventing personal endpoints, home paths, private IPs, and secrets from reaching public PRs or commits), plus ML-KEM-768 / ML-DSA-65 vault seeds and audit chain integrity during passphrase rotation.
- **Adversaries / Failure Modes:** Accidental commit/PR leakage of credentials or personal infrastructure; shell injection in CI workflows or `pqc_bootstrap`; rules distribution silently clobbering repo-local crawler rules or failing to mark already-enrolled targets stale; passphrase rekey corrupting vault keys or losing the signed audit chain.
- **Controls:** Fail-closed deterministic OpSec engine (`scripts/opsec/`), SHA-pinned GitHub Actions workflows with zero shell interpolation of untrusted PR metadata, merge-preserving rule deployment (`src/deploy_opsec_ci.sh`), `source_opsec_ci_sha256` drift detection in `src/deploy_rules_sync.sh` and `.agents/bin/ainish-rules-sync`, and atomic `vault.pqc` rekey preserving seeds + audit chain with sandboxed Rust+Python parity tests.

## Summary of Changes

1. **Universal zero-dependency OpSec PR CI suite:**
   - Added `scripts/opsec/{opsec-engine,opsec-gate,opsec-clean,opsec-crawl-prs,opsec-ci.test}.mjs` (auto-resolving sibling `.github/scripts/opsec/` rules/baseline/state in target repos or `config/`/`data/` in `ainish-coder`).
   - Added `config/opsec-rules.json` (20 canonical rules across `secrets`, `privacy-opsec`, `code-security`, `ci-hardening`), `config/gitleaks.dist.toml`, and updated `gitleaks.toml`.
   - Added SHA-pinned `.github/workflows/opsec-pr-gate.yml` (fail-closed PR diff + PR metadata + workflow scan + gitleaks) and `.github/workflows/opsec-pr-crawler.yml` (past-PR crawler proposing learned rules via human-reviewed Draft PR).
2. **Fleet distribution & auto-sync wiring:**
   - Added `src/deploy_opsec_ci.sh` (deploys `.github/scripts/opsec/*`, merge-updates `opsec-rules.json` preserving repo-local crawler rules, deploys workflows + `.gitleaks.toml`, installs idempotent staged `pre-commit` OpSec hook block).
   - Wired `deploy_opsec_ci` into `bin/ainish-coder` (`deploy_rules_bundle()`) and `src/deploy_github_actions.sh`.
   - Wired `source_opsec_ci_sha256` (`_ainish_rules_opsec_ci_digest` + `sha_opsec` + `_ainish_rules_refresher_needs_upgrade` + `rules_status` + root `post-commit` fast-path regex) into `src/deploy_rules_sync.sh`.
   - Updated `bin/security_gate.py` `EXCLUDED_FILES` for `opsec-rules.json` and `gitleaks.dist.toml`.
3. **`pqc-secrets` vault rekey & eval-free bootstrap:**
   - Updated `bin/pqc-secrets` (eval-free `pqc_bootstrap` with `</dev/null`, coverage on `set`/`del`/`store`/`sync`/`pack --merge`/`export --json`/`vault rekey`).
   - Updated `skills-to-distribute/skills/pqc-secrets/{SKILL.md,scripts/pqc_secrets.py,tests/test_vault_parity.py}` with `vault rekey [--no-mirror]` preserving ML-KEM-768 + ML-DSA-65 seeds and signed audit chain, plus `VaultRekeyParity` test.

## Verification Evidence

- `node --test scripts/opsec/opsec-ci.test.mjs` — 5/5 PASS.
- `node scripts/opsec/opsec-gate.mjs --paths .github/workflows` — PASS (0 active findings across 20 rules).
- `uv run --script skills-to-distribute/skills/pqc-secrets/tests/test_vault_parity.py` — 6/6 OK (Rust + Python parity including `vault rekey` and `--no-mirror`).
- `find bin scripts src -type f -name '*.sh' -print0 | xargs -0 -n1 bash -n && bash -n bin/ainish-coder bin/pqc-secrets` — exit 0.
- `python3 bin/security_gate.py .` — PASS.
- `bash .github/scripts/scan_secrets.sh` — PASS.
- Sandboxed end-to-end deploy test (`deploy_opsec_ci` into throwaway git repo with synthetic `repo-local-synthetic-rule`): verified 21 merged rules preserved, 5/5 self-tests pass inside target repo, clean staged file passes `pre-commit`, staged personal Modal endpoint and synthetic repo-local rule are both blocked by `pre-commit`, `_ainish_rules_opsec_ci_digest` matches POSIX `/bin/sh` `sha_opsec` byte-for-byte, and generated `.agents/bin/ainish-rules-sync` passes `sh -n`.

## Deliberately Not Done

- Did not mutate the 37 enrolled repositories on disk prior to PR review/merge; after merge, run `ainish-coder --rules-sync --all` and `ainish-coder --pqc-sync-targets --all` to roll out fleet-wide.
- Did not modify `AGENTS.md` (canonical SHA-256 preserved).
