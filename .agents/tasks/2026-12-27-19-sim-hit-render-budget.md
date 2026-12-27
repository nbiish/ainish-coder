# Task: Fix SimMatch render budget, scoring inflation, and untrusted-content scrub

- status: done (branch:fix/sim-hit-render-budget; PR pending)
- evidence: post-merge verification on main @ 9be042991 found the 211-token `[sim]` block could never fit the 180-token default-route (1200x15%) or 135-token compact (900x15%) invariants cap; unit tests 23/23 (test_sim + test_index, +4 new), context-engine discover 156/156, `bash scripts/test-pqc-dist.sh` 471/471 PASS, `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD` PASS (0 active findings across 29 rules); end-to-end default route surfaces `[sim] P1` compact hit inside cap, near-miss silent, `sim.json` byte-identical.
- lane: research-harness
- branch: fix/sim-hit-render-budget
- worktree: ../ainish-coder-wt-sim-fix
- plan: .agents/plans/2026-12-27-19-sim-hit-render-budget.md
- objective: Repair two defects in PR #84's SimMatch read path found during post-merge try-out, close the untrusted-text scrub gap, fix the dist gate's HOME isolation bug exposed by the AGENTS.md hash change, and record the harness edit in SIM per AGENTS.md #8.
- findings:
  - Render budget: `render_matches` emitted a fixed ~211-token block into a 15% invariants cap of 180 (default route, 1200 tok) or 135 (compact, 900 tok), so a matched hit could never render at usual tiers prior session's end-to-end claim only held at the 2600-token fresh_orient_first tier (cap 390). Added a compact one-line tier (~59 tok) with full-record pointer, full block when cap allows.
  - Scoring inflation: `_match_score` accumulated one shared token once per field (name x3 + what x2 + files x1 = up to 6x), scoring generic near-misses 12-15 over MATCH_MIN_SCORE=2. Changed to one vote per distinct token at its highest field weight and raised MATCH_MIN_SCORE to 4; re-scored probes: true-domain 18, engine/context near-miss 4 (shared subject words, legitimate), context-harness near-miss 6, "add context menus to the gui" 3 (below threshold), unrelated 0.
  - Security: `sim_text` bypassed `scaffold.scrub_untrusted_excerpt`, unlike sibling invariants; `render_matches` now takes optional `scrub`/`flag_sink`, wired from `render_invariants_section`, so bidi/ANSI/injection cues from a PR-edited `sim.json` are stripped and flagged.
  - Dist gate isolation: the pre-upgrade legacy manifest assertion read the operator's real `~/.config/ainish-coder/targets.txt` because `AINISH_RULES_REGISTRY` is not honoured and HOME was not pinned; post-#84 AGENTS.md hash brought all real-host targets to CURRENT, failing the assertion. Pinned HOME and enrolled only MAND_TARGET for that block; restored 471/471 PASS.
- follow-up: comprehensive research + implementation review plan (companion docs lane) covering P0/P1 gaps found in the audit: unenforced AGENTS.md #8, unsigned sim.json, dormant aliases/carried_from, missing problem status/prediction scoring, SIM.md drift, wrong CLI examples in docs.
