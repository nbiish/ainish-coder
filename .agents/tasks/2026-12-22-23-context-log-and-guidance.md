# Task: Add gitignored daily `.agents/context-log/` and agent usage articulation

- status: done
- verification: AGENTS.md 159 lines; 123/123 Python tests passed; test-pqc-dist.sh 0 failures; live context-log + gitignore verified
- lane: context-engineering
- branch: feat/context-log-and-guidance
- worktree: ../ainish-coder-wt-ctxlog
- plan: .agents/plans/2026-12-22-23-context-log-and-guidance.md
- objective: Log every `ainish-coder --context` call as a compact, scrubbed daily CoD entry in gitignored `.agents/context-log/{YYYY-MM-DD}.md`, expose `context-log` CLI, and articulate optimal `--context` query/read patterns for every agent harness.
- scope: src/context/context_log.py, src/context/engine.py, bin/ainish-context, .gitignore, .agents/context-log/llms.txt, .agents/llms.txt, AGENTS.md, src/deploy_agents.sh, src/context/tests/test_context_log.py
