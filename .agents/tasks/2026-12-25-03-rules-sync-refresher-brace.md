# Task: Fix rules-sync refresher brace

- status: in_progress
- lane: security-ci
- branch: fix/rules-sync-refresher-brace
- worktree: ../ainish-coder-wt-refresher
- plan: .agents/plans/2026-12-25-03-rules-sync-refresher-brace.md
- objective: Close the missing brace in the generated `ainish-rules-sync` refresher so `--rules-sync --all` can refresh enrolled repositories after PR #74.
- scope: src/deploy_rules_sync.sh, scripts/test-pqc-dist.sh, .agents/
