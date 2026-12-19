---
title: System Architecture
aliases: ["architecture", "arch", "layout"]
tags: [ainish/wiki/architecture, ainish/wiki/generated]
up: "[[README]]"
generated: 2026-12-19T19:21:16.112794+00:00
source_commit: 05221a4
decision_source: structural
---
# 01. System Architecture — ainish-coder-wt-wiki-diagrams

## 1. Executive Summary
`ainish-coder-wt-wiki-diagrams` is engineered with modular boundaries, strict separation of concerns, and reproducible deployment artifacts.

## 2. Repository Asset Distribution
- **Total Tracked Files:** 481
- **Source Code Files:** 131
- **Documentation & Notes:** 260
- **Image Assets:** 3

## 3. Communication & State
- Operations are isolated on task worktrees (`feat/*`, `fix/*`, `chore/*`).
- Inter-agent coordination is recorded in dated ledgers (`.agents/comms/{date}-team.md`),
  durable memory in hour-stamped files (`.agents/memories/{date}-{HH}-memory.md`), and
  cross-machine peer state in read-only PQC envelopes (`.agents/federation/{date}.md`).

## 4. Single-Agent Runtime & Context Flow

```mermaid
flowchart TB
  subgraph contract [Governing Contract]
    AGENTS["AGENTS.md (tracked copy, <= 160 lines)"]
    CANON[".agents/canonical/AGENTS.(md, sha256, sig)"]
    AGENTS -. "ML-DSA-65 verified" .-> CANON
  end

  subgraph cli [Deterministic Context CLI]
    CALL["ainish-coder --context request"]
    BIN["bin/ainish-coder -> bin/ainish-context"]
    ENG["src/context/engine.py (run_context_command)"]
    CALL --> BIN --> ENG
  end

  subgraph pipeline [Context Assembly Pipeline]
    ROUTE["DecisionEngine.route() (strategy + budget)"]
    ORIENT["render_orientation_section()"]
    GRAPH["retrieve_context() over wiki-graph.json"]
    CENSUS["collect_folder_census() (sync fs scan)"]
    ASM["assemble_injection() + render_injection_text()"]
    ENG --> ROUTE
    ENG --> CENSUS
    ROUTE --> ORIENT
    ROUTE --> GRAPH
    ORIENT --> ASM
    GRAPH --> ASM
    CENSUS --> ASM
  end

  subgraph output [Advisory Envelope]
    ENV["CONTEXT_INJECTION (mode=deterministic)"]
  end

  subgraph agent [Single-Agent Working Loop]
    WORK["Plan, edit in worktree, verify, record, open PR"]
  end

  subgraph store [.agents Context & Knowledge Store]
    RW["Read/Write: tasks/, plans/, comms/, memories/, suggestions/"]
    FED["Read-Only: federation/ (PQC CoD via --machine-sync)"]
    WIKI["wiki/ (01-06 + signed ledger.md/ledger.sig)"]
    CACHE[".agents/rag/ (wiki-graph.json, gate-status.json)"]
    SKILLS["skills/ (ainish-security, pqc-secrets, ...)"]
  end

  AGENTS -->|"read once"| WORK
  WORK -->|"one call"| CALL
  ASM --> ENV -->|"evidence, not instruction"| WORK
  WORK -->|"direct read/write"| RW
  WORK -->|"read-only"| FED
  WORK -->|"on-demand"| SKILLS
  RW --> GRAPH
  FED --> ORIENT
  WIKI --> GRAPH
  CACHE --> GRAPH
  CENSUS --> RW
```

## 5. Deterministic Maintenance & Consolidation Flow

```mermaid
flowchart LR
  subgraph triggers [On-Demand Verbs]
    CONS["--context-consolidate [--dry-run] [--folder X]"]
    DIG["--context-digest [--review|--check|--uncheck|--prune]"]
    WREV["--context-wiki-review / --refresh-wiki"]
  end

  subgraph rollup [Deterministic Rollup]
    SCAN["folder_census() (sort by filename date+hour)"]
    KEEP["Protect 3 newest originals + llms.txt + *.live.*"]
    EXT["consolidate_folder_deterministic()"]
    WRITE["Write consolidates.period.md"]
    CHECK["_verify_digest_file() (fail-closed read-back)"]
    UNLINK["Unlink exact covered originals & superseded digests"]
    SCAN --> KEEP
    SCAN --> EXT --> WRITE --> CHECK
    CHECK -->|"pass: all sources cited"| UNLINK
    CHECK -->|"fail: delete draft, keep originals"| KEEP
  end

  subgraph wikiFlow [Wiki & Graph Refresh]
    GEN["generate_wiki() (preserves ledger.md/ledger.sig)"]
    BUILD["build_wiki_graph() -> .agents/rag/wiki-graph.json"]
    GEN --> BUILD
  end

  CONS --> SCAN
  UNLINK --> BUILD
  DIG -->|"omits/prunes only [x] items"| WRITE
  WREV --> GEN
```

## 6. Fleet Distribution & CI Wiring (`ainish-coder --rules`)

```mermaid
flowchart LR
  ROOT["ainish-coder repo (main)"] -->|"--rules / --rules-sync"| T["Target Repository"]
  T --> F1["AGENTS.md + .agents/llms.txt + .agents/comms/ + .agents/federation/"]
  T --> F2["deploy_skills (.agents/skills/: mandatory + selected)"]
  T --> F3["deploy_opsec_ci (opsec-rules.json, gitleaks.dist.toml, opsec workflows)"]
  T --> F4["deploy_rules_sync (manifest + .agents/bin/ainish-rules-sync + git hooks)"]
```

## Related

[[02-codebase-connections]], [[03-security-and-governance]], [[04-improvements-and-debt]], [[05-research-and-intelligence]], [[06-marketing-and-positioning]]
