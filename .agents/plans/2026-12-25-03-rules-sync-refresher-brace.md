---
plan_format: ainish/plan/v1
slug: rules-sync-refresher-brace
date: 2026-12-25
status: implementing
branch: fix/rules-sync-refresher-brace
worktree: ../ainish-coder-wt-refresher
task_record: .agents/tasks/2026-12-25-03-rules-sync-refresher-brace.md
operator: operator
---

# Plan: Fix broken `ainish-rules-sync` refresher brace so fleet `--rules-sync --all` can run

## 1. Problem

After PR #74 merged, `ainish-coder --rules-sync --all` failed every remaining enrolled target. The generated `.agents/bin/ainish-rules-sync` is not valid POSIX `sh`: the jobs/opsec staleness clause is missing a closing brace.

## 2. Anchor Facts

- `src/deploy_rules_sync.sh:433` — `{ [ -z "$DEPLOYED_JOBS" ] || { [ -n "$CUR_JOBS" ] && [ "$CUR_JOBS" = "$DEPLOYED_JOBS" ]; }; && \` is missing `}` before `&&`.
- Live read-back: `bash -n` on a freshly deployed consumer refresher fails with `syntax error near unexpected token '&&'`.
- `ainish-coder --rules-sync --all --json` after PR #74: `summary.failed=16`, `synced=0`.

## 3. Plan

1. Close the jobs clause with `}; } && \` so the refresher parses.
2. Add a `--rules` distribution assertion that `bash -n` succeeds on the deployed refresher.
3. Re-run fleet `--rules` / `--rules-sync --all` after the fix is on the branch.

## 4. Clarifications

- **Selected:** ship as a follow-up fix PR; do not rewrite consumer `license-ci.yml` files that are not managed by ainish-coder.

## 5. Todos

- [x] Fix the missing brace in `src/deploy_rules_sync.sh`.
- [x] Assert `bash -n` on the `--rules` deployed refresher in `scripts/test-pqc-dist.sh`.
- [ ] Verify fleet sync and open the PR.

## 6. Verification

- `bash -n` on a scratch `--rules` target refresher.
- `bash scripts/test-pqc-dist.sh`
- `ainish-coder --rules-sync --all --json` no longer fails every target on refresher syntax.

## 7. Open Decisions

None.
