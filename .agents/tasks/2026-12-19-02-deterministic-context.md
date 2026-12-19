# Task: Replace Hermes context tooling with deterministic rollup

- status: done
- verification: test_context_injection.py 11/11 ok (0.434s); 48/49 across sibling suites (1 pre-existing in test_gate_ready.py); AGENTS.md 159 lines; bash -n clean; --context-consolidate --dry-run 0.611s; --context-wiki-review 0.718s (7 pages written)
- lane: context-refactor
- branch: refactor/deterministic-context
- worktree: /Users/nbiish/code/ainish-coder-wt-det-context
- plan: .agents/plans/2026-12-19-02-deterministic-context.md
- objective: Replace the Hermes/pi multi-agent context stack and 4-profile consolidation panel with a zero-LLM deterministic rollup engine and single-agent AGENTS.md guidance.
- scope: AGENTS.md, src/context/engine.py, config/context-agents/, bin/ainish-coder, src/help.sh, src/machine_sync.sh, src/deploy_rules_sync.sh, llms.txt, .agents/llms.txt, .agents/jobs/, src/context/tests/test_context_injection.py
- out_of_scope: Eighth Fire Council ceremony docs, .scrolls*, .agents/federation/, .agents/canonical/, .agents/audit/
