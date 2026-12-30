# [RESOLVED] Windows `--rules-sync --all` skipped a live stale target

- date: 2026-12-25
- hour: 23
- status: resolved
- resolved_by: fix/windows-rules-sync-stdin-and-paths (2026-12-30)
- topic: rules-sync

On `windows-128gb`, after `ainish-coder` reached `056e87f87`, `ainish-coder --rules-sync --all` reported `2 checked` and left `/d/Code/lr-reasoning-policy` STALE. An explicit `ainish-coder --rules-sync /d/Code/lr-reasoning-policy` then made it CURRENT. `--all` should visit every live registry path, or name the skip reason.

## Resolution (2026-12-30)
Root causes fixed in `src/deploy_rules_sync.sh` and covered by regression tests in `scripts/test-pqc-dist.sh`:
1. `rules_sync_all` (plus `rules_status`, `rules_doctor`, `rules_verify`, `rules_rotate`, `rules_unenroll`, `_ainish_rules_prune_registry`) read `targets.txt` from fd 0 without detaching child stdin (`</dev/null`), allowing a child refresher/CLI process on Windows Git Bash to drain stdin and abort the loop after target 2; fixed via dedicated fd 3 (`<&3` / `3<`), `</dev/null` on every child invocation, CRLF `\r` stripping, and missing-EOF-newline tolerance.
2. Deployed `.agents/bin/ainish-rules-sync` now includes POSIX `/bin/sh` `resolve_src()` translating `/mnt/<drv>/...` ↔ `/<drv>/...` ↔ `<Drv>:/...` across WSL and Git Bash, falls back to `AINISH_SOURCE_REPO`, fails closed under `AINISH_RULES_SYNC_STRICT=1`, and auto-upgrades older refreshers via `_ainish_rules_refresher_needs_upgrade()`.
