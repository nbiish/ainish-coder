---
plan_format: ainish/plan/v1
slug: github-actions-sha-comments
date: 2026-12-25
status: implementing
branch: chore/github-actions-sha-comments
worktree: ../ainish-coder-wt-actions
task_record: .agents/tasks/2026-12-25-23-github-actions-sha-comments.md
operator: operator
---

# Plan: Land Dependabot GitHub Action SHA bumps with matching version comments

## 1. Problem

Dependabot PR #80 updates nine GitHub Action SHAs, but CI fails zizmor `ref-version-mismatch` and several comments still name the previous major. The operator asked to merge remaining work to `main` and distribute it. Merging #80 as-is would ship lying pins into every enrolled repo.

## 2. Anchor Facts

- PR #80 is `UNSTABLE`; `Workflow hardening (actionlint + zizmor)` failed because `actions/dependency-review-action@bbc44d14…` is tagged `v5.0.1` while the comment still says `# v4` — established from `gh pr checks 80` and the failed job log.
- `actions/checkout@3d3c42e5…` is `v7.0.1`, not `v4.2.2`; `actions/setup-node@8fccf151…` is `v7.2.0`; `actions/github-script@3a2844b7…` is `v9.0.0`; `github/codeql-action@536ab0cf…` is `v4.39.7`; `gitleaks/gitleaks-action@e0c47f4f…` is `v3.0.0`; `actions/upload-artifact@cf430e03…` is `v7.0.2` — established from `git ls-remote` of each action repo.
- PR #80 `maintainerCanModify` is false, so the Dependabot branch cannot be patched in place — established from `gh pr view 80`.
- `--rules` copies `.github/workflows/{opsec-pr-gate,opsec-pr-crawler,security-supply-chain,security-provenance-and-posture}.yml` into enrolled repos — established from `src/deploy_opsec_ci.sh`.
- `scripts/test-pqc-dist.sh` asserts the distributed checkout pin `11bd71901bbe5b1630ceea73d27597364c9af683`.
- PR #80 CI jobs that actually ran the new majors (checkout v7, setup-node v7, github-script v9, gitleaks v3, CodeQL v4, upload-artifact v7) succeeded; only zizmor failed.

## 3. Plan

### Goals

- `main` carries the Dependabot SHA bumps with version comments that match the tagged commits.
- zizmor/actionlint pass.
- `--rules` distributes the new pins; dist test asserts the new checkout SHA.
- PR #80 is closed as superseded after this PR merges.

### Non-goals

- Rewriting workflow logic for action major upgrades beyond what CI already proved on PR #80.
- Changing Dependabot cooldown or grouping.

### Constraints and invariants

- 40-char SHA pins remain mandatory.
- Work stays in this worktree; `main` is not edited.
- No secrets in commits.

### Proposed architecture

Copy the SHA updates from PR #80, then rewrite every version comment to the tag that `git ls-remote` resolved for that SHA. Update the dist assertion. Open a replacement PR.

### Files and symbols

- `.github/workflows/*.yml` — SHA pins and version comments
- `scripts/test-pqc-dist.sh` — distributed checkout SHA assertion

### Alternatives considered

| Alternative | Why rejected |
|---|---|
| Merge PR #80 unchanged | zizmor is red; checkout comment would claim v4.2.2 for a v7.0.1 pin |
| Patch the Dependabot branch | `maintainerCanModify` is false |

### Risks and mitigations

| Risk | Mitigation |
|---|---|
| A major action bump breaks a consumer workflow after distribute | PR CI must be green, including the jobs that execute those actions, before merge |
| Dist test still asserts the old checkout SHA | Update `scripts/test-pqc-dist.sh` in the same PR |

## 4. Clarifications

### 4.1 How to land #80

- **Question:** Merge Dependabot #80 as-is, or replace it?
- **Options:** 1. Replace with a PR that keeps the SHAs and corrects comments; 2. Merge #80 and fix comments later.
- **Selected:** Replace. Fail-closed CI and honest pins win.
- **asked:** resolved from code
- **resolved by:** `gh pr view 80` (`maintainerCanModify: false`) and the zizmor failure log.

## 5. Todos

- [ ] **T1** Apply PR #80 SHA bumps and correct every version comment.
  - from: §3 | done when: every `uses:` SHA matches its comment tag | verify: `git ls-remote` vs workflow comments
- [ ] **T2** Update `scripts/test-pqc-dist.sh` checkout SHA assertion.
  - from: §3 | done when: dist test expects `3d3c42e5aac5ba805825da76410c181273ba90b1` | verify: `rg` the assertion
- [ ] **T3** Open PR, wait for green CI, merge, close #80, distribute.
  - from: §3 | done when: `main` contains the new pins and fleet `--rules-status` is current | verify: `gh pr checks` and `ainish-coder --rules-status`

## 6. Verification

- `gh pr checks` on the replacement PR — all required jobs success, including zizmor.
- `bash scripts/test-pqc-dist.sh` — pass, including the new checkout SHA assertion.
- After merge: `ainish-coder --rules-sync --all` on Mac, Windows, and WSL.

## 7. Open Decisions

None.
