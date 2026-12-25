# Task: Land GitHub Action SHA bumps with matching version comments

- status: in_progress
- lane: security-ci
- branch: chore/github-actions-sha-comments
- worktree: ../ainish-coder-wt-actions
- plan: .agents/plans/2026-12-25-23-github-actions-sha-comments.md
- objective: Replace Dependabot PR #80 with SHA pins whose version comments match the tagged commits, then distribute.
- scope: .github/workflows/, scripts/test-pqc-dist.sh, .agents/
