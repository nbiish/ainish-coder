---
plan_format: ainish/plan/v1
slug: close-fleet-merge-distribute
date: 2026-12-25
status: done
branch: docs/close-fleet-merge-distribute
worktree: ../ainish-coder-wt-close
task_record: .agents/tasks/2026-12-25-23-close-fleet-merge-distribute.md
operator: operator
---

# Plan: Record merge, fleet distribution, and leftover findings

## 1. Problem

The operator asked to merge remaining work to `main` and distribute it to enrolled repos on this Mac and the Windows machine. The code and pins are already on `main`; the coordination records still describe the work as in flight.

## 2. Anchor Facts

- `origin/main` is `056e87f87` after PRs #75–#79 and #82; no open PRs remain — established from `gh pr list` and `git rev-parse origin/main`.
- Mac `--rules-status`: 18 current, 0 stale, 3 missing — established from `ainish-coder --rules-status`.
- Windows `--rules-status`: 4 current, 0 stale, 2 missing — established over SSH.
- WSL `--rules-status`: 6 current, 0 stale, 1 missing — established over SSH.
- `--machine-sync --both` delivered git refs, but federation CoD receive from `windows-128gb` failed on a non-canonical stamp in `2026-11-25.md`.
- Windows `--rules-sync --all` did not refresh every registered live target in one pass; `lr-reasoning-policy` needed an explicit `--rules-sync`.

## 3. Plan

Tick completed plan todos, mark task records done with read-back evidence, append COMMS, and file leftover findings as suggestions.

## 4. Clarifications

None. This is a records close after verified merge and distribution.

## 5. Todos

- [x] **T1** Close the action-pin and refresher task/plan records with evidence.
- [x] **T2** Append COMMS and memory; file leftover suggestions.

## 6. Verification

- Records on this branch name `056e87f87`, fleet CURRENT counts, and the two leftover findings.

## 7. Open Decisions

None.
