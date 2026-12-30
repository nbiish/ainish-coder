---
title: Research & Intelligence
aliases: ["research", "intelligence", "sources"]
tags: [ainish/wiki/research, ainish/wiki/generated]
up: "[[README]]"
generated: 2026-12-30T06:41:38.535903+00:00
source_commit: 6b3ed5eb1
decision_source: structural
---
# 05. Research & Intelligence — ainish-coder

## 1. Retrieval Architecture
- **Pure-Stdlib SQLite FTS5/BM25 + Symbol Graph (`src/context/index.py`):** Incrementally indexes `.agents/wiki/*.md`, `AGENTS.md`, `llms.txt`, full split `consolidates.*.md` chunks, post-`</PROTOCOL>` federation/comms, `.agents/jobs/`, staged skills, and repo-agnostic AST/regex code symbols + call/test edges at `.agents/rag/context-index.db` (automatic pure-Python BM25 fallback when FTS5 is absent).
- **3-Tier Evergreen Lifecycle (`src/context/evergreen.py`):** Separates Hot (3 newest originals + 3d federation), Warm (active invariants, gotchas, open todos/suggestions), and Cold (`Accomplished`, `[RESOLVED]`, `[STALE-REF]` dead-anchor entries, `research/` — opt-in via `--history`) so multi-year repos never decay into contradictory noise.
- **No Vector Store:** The EmbeddingGemma-2 / LanceDB subsystem was retired and deleted on 2026-11-12; zero embeddings, zero daemons, zero remote LLM calls.

## 2. Deterministic Context Compiler, Model-Floor Scaffolding & Goldfish Gate
- **One-Call Envelope v2:** `ainish-coder --context "<task>" [--profile compact|standard|deep] [--history] [--read-only]` allocates 100% of token budget across `orientation` (15%), `scaffold` (25%), `invariants_and_gotchas` (15% — live anchor-verified memory gotchas + open suggestions + matched staged skills + matched `[sim]` harness-edit memory), and `retrieval` (45%), resolving file-less conceptual queries via symbol/BM25 discovery. `--context` reads SIM; it never writes it — writes go through `ainish-context sim-append` off the compiler.
- **Model-Floor Scaffolding (`src/context/scaffold.py`):** Works across arbitrary consumer repository layouts (`git ls-files`) with 5-line IDF snippet windows, symbol outlines, reverse callers, owning tests, exact `verify:` commands, Trojan Source / prompt-injection neutralization, and reproducible `context_sha256` digests.
- **Deterministic Goldfish & Multi-Lens Collective (`src/context/verify.py`, `src/context/collective.py`):** Replaces fragile Hermes/LLM review loops with read-only `--context-verify` (plan anchor-fact verification, diff-vs-plan alignment, blast-radius/test coverage, DOX freshness, live memory gotchas, audited `waivers.json`, GTS/hygiene), multi-lens `--context-review-packet --phase <brainstorm|review|drift> --lens <...>` realizing Google EGM's 7 read-only personas + Domas Security Auditor + Nine Canonical Masters + `GoldfishSimSelector`, deterministic `--context-drift` (EGM Drift Report), and `--context-synthesis-check` (enforcing `Blocker/Major/Nit` + explicit `## Preserved Dissent`).
- **Signed Self-Improvement Memory (`src/context/sim.py`, `src/context/sim_crypto.py`):** Realizes `arXiv:2611.18856v2` (SIM/CRSI, Table 8 transfer taxonomy, E.4.1 micro-evidence, F.2–F.6) and `arXiv:2604.14004` (abstract-only cross-repo promotion via `sim-promote-lesson`) with `O_EXCL` write locking, separate working-agent `sim-append` vs operator FIPS 204 ML-DSA-65 `sim-sign` (zero silent `sha256` downgrade), SkillHone `sim_problem:` staged-skill lineage, `aiRPA` lane 9 read-only `SIM.md` projection, and consumer-repo stdlib `sim-gate.py`.
- **Guarded Workflow Transitions & Commitment-Conflict Monitor (`src/context/invariants.py`):** Grounded in **SOTERIA** (He, Desai, Malik, Gupta — Princeton & Snowflake, Nov 2026) and **OutfitterBench** (Huang, Hong, Chen, Jiao, Liu, Ye — HIT, PKU, USTC, Nov 2026). Computes `ALLOWED` vs `BLOCKED` workflow transitions with executable recovery commands and catches cross-lane double-booking conflicts.
- **Methodological Distinction (Compliance ≠ Utility):** Per SOTERIA Table 2, OutfitterBench, and Harmony Harness (`arXiv:2610.15150`), guard compliance is necessary for safety, never sufficient for correctness. `scripts/bench-context.py --compare-baseline .agents/rag/bench-baseline.json` enforces paired Pareto non-regression across Compliance/Safety, Retrieval Utility (9 frozen tasks + 7 deterministic compiler probes), and Token Efficiency offline with `AINISH_CONTEXT_LOG=off`.

## Related

[[01-architecture]], [[02-codebase-connections]], [[03-security-and-governance]], [[04-improvements-and-debt]], [[06-marketing-and-positioning]]
