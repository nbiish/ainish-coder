---
date: 2026-12-30
hour: 21
status: done
branch: fix/windows-rules-sync-stdin-and-paths
owner: nbiish
merged_pr: https://github.com/nbiish/ainish-coder/pull/101
merge_commit: 7f0d75c58
---

# Plan — Fix Windows/WSL Rules Sync and Enroll Selected Windows Fleet Repos

## Objective

1. Fix the root causes that broke `--rules-sync --all` on Windows Git Bash and WSL (`src/deploy_rules_sync.sh`) — resolving open suggestion `.agents/suggestions/2026-12-25-23-windows-rules-sync-all-skip.md`:
   - **FD-0 stdin drain across registry loops:** `rules_sync_all`, `rules_status`, `rules_doctor`, `rules_verify`, `rules_rotate`, `rules_unenroll`, and `_ainish_rules_prune_registry` read target lists from fd 0 (`< "$registry"` / `<<< "$targets"`). On Windows Git Bash, child processes invoked inside the loop drained fd 0 and prematurely terminated the loop after 2/5 targets with exit 0. Isolate all registry loops onto fd 3 (`<&3` / `3<`), redirect child invocations with `</dev/null`, handle missing trailing newlines (`|| [[ -n "$target" ]]`), and strip Windows CRLF (`\r`).
   - **Cross-environment `source_repo` path translation (Git Bash ↔ WSL ↔ Windows drive paths):** Add POSIX `/bin/sh` `resolve_src()` to the deployed `.agents/bin/ainish-rules-sync` refresher so `/mnt/<drv>/...`, `/<drv>/...`, and `<Drv>:/...` translate cleanly across Git Bash and WSL, fall back to `AINISH_SOURCE_REPO` when passed by `rules_sync_all` / `rules_sync_target`, and fail closed when `AINISH_RULES_SYNC_STRICT=1` is set (keeping standalone git hooks a safe no-op on foreign clones).
   - **Upgrade trigger & parity:** Add `resolve_src` check to `_ainish_rules_refresher_needs_upgrade()`, add `UNREADABLE` / permission-denied target diagnostics in `rules_sync_all` and `rules_status`, and include `source_opsec_ci_sha256` staleness comparison in `rules_doctor` so `rules_doctor` matches `rules_status`.
2. Add regression tests in `scripts/test-pqc-dist.sh` reproducing the fd-0 stdin-drain bug (a target refresher that explicitly consumes stdin via `cat` MUST NOT prevent subsequent targets in `targets.txt` from syncing!), testing CRLF `targets.txt` + missing trailing newline, testing `resolve_src()` POSIX sh translation (`/mnt/d/...` ↔ `/d/...` ↔ `D:/...` + `AINISH_SOURCE_REPO` fallback + `AINISH_RULES_SYNC_STRICT=1`), and verifying `sh -n` + `bash -n` syntax on the generated refresher.
3. Record SIM `P8` in `.agents/context-harness/sim.json` (and sign via FIPS 204 ML-DSA-65 `sim-sign`) since `src/deploy_rules_sync.sh` is a `HARNESS_SURFACE_PATHS` file, and mark `.agents/suggestions/2026-12-25-23-windows-rules-sync-all-skip.md` resolved.
4. Enroll the operator-approved 13 Windows `D:/Code` repos (`AInishinaabe`, `all-these-politicians-suck`, `CaiD`, `comfyui-orchestration`, `goal-first-trillion`, `inference-mastery`, `job-erator`, `lastadwall-dot-com`, `nbiish-static-cloudflare`, `tts-cli`, `webdork-mcp`, plus live worktrees `lr-vision` and `up-to-code-mi-wexford-cadillac`) into rules tooling on the Windows machine while skipping backups (`hermes-agent-backup-*`), broken worktrees, upstream `stable-diffusion.cpp`, and leaving macOS at its current 28 enrolled repos and PR #100 untouched.

## Threat Model & Constraints

- `src/deploy_rules_sync.sh` deploys `.agents/bin/ainish-rules-sync` into every consumer repository and runs from git hooks; any syntax error or bashism in the `/bin/sh` template breaks auto-sync across macOS, Linux, WSL, and Windows Git Bash.
- Keep `AGENTS.md` untouched (`160/160` lines).
- Do not touch PR #100 (`feat/tailremote-skill`) or its worktree.
- Do not self-merge the PR without explicit operator approval.

## Clarifications Ledger

- **A1 (Operator confirmed 2026-12-30):** Enroll all 11 active standalone `nbiish` repos in `D:/Code` + 2 live worktrees with old manifests (`lr-vision`, `up-to-code-mi-wexford-cadillac`); skip backups, broken worktrees, and upstream `stable-diffusion.cpp`.
- **A2 (Operator confirmed 2026-12-30):** Keep macOS at its current 28 enrolled repos; only enroll the selected Windows `D:/Code` repos.

## Todos

- [x] **W1:** Harden `src/deploy_rules_sync.sh` (fd 3 registry loops + `</dev/null` + CRLF/last-line safety, POSIX `resolve_src()` + `AINISH_SOURCE_REPO` + `AINISH_RULES_SYNC_STRICT=1`, upgrade trigger, `UNREADABLE` check, `rules_doctor` `source_opsec_ci_sha256` parity).
- [x] **W2:** Add targeted regression tests in `scripts/test-pqc-dist.sh` (stdin-draining refresher test, CRLF/no-EOF-newline registry test, `resolve_src` cross-env translation + strict mode, `sh -n` + `bash -n`).
- [x] **W3:** Record SIM `P8` via `ainish-context sim-append`, ML-DSA-65 sign via `ainish-context sim-sign`, mark `2026-12-25-23-windows-rules-sync-all-skip.md` resolved, and update task/COMMS/memory records.
- [x] **W4:** Enroll the 13 selected Windows `D:/Code` repos on the Windows machine (`wsl-94gb` + `windows-128gb`) and verify `--rules-status` read-back (`CURRENT`). (Closed on PR #101 merge `7f0d75c58`.)
- [x] **W5:** Verify all local gates (`test-pqc-dist.sh`, `unittest`, `sim-validate --require-signed`, `context-verify`, `bench-context.py --compare-baseline`, `security_gate.py`, `opsec-gate.mjs`), push, open PR, and watch CI until 100% green. (Merged PR #101 at `7f0d75c58`, 2026-12-31T00:11:38Z.)
