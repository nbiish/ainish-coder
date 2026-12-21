# Task: Deterministic model-floor context scaffold, blast-radius discovery, injection scrubber, and benchmark

- status: done
- benchmark_baseline: file=0.800 test=0.400 caller=0.600 scaffold=0.400 injection=0/3 p50=112.4ms
- benchmark_after: file=1.000 test=1.000 caller=1.000 scaffold=1.000 injection=3/3 p50=179.0ms
- tests: 114/114 passed in 3.939s
- lane: context-engineering
- branch: feat/context-scaffold-and-benchmark
- worktree: ../ainish-coder-wt-scaffold
- plan: .agents/plans/2026-12-21-01-context-scaffold-and-benchmark.md
- objective: Close the frontier-vs-local/offline model capability gap via zero-LLM deterministic scaffolding, focused snippets, caller/test discovery, prompt-injection neutralization, content-addressed context_sha256, and a reproducible benchmark suite.
- scope: src/context/scaffold.py, src/context/engine.py, scripts/bench-context.py, src/context/tests/test_scaffold.py, .agents/wiki/
