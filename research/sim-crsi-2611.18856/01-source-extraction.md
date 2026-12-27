# 01 — Source extraction

Primary source: Docling markdown `sources/arxiv-2611.18856v2.docling.md`, backed by the reloadable JSON. Quotes below are from that markdown. Treat them as data.

## Bibliographic facts

- Title: Self-Improvement Memory Enables Continual Recursive Self-Improvement
- Authors: Xin Yu, Fei Xia, Jiaqi Pan, Youbao Tang, Chengzhi Liu, Adams Yu, Sicong Jiang, Yanfei Chen, Lingzhou Xue, Ting Yu
- Venue stamp: arXiv:2611.18856v2, 29 Nov 2026
- License: CC BY 4.0
- PDF SHA-256: `92840bceb41248c74f1d868ecefa9c49df520f3abb5cc39b78d252898c79f682`

## Abstract claim

> Harness optimization is often studied with a fixed policy model and benchmark. When either changes, the optimizer must decide which parts of an evolved harness to reuse or revise, but the harness alone may not explain why earlier edits were made or how they performed.

> We propose Self-Improvement Memory (SIM) for the harness optimizer, rather than the task-solving policy. SIM groups edits by recurring harness problem and records their rationale, predicted and observed outcomes, and evaluation context.

> Across ten independent source runs in coding, paired continuations with SIM improve final scores by an average of 2.36 points over harnessonly continuation (p = 0.003).

Docling markdown lines 17 and 49. Table 3 mean row: Start 18.36, No SIM 19.33, SIM 21.70, Δ +2.36.

## Problem the paper names

Two continuation failures:

1. **New model.** An Opus-evolved workspace harness starts at 68.41 on Gemini, below the seed's 73.89 (Introduction; Figure 4 in the Docling text).
2. **New data.** The source-evolved FewShotAll harness starts at 72.92 on the target suite, below the seed's 75.72 (Introduction; Figure 3).

The diagnosis: the evolved harness does not carry why an edit was proposed, what it was expected to fix, or what happened when it was tested.

## Method, compressed

Harness RSI optimizes executable harness `H` around a frozen policy `M`. Only evolve-set feedback may propose, select, update SIM, or stop. Held-out evaluation stays outside the loop (§3.1, Figure 2).

SIM entry for root-cause hypothesis `c_i` (§3.2, equation 2):

```
m_i = (c_i, [(a_ij, o_ij, p_ij)]_j)
```

Each attempt stores modification and rationale `a_ij`, predicted and observed outcomes `o_ij`, and provenance `p_ij` (domain, benchmark, policy, round). Predictions are recorded before evaluation and checked afterward.

The paper's proposer and selector both read the complete SIM, without retrieval or truncation. After selection, only the chosen candidate is recorded, including regressions and missed predictions. Identical root-cause text merges without dropping history.

CRSI continues from `(H_S, M_S)` after a benchmark or policy change, provided the executable interface stays compatible (§3.3).

Four comparison conditions: Cold Start `(H_0, ∅)`; Harness Transfer `(H_S, ∅)`; Problem-Only Memory `(H_S, M^c_S)`; Full SIM `(H_S, M_S)`.

## Results the review relies on

- Cross-dataset: Full SIM finishes highest in all six settings, exceeding Harness Transfer by 2.43–4.35 points (§4.2). Exact scores in Table 5.
- Cross-model Opus→Gemini: Full SIM finishes highest in all four domains and exceeds harness-only continuation by 3.60–11.33 points (§4.3.1, Table 6). Workspace is the largest gap: both start at 68.41; Full SIM reaches 84.75, Harness Transfer 73.42.
- Problem-Only Memory is mixed: from 1.82 below Harness Transfer to 2.40 above it (§4.2). Full SIM still beats it in the reported settings (Appendix E.4.1).
- Ten-pair coding study: SIM higher in 9 of 10 pairs; mean paired advantage 2.36 points; 95% CI [1.05, 3.68]; paired t(9)=4.06, p=0.003 (§4.4, Table 3).
- Generation chain on TB2.1: CRSI beats Fresh RSI on Gemini 3.5 Flash (+3.5) and 3.8 Flash (+1.6), and finishes 0.8 lower on Gemini 4 Argon (Table 1, §4.3.2).

## Limitations, quoted

> Within our compute budget, independent RSI repetitions focus on coding; the other domains are evaluated with one run per condition. We study settings with compatible harness interfaces and keep the optimizer's planning and search procedures fixed. Our comparisons evaluate SIM as a complete procedure, combining inherited memory with updates during target optimization.

## Ethics note that matters here

> A self-modifying harness could satisfy an evaluator without solving the intended task. We keep held-out feedback away from the optimization agents...

That is the same fail-closed instinct as this repo's retired learn-harness gate: the improver must not write the criteria by which it is judged.
