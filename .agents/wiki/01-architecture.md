---
title: System Architecture
aliases: ["architecture", "arch", "layout"]
tags: [ainish/wiki/architecture, ainish/wiki/generated]
up: "[[README]]"
generated: 2026-12-19T02:53:31.957902+00:00
source_commit: 7487ec6
decision_source: structural
---
# 01. System Architecture — ainish-coder-wt-det-context

## 1. Executive Summary
`ainish-coder-wt-det-context` is engineered with modular boundaries, strict separation of concerns, and reproducible deployment artifacts.

## 2. Repository Asset Distribution
- **Total Tracked Files:** 480
- **Source Code Files:** 131
- **Documentation & Notes:** 258
- **Image Assets:** 3

## 3. Communication & State
- Operations are isolated on task worktrees (`feat/*`, `fix/*`, `chore/*`).
- Inter-agent coordination is recorded in dated ledgers (`.agents/comms/{date}-team.md`),
  durable memory in hour-stamped files (`.agents/memories/{date}-{HH}-memory.md`), and
  cross-machine peer state in read-only PQC envelopes (`.agents/federation/{date}.md`).

## Related

[[02-codebase-connections]], [[03-security-and-governance]], [[04-improvements-and-debt]], [[05-research-and-intelligence]], [[06-marketing-and-positioning]]
