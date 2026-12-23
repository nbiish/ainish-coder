# Task: Deterministic Context Compiler v2 (Local-Model & Long-Horizon Architecture)

- status: done
- verification: 134/134 Python tests passed; scripts/test-pqc-dist.sh 453/453 passed; scripts/bench-context.py 9/9 recall=1.000 p50=153.4ms v2_probes=3/3; AGENTS.md 159/160 lines; --context-verify PASS; opsec-gate PASS
- lane: context-engineering
- branch: feat/context-compiler-v2
- worktree: ../ainish-coder-wt-ctxv2
- plan: .agents/plans/2026-12-23-02-context-compiler-v2.md
- objective: Upgrade `ainish-coder --context` with pure-stdlib SQLite FTS5/BM25 + repo symbol indexing, 3-tier evergreen `.agents/` rollup with stale-reference pruning, local-model envelope v2 (`invariants_and_gotchas`, file-less discovery, `--profile`/`--history`/`--read-only`), deterministic Goldfish gate (`--context-verify`), and stateless review packet (`--context-review-packet`).
- scope: src/context/index.py, src/context/evergreen.py, src/context/verify.py, src/context/scaffold.py, src/context/engine.py, bin/ainish-coder, bin/ainish-context, scripts/bench-context.py, llms.txt, AGENTS.md, .agents/canonical/, .agents/llms.txt, .agents/context-log/llms.txt, .agents/wiki/, src/context/tests/
