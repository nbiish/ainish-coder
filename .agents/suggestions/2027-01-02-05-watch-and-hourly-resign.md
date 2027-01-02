# Suggestion — Follow-Up Background Daemon & Upstream License-Sync Hygiene

- date: 2027-01-02
- hour: 05
- status: open
- source: chore/single-source-iteration-and-sprawl-guards (Masters Council audit)

## Findings

1. **Upstream hardened `license-sync.yml` to `nbiish/license-for-all-works` (Master 8 Preserved Dissent):** This PR fixed `.github/workflows/license-sync.yml` in `ainish-coder` (single rolling `license-sync/canonical` branch, PR upsert, `concurrency:`, `timeout-minutes: 10`, `--force-with-lease`, and static bash file allowlist eliminating shell interpolation). Per `critical.md` §7 and single-repo isolation, open a separate operator-approved PR in `nbiish/license-for-all-works` so the rolling workflow propagates to all other repositories.
2. **Hourly `:50` job dirtying `.agents/canonical/AGENTS.sig`:** An hourly `:50` automation (observed via `hermes-backup.sh` / fleet sync timing) re-signed `.agents/canonical/AGENTS.sig` with an unchanged `AGENTS.md` SHA-256 (`2e6eacaf4c80...`), leaving `main` dirty and appending hourly backups to `~/.config/ainish-coder/backups/agents-copies/`. While `_backup_agents_copy` now deduplicates via `cmp -s` and caps retention at 5 per slug, audit the `:50` trigger so unchanged contracts never re-sign `.agents/canonical/AGENTS.sig`.
3. **`ai.nanoboozhoo.ainish-machine-watch` persistent retry errors (`watch.log`):**
   - Linked target `goal-first-trillion` is retrying `not a git repository` (attempt 7,970+): either initialize/verify its git repo or unlink it from `~/.config/ainish-coder/links.txt`.
   - Federation CoD sync with `windows-128gb` is retrying a malformed `2026-11-25.md` stamp (`CLAIM-MISMATCH: header says <machine>`, attempt 17,753+): archive or repair the legacy `2026-11-25.md` CoD file on `windows-128gb` so watcher cycles return clean.
