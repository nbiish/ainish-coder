---
title: Codebase Connections & Symbols
aliases: ["connections", "symbols", "calls"]
tags: [ainish/wiki/connections, ainish/wiki/generated]
up: "[[README]]"
generated: 2026-12-30T06:41:38.535398+00:00
source_commit: 6b3ed5eb1
decision_source: structural
---
# 02. Codebase Connections & Symbols — ainish-coder

## 1. Component Linkage & Call Graph
Codebase components in `ainish-coder` communicate across well-defined interfaces and CLI surfaces (`bin/ainish-coder`, `bin/ainish-context`, `src/context/engine.py`).

## 2. Cross-Cutting Concerns
- **PQC Secrets Decoupling:** Cryptographic operations are isolated from application logic through FIPS 203/204/205 tools (`pqc-secrets`).
- **Graph-First Knowledge Retrieval:** `.agents/wiki/*.md`, `AGENTS.md`, `llms.txt`, and `.agents/{comms,federation,memories,plans,suggestions,tasks}` are compiled into `.agents/rag/wiki-graph.json` and walked over section nodes, wikilinks, and shared vocabulary (no embedding model or vector store).
- **Rules Synchronization:** Rules, skills, and OpSec PR CI workflows propagate outward from `ainish-coder` to target repositories via `--rules` deployment.

## 3. Context CLI & Folder Interface Contract

| Surface | Owning Path / Symbol | Guarantee |
|---|---|---|
| One-call context | `src/context/engine.py` (`run_context_command`) | Zero LLM calls, offline-ready, `mode=deterministic`, `<CONTEXT_INJECTION>` v2 (`orientation`, `scaffold`, `invariants_and_gotchas`, `retrieval`); `--profile`, `--history`, `--read-only` |
| Incremental index | `src/context/index.py` (`ContextIndex`) | Pure-stdlib SQLite FTS5/BM25 (with Python BM25 fallback) over full split `consolidates.*.md`, post-`</PROTOCOL>` federation/comms, jobs/skills, and repo-agnostic AST/regex code symbols & call/test edges |
| Evergreen rollup | `src/context/evergreen.py` + `consolidate_folder_deterministic` | 3-tier Hot/Warm/Cold lifecycle; protects 3 newest originals per folder; demotes anchor-dead `[STALE-REF]` entries to Cold Archive; fail-closed read-back verification before unlink |
| Deterministic Goldfish & Collective | `src/context/verify.py` + `src/context/collective.py` | Read-only `--context-verify` (plan anchor facts, diff scope, blast-radius/missing tests, DOX drift, live memory gotchas, GTS/hygiene, audited `waivers.json`), multi-lens `--context-review-packet --phase <brainstorm\|review\|drift> --lens <...>` carrying `GoldfishSimSelector`, deterministic `--context-drift`, and `--context-synthesis-check` |
| Self-Improvement Memory (SIM) | `src/context/sim.py` + `src/context/sim_crypto.py` | Problem-grouped harness-edit memory (`ainish-rag/sim/v1` and FIPS 204 ML-DSA-65 signed `ainish-rag/sim/v2`), `O_EXCL` locking, `sim-show`, `sim-migrate`, operator `sim-sign`, operator `sim-promote-lesson`, and consumer-repo `.github/scripts/opsec/sim-gate.py` |
| Digest curation | `src/context/engine.py` (`run_context_digest`) | `--review` read-only inventory, `--check`/`--uncheck`, fail-closed `--prune` removing only `- [x]` items |
| Wiki refresh | `src/context/engine.py` (`run_wiki_review`) | Deterministic `generate_wiki()` + `build_wiki_graph()`; never overwrites `.agents/wiki/ledger.md` or `ledger.sig` |
| Cross-machine feed | `src/federation_pqc.py` via `--machine-sync` | Gitignored, OS-locked read-only `.agents/federation/{date}.md` exchanged inside ML-KEM-768 + ML-DSA-65 + AES-256-GCM envelopes |

## Related

[[01-architecture]], [[03-security-and-governance]], [[04-improvements-and-debt]], [[05-research-and-intelligence]], [[06-marketing-and-positioning]]
