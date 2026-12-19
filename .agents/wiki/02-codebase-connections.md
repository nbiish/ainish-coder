---
title: Codebase Connections & Symbols
aliases: ["connections", "symbols", "calls"]
tags: [ainish/wiki/connections, ainish/wiki/generated]
up: "[[README]]"
generated: 2026-12-19T19:21:16.112904+00:00
source_commit: 05221a4
decision_source: structural
---
# 02. Codebase Connections & Symbols — ainish-coder-wt-wiki-diagrams

## 1. Component Linkage & Call Graph
Codebase components in `ainish-coder-wt-wiki-diagrams` communicate across well-defined interfaces and CLI surfaces (`bin/ainish-coder`, `bin/ainish-context`, `src/context/engine.py`).

## 2. Cross-Cutting Concerns
- **PQC Secrets Decoupling:** Cryptographic operations are isolated from application logic through FIPS 203/204/205 tools (`pqc-secrets`).
- **Graph-First Knowledge Retrieval:** `.agents/wiki/*.md`, `AGENTS.md`, `llms.txt`, and `.agents/{comms,federation,memories,plans,suggestions,tasks}` are compiled into `.agents/rag/wiki-graph.json` and walked over section nodes, wikilinks, and shared vocabulary (no embedding model or vector store).
- **Rules Synchronization:** Rules, skills, and OpSec PR CI workflows propagate outward from `ainish-coder` to target repositories via `--rules` deployment.

## 3. Context CLI & Folder Interface Contract

| Surface | Owning Path / Symbol | Guarantee |
|---|---|---|
| One-call context | `src/context/engine.py` (`run_context_command`) | Zero LLM calls, zero background spawns, `mode=deterministic`, `<CONTEXT_INJECTION>` advisory envelope |
| Orientation | `src/context/engine.py` (`render_orientation_section`) | `AGENTS.md` SHA-256 digest, `gate-status.json`, branch/worktree/dirty tree, today's COMMS, newest federation CoD, newest task/plan + todo counts, other branches, compact folder census |
| Retrieval | `src/context/engine.py` (`retrieve_context`) | Graph-first over `.agents/rag/wiki-graph.json` (no vectors/embeddings), bounded excerpts with file/line pointers |
| Rollup | `src/context/engine.py` (`consolidate_folder_deterministic`) | Protects 3 newest originals per folder; preserves `[RESOLVED]` and unchecked `- [ ]` plan todos; omits `- [x]` items; fail-closed read-back verification before unlink |
| Digest curation | `src/context/engine.py` (`run_context_digest`) | `--review` read-only inventory, `--check`/`--uncheck`, fail-closed `--prune` removing only `- [x]` items |
| Wiki refresh | `src/context/engine.py` (`run_wiki_review`) | Deterministic `generate_wiki()` + `build_wiki_graph()`; never overwrites `.agents/wiki/ledger.md` or `ledger.sig` |
| Cross-machine feed | `src/federation_pqc.py` via `--machine-sync` | Gitignored, OS-locked read-only `.agents/federation/{date}.md` exchanged inside ML-KEM-768 + ML-DSA-65 + AES-256-GCM envelopes |

## Related

[[01-architecture]], [[03-security-and-governance]], [[04-improvements-and-debt]], [[05-research-and-intelligence]], [[06-marketing-and-positioning]]
