# Task: Fix rules-sync refresher brace

- status: done
- evidence: PR #81 merged as `579a3f33d`; later fleet sync on `056e87f87` left Mac 18 CURRENT, Windows 4 CURRENT, WSL 6 CURRENT. WSL `psionics-self-hypnosis` needed a full `--rules` rewrite because its old refresher still had the missing brace.
- lane: security-ci
- branch: fix/rules-sync-refresher-brace
- worktree: ../ainish-coder-wt-refresher
- plan: .agents/plans/2026-12-25-03-rules-sync-refresher-brace.md
- objective: Close the missing brace in the generated `ainish-rules-sync` refresher so `--rules-sync --all` can refresh enrolled repositories after PR #74.
- scope: src/deploy_rules_sync.sh, scripts/test-pqc-dist.sh, .agents/
