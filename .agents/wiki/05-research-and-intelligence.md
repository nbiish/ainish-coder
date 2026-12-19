---
title: Research & Intelligence
aliases: ["research", "intelligence", "sources"]
tags: [ainish/wiki/research, ainish/wiki/generated]
up: "[[README]]"
generated: 2026-12-19T19:21:16.113105+00:00
source_commit: 05221a4
decision_source: structural
---
# 05. Research & Intelligence — ainish-coder-wt-wiki-diagrams

## 1. Retrieval Architecture
- **Graph-First Corpus:** `.agents/wiki/*.md`, `AGENTS.md`, `llms.txt`, `.agents/{comms,federation,memories,plans,suggestions,tasks}`, `.agents/templates/`, `research/`, and staged learned skills.
- **No Vector Store:** The EmbeddingGemma-2 / LanceDB subsystem was retired and deleted on 2026-11-12; retrieval runs deterministically on the compiled wiki knowledge graph.

## 2. Single-Agent Deterministic Context & Consolidation
- **One-Call Orientation:** `ainish-coder --context "<task>"` returns deterministic orientation (`AGENTS.md` digest, git branch/worktree/status, COMMS, federation CoD, newest task/plan, folder census) plus graph-first retrieval pointers with zero LLM calls.
- **Deterministic Rollup:** `ainish-coder --context-consolidate` parses aged coordination records (beyond the 3 newest per folder) into `consolidates.<period>.md` with exact `sources:` provenance and fail-closed verification before removing originals.

## Related

[[01-architecture]], [[02-codebase-connections]], [[03-security-and-governance]], [[04-improvements-and-debt]], [[06-marketing-and-positioning]]
