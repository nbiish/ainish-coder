---
title: Research & Intelligence
aliases: ["research", "intelligence", "sources"]
tags: [ainish/wiki/research, ainish/wiki/generated]
up: "[[README]]"
generated: 2026-12-23T02:54:11.882864+00:00
source_commit: f4e50fe
decision_source: structural
---
# 05. Research & Intelligence — ainish-coder

## 1. Retrieval Architecture
- **Pure-Stdlib SQLite FTS5/BM25 + Symbol Graph (`src/context/index.py`):** Incrementally indexes `.agents/wiki/*.md`, `AGENTS.md`, `llms.txt`, full split `consolidates.*.md` chunks, post-`</PROTOCOL>` federation/comms, `.agents/jobs/`, staged skills, and repo-agnostic AST/regex code symbols + call/test edges at `.agents/rag/context-index.db` (automatic pure-Python BM25 fallback when FTS5 is absent).
- **3-Tier Evergreen Lifecycle (`src/context/evergreen.py`):** Separates Hot (3 newest originals + 3d federation), Warm (active invariants, gotchas, open todos/suggestions), and Cold (`Accomplished`, `[RESOLVED]`, `[STALE-REF]` dead-anchor entries, `research/` — opt-in via `--history`) so multi-year repos never decay into contradictory noise.
- **No Vector Store:** The EmbeddingGemma-2 / LanceDB subsystem was retired and deleted on 2026-11-12; zero embeddings, zero daemons, zero remote LLM calls.

## 2. Deterministic Context Compiler, Model-Floor Scaffolding & Goldfish Gate
- **One-Call Envelope v2:** `ainish-coder --context "<task>" [--profile compact|standard|deep] [--history] [--read-only]` allocates 100% of token budget across `orientation` (15%), `scaffold` (25%), `invariants_and_gotchas` (15% — live anchor-verified memory gotchas + open suggestions + matched staged skills), and `retrieval` (45%), resolving file-less conceptual queries via symbol/BM25 discovery.
- **Model-Floor Scaffolding (`src/context/scaffold.py`):** Works across arbitrary consumer repository layouts (`git ls-files`) with 5-line IDF snippet windows, symbol outlines, reverse callers, owning tests, exact `verify:` commands, Trojan Source / prompt-injection neutralization, and reproducible `context_sha256` digests.
- **Deterministic Goldfish Verification (`src/context/verify.py`):** Replaces fragile Hermes/LLM review loops with read-only `--context-verify` (plan anchor-fact verification, diff-vs-plan alignment, blast-radius/test coverage, DOX freshness, live memory gotchas, GTS/hygiene) plus session-stripped `--context-review-packet` carrying Google EGM's 3-step stateless rubric for any harness subagent or local model.
- **Guarded Workflow Transitions & Commitment-Conflict Monitor (`src/context/invariants.py`):** Grounded in **SOTERIA** (He, Desai, Malik, Gupta — Princeton & Snowflake, Nov 2026) and **OutfitterBench** (Huang, Hong, Chen, Jiao, Liu, Ye — HIT, PKU, USTC, Nov 2026). Computes `ALLOWED` vs `BLOCKED` workflow transitions with executable recovery commands and catches cross-lane double-booking conflicts.
- **Methodological Distinction (Compliance ≠ Utility):** Per SOTERIA Table 2 and OutfitterBench, guard compliance is necessary for safety, never sufficient for correctness. `scripts/bench-context.py` evaluates Compliance/Safety, Retrieval Utility (including file-less, consolidated-memory, stale-ref, and consumer-repo probes), and Token Efficiency offline with `AINISH_CONTEXT_LOG=off`.

## Related

[[01-architecture]], [[02-codebase-connections]], [[03-security-and-governance]], [[04-improvements-and-debt]], [[06-marketing-and-positioning]]
