# 04 — Review

## Verdict

Keep the paper's distinction: memory belongs to the harness optimizer, not the task-solving policy. Keep the schema. Do not import the LLM outer loop into a repository that just retired it.

## What transfers

1. **The harness alone is an incomplete transfer artifact.** This repo already learned a related lesson from Harness² Figure 7: refining without a frozen baseline regresses. SIM adds the missing half: without rationale and outcomes, a later editor cannot tell which inherited mechanism still applies.
2. **Group by recurring problem, not by file or generation.** `EXPERIENCE.md` is generation-scoped. P3 in the paper keeps one diagnosis across source and target attempts, including unresolved predictions.
3. **Record predictions before evaluation.** That is the same discipline as this repo's "acceptance is code, not judgement," applied to edit claims rather than to the prime's own score.
4. **Root causes alone are not enough.** Problem-Only Memory is mixed in the paper; Full SIM is the condition that wins the matched comparisons. A diagnosis without the edit history is closer to a suggestion title than to SIM.
5. **Failed and replaced attempts stay.** P8 remains after the implementation changes. `rejected/` already keeps refusals; SIM would keep accepted-but-later-replaced attempts too.

## What does not transfer

1. **Untruncated full-memory prompting.** §3.2 says proposer and selector read all entries without retrieval or truncation. `--context` has a token budget and a deterministic hot path. Dumping SIM into every prime would violate both.
2. **LLM proposer/selector.** The paper's gains are measured inside a 10-round, 5-candidate RSI loop. This repo's loop is retired because it could not accept anything useful and because Phase 0 found a circular gate. Restoring it is a separate operator decision.
3. **Benchmark RSI as the evaluation.** Terminal-Bench, Meta-Harness classification, and workspace judges are not this system's outcome referents. Local referents remain `bench-context.py`, task records, and `--context-verify`.
4. **Cross-model score tables as product claims.** Gemini 4 Argon CRSI finishing 0.8 below Fresh RSI is a reminder that continuation is not uniformly better.

## Evidence quality

- Coding ten-pair study is the only variance estimate: 9/10, mean +2.36, p=0.003. One pair favored No SIM by 0.61.
- Other domains: one run per condition. Report those as descriptive, as the paper itself does (Appendix C.4).
- Full SIM is evaluated as a complete procedure: inherited memory plus target-stage updates. The paper does not isolate "read old SIM" from "keep writing new SIM."
- Workspace scores may reflect LLM-judge bias (Ethics Statement).
- Compatible executable interfaces are a precondition. A harness that cannot run on the target is outside CRSI.

## Architecture mismatch, stated plainly

The paper studies continual recursive self-improvement of agent harnesses. This repository's current contract is a deterministic context compiler with a frozen generation-0 profile. SIM can still be useful here as an audit record of why harness files changed. It cannot, by itself, recreate the paper's gains, because those gains come from an optimizer that reads the record while proposing and selecting edits.

## Extraction quality

Docling recovered the title, abstract numbers, §3.2 tuple, D.3 fields, and Tables 1–8. Heading levels and one equation trailer are noisy; see `sources/INTAKE.md`. The review cites Docling markdown, not an HTML scrape.
