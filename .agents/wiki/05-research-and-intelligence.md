---
title: Research & Intelligence
aliases: ["research", "intelligence", "sources"]
tags: [ainish/wiki/research, ainish/wiki/generated]
up: "[[README]]"
generated: 2026-12-21T01:50:33.660366+00:00
source_commit: 7cf480c
decision_source: structural
---
# 05. Research & Intelligence — ainish-coder

## 1. Retrieval Architecture
- **Graph-First Corpus:** `.agents/wiki/*.md`, `AGENTS.md`, `llms.txt`, `.agents/{comms,federation,memories,plans,suggestions,tasks}`, `.agents/templates/`, `research/`, and staged learned skills.
- **No Vector Store:** The EmbeddingGemma-2 / LanceDB subsystem was retired and deleted on 2026-11-12; retrieval runs deterministically on the compiled wiki knowledge graph.

## 2. Single-Agent Deterministic Context, Model-Floor Scaffolding & Benchmark
- **One-Call Orientation:** `ainish-coder --context "<task>"` returns deterministic orientation (`AGENTS.md` digest, git branch/worktree/status, COMMS, federation CoD, newest task/plan, folder census), a task-conditioned `scaffold` (`mode`, branch guard, DOX chain, callers, owning tests, exact verify commands, checklist), and graph-first retrieval pointers with zero LLM or network calls (`offline_ready: true`).
- **Model-Floor Scaffolding (`src/context/scaffold.py`):** Raises lower-capability and offline local fallback models by resolving extensionless and extensioned repo paths, centering snippets on term-dense code lines with symbol outlines, discovering reverse callers and owning tests, neutralizing bidi/zero-width/override injection cues in retrieved text, and stamping every envelope with a reproducible `context_sha256` digest.
- **Deterministic Rollup:** `ainish-coder --context-consolidate` parses aged coordination records (beyond the 3 newest per folder) into `consolidates.<period>.md` with exact `sources:` provenance and fail-closed verification before removing originals.
- **Empirical Evaluation (`scripts/bench-context.py`):** Measures target-file recall, test/caller blast-radius recall, resolved-noise hijacks, scaffold completeness, p50/p95 latency, and prompt-injection neutralization rate offline with zero LLM calls.

## Related

[[01-architecture]], [[02-codebase-connections]], [[03-security-and-governance]], [[04-improvements-and-debt]], [[06-marketing-and-positioning]]
