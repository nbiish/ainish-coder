---
title: Improvements & Technical Debt
aliases: ["improvements", "debt", "refactor"]
tags: [ainish/wiki/improvements, ainish/wiki/generated]
up: "[[README]]"
generated: 2026-12-19T19:21:16.113042+00:00
source_commit: 05221a4
decision_source: structural
---
# 04. Improvements & Technical Debt — ainish-coder-wt-wiki-diagrams

## 1. Actionable Refactor Targets
1. **Living Wiki Freshness:** Regenerate `.agents/wiki/` deterministically from repository state and recompile `.agents/rag/wiki-graph.json`.
2. **Deterministic Verification:** Ensure Python context tests, shell syntax checks, and PQC signing gates stay green across macOS, Linux, and Windows.
3. **Bounded Coordination Folders:** Roll up aged `.agents/` records deterministically into `consolidates.<period>.md` digests while preserving the three newest originals per folder.

## 3. Operator ledger
`ainish-context wiki` rewrites pages 01–06 and README.md. It never writes `.agents/wiki/ledger.md`. Append one dated line there per cycle. This section is that file, spliced in on each generation.

# Operator ledger

`ainish-rag wiki` regenerates `01`–`06` and `README.md`. It does not touch this file. Append one dated line per cycle. The generator splices this file into `04-improvements-and-debt.md`.

- [RESOLVED] 2026-10-28 Wiki pages were overwritten on every `wiki` run, so iterative notes never survived. The generator now splices this ledger into page 04.
- [RESOLVED] 2026-10-28 Psionics vault RAG records probe misses in `psionics-self-hypnosis/.agents/wiki/ledger.md` (`uv run -m tools.rag.verify`). Read that file before the next index or context-map pass.
- [RESOLVED] 2026-10-28 Verified Round 8 operator ledger signing, path redaction, and memory cross-linking.
- [RESOLVED] 2026-10-29 (d693f37) Round 9 verified HEAD SHA, ANSI scrubbing, and intoto binding.
- [RESOLVED] 2026-10-29 (7843e11) Round 10 stdin pipeline test with MAC [REDACTED:MAC]

## Related

[[01-architecture]], [[02-codebase-connections]], [[03-security-and-governance]], [[05-research-and-intelligence]], [[06-marketing-and-positioning]]
