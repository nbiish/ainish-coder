---
plan_format: ainish/plan/v1
slug: pqc-status-vault-bootstrap
date: 2026-12-17
status: done
branch: fix/pqc-status-vault-bootstrap
worktree: ../ainish-coder-pqc-status-fix
task_record: .agents/tasks/2026-12-17-21-pqc-status-vault-bootstrap.md
operator: antigravity
---

# Plan: Route `ainish-coder --pqc-status` Store Probes Through `bin/pqc-secrets` Vault Bootstrap

## 1. Problem

`_pqc_store_json()` and the WSL store probe in `src/pqc_dist.sh` invoke `pqc_secrets.py store --json` directly, bypassing `bin/pqc-secrets`'s eval-free `pqc_bootstrap env`. On any machine with `vault.pqc` active and without `PQC_VAULT_PASSPHRASE` pre-exported in the shell, `ainish-coder --pqc-status` blocks indefinitely on `Vault passphrase:`.

## 2. Anchor Facts

- `bin/pqc-secrets` invokes `pqc_bootstrap env` for `store`, reading `VAULT_PASSPHRASE` via the OS keychain without prompting or consuming caller stdin — established from `bin/pqc-secrets`.
- `src/pqc_dist.sh:149-151` (`_pqc_store_json`) and `src/pqc_dist.sh:513` (`pqc_status` WSL probe) call `pqc_secrets.py store --json` directly without `bin/pqc-secrets` — established from `src/pqc_dist.sh`.

## 3. Plan

### Goals
- Update `_pqc_store_json()` in `src/pqc_dist.sh` to route `store --json` through `"${REPO_DIR}/bin/pqc-secrets" store --json </dev/null` when executable, falling back to `_pqc_run_engine store --json </dev/null`.
- Update the WSL store probes (`src/pqc_dist.sh:341,513`) to use `bin/pqc-secrets store --json </dev/null` when executable and always pass `</dev/null`.
- Verify `bin/ainish-coder --pqc-status` and `bin/ainish-coder --pqc-status --json` complete prompt-free against a live `vault.pqc`, plus all repo CI gates (`bash -n`, `security_gate.py`, `scan_secrets.sh`, `opsec-gate --staged`, `opsec-ci.test.mjs`).

### Non-goals
- Do not modify `skills-to-distribute/skills/pqc-secrets/` (preserves `source_pack_sha256` across enrolled targets).
- Do not modify `AGENTS.md`.

## 4. Todos

- [x] **T1** Update `_pqc_store_json()` and WSL probes in `src/pqc_dist.sh`.
- [x] **T2** Verify `bin/ainish-coder --pqc-status` and `--pqc-status --json` run prompt-free, and pass all CI security gates.
- [x] **T3** Commit, open PR, wait for green CI, and merge.
