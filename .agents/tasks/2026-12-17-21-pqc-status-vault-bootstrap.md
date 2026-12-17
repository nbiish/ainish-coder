---
task_format: ainish/task/v1
slug: pqc-status-vault-bootstrap
date: 2026-12-17
status: done
branch: fix/pqc-status-vault-bootstrap
plan: .agents/plans/2026-12-17-21-pqc-status-vault-bootstrap.md
---

# Task: Route `ainish-coder --pqc-status` Store Probes Through `bin/pqc-secrets` Vault Bootstrap

## Threat Model
- **Assets:** Non-interactive PQC store status probes (`ainish-coder --pqc-status`) and vault passphrase isolation.
- **Failure Mode:** Calling `pqc_secrets.py store --json` directly bypasses `bin/pqc-secrets`'s eval-free `pqc_bootstrap env` and hangs indefinitely on `Vault passphrase:` on machines with `vault.pqc` active.
- **Control:** Route `_pqc_store_json()` and WSL store probes through `bin/pqc-secrets store --json </dev/null` when executable (falling back to `_pqc_run_engine store --json </dev/null`). Zero secrets logged or persisted.

## Summary of Changes
- Updated `_pqc_store_json()` and WSL `store --json` probes in `src/pqc_dist.sh` to prefer `bin/pqc-secrets store --json </dev/null`.

## Verification Evidence
- `env -u PQC_VAULT_PASSPHRASE ./bin/ainish-coder --pqc-status` completed prompt-free (`bundle=true keys=21`, `16 current · 0 stale · 0 missing`).
- `env -u PQC_VAULT_PASSPHRASE ./bin/ainish-coder --pqc-status --json` emitted valid JSON with populated native store keys.
- Passed `bash -n src/pqc_dist.sh`, `node --test scripts/opsec/opsec-ci.test.mjs`, `node scripts/opsec/opsec-gate.mjs --staged`, `python3 bin/security_gate.py .`, and `bash .github/scripts/scan_secrets.sh`.
