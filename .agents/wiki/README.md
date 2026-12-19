---
title: README
aliases: ["wiki", "index", "toc"]
tags: [ainish/wiki/index, ainish/wiki/generated]
generated: 2026-12-19T19:21:16.112644+00:00
source_commit: 05221a4
decision_source: structural
---
# ainish-coder-wt-wiki-diagrams — Knowledge & Architecture Wiki

Generated on: 2026-12-19T19:21:16.109789+00:00
Repository: `ainish-coder-wt-wiki-diagrams`

## Overview
This wiki provides a living architectural map, codebase connectivity graph, security governance framework, improvements ledger, and research foundation for `ainish-coder-wt-wiki-diagrams`. It is the curated corpus that `ainish-coder --context` compiles into `.agents/rag/wiki-graph.json` and walks as a graph — no embedding model or vector store is used.

## Wiki Table of Contents
1. **[[01-architecture|01. System Architecture]]** — Core components, subsystem boundaries, Mermaid architecture diagrams, data flow, and directory taxonomy.
2. **[[02-codebase-connections|02. Codebase Connections & Symbols]]** — Call graphs, CLI/RPC contract table, key interfaces, symbol registry, and inter-module coupling.
3. **[[03-security-and-governance|03. Security & Governance]]** — Zero-Trust mandates, Post-Quantum Cryptography (PQC), secrets hygiene, and attack surface.
4. **[[04-improvements-and-debt|04. Improvements & Technical Debt]]** — Refactoring targets, debt ledger, code hotspots, and modernizing paths.
5. **[[05-research-and-intelligence|05. Research & Intelligence]]** — Algorithmic foundations, context priming architecture, and citations.
6. **[[06-marketing-and-positioning|06. Marketing & Positioning]]** — Strategic positioning, value propositions, key differentiators, and ecosystem role.

## Diagram Authoring Guidelines (for Users & AI Agents)
Use diagrams to break complex repo work into digestible, verifiable subsystems so humans and agents coordinate from the same factual map:
1. **Verify before drawing:** Name only files, functions, CLI flags, and folders confirmed on disk in the current session. Never invent components, queues, or unverified flows.
2. **Update the generator, not just the output:** In `ainish-coder-wt-wiki-diagrams`, `generate_wiki()` in `src/context/engine.py` owns pages `01`–`06` and `README.md`. Edit the generator and re-run `ainish-coder --context-wiki-review` so diagrams survive regeneration. Never edit `ledger.md` or `ledger.sig` automatically.
3. **Keep each diagram scoped to one question:** Split into compact views (runtime flow, maintenance/data lifecycle, distribution/CI wiring) rather than one sprawling graph.
4. **Use safe, portable Mermaid syntax:** Use alphanumeric/underscore node IDs (no spaces or reserved words like `end`/`graph`), wrap labels with punctuation in double quotes, use explicit subgraph IDs (`subgraph id [Label]`), and omit hardcoded colors so light/dark themes render cleanly.
5. **Pair diagrams with a contract table:** When documenting RPC, CLI, or file boundaries, list the exact owning path, input/output shape, and fail-closed guarantee right below the diagram.
6. **Link changes to work records:** When an architecture change lands, update the owning diagram in the same PR and note the affected subsystem in `.agents/tasks/` and `.agents/comms/`.

---
*Maintained by ainish-coder Graph-First Context & Wiki Engine.*
