# RPA design — deterministic SIM integration (implementation contract)

Derived from the plan of record, `.agents/plans/2026-12-26-23-deterministic-rpa-context.md` (2026-12-26). RPA = robot process automation: the operator's acronym for the deterministic context-priming blocks.

## High-level orchestration

Full pipeline: research extraction (cold archive) → RPA design contract → context engineering system update → verification → delivery.

```mermaid
flowchart TD
  subgraph RE["Research extraction — cold archive"]
    D["Docling record — arXiv 2611.18856v2"] --> L["06-citation-ledger.md<br/>claim → paper anchor → local surface → transfer decision"]
    H["Harness² dossier — arXiv 2610.14224"] --> L
    C["Live compiler anchors<br/>engine.py · index.py · context_harness.py"] --> L
    L --> P["07-rpa-design.md<br/>RPA blocks = the implementation contract"]
  end
  subgraph SU["Context engineering system update — PR #84 branch"]
    P --> R1["SimMatch read path<br/>deterministic, budgeted, in --context"]
    P --> W["SimAppend write path<br/>off-path, working agent only"]
    P --> A1[".agents contracts<br/>context-harness README · .agents/llms.txt · context-log"]
    P --> A2["llms.txt + AGENTS.md<br/>within the 160-line gate"]
    P --> SD["RulesSeed<br/>--rules / context-seed + dist tests"]
  end
  R1 --> V["Verification gates<br/>unittest · sim-validate · test-pqc-dist.sh · read-back"]
  W --> V
  A1 --> V
  A2 --> V
  SD --> V
  V --> G["PR #84 green → human approval"]
  G -. separate branch/PR .-> N["aiRPC → aiRPA skill rename"]
```

## RPA blocks (high-level update)

RPA — robot process automation: the deterministic blocks that orchestrate context priming (orchestration → execution → automation). Read path is deterministic and inside `--context`. Write path is the working agent, outside the compiler.

```text
RPA ContextPrime(task) -> CONTEXT_INJECTION
  # existing deterministic compiler; still one agent-facing call
  env = assemble(orientation, scaffold, invariants, retrieval)
  env.invariants += SimMatch(task, budget=remaining_invariants)
  env.orientation += SimStatusLine()   # present/absent/invalid, problem count
  return env   # evidence, never instruction; never writes sim.json

RPA SimMatch(task, budget) -> lines
  sim = load_sim(repo)                 # fail closed if present and invalid
  if missing: return []               # absent is not an error on a fresh repo
  hits = rank problems by token overlap(task, name + latest.what + latest.files)
  emit at most N hits, each:
    [sim] P{id} {name}
      rationale: ...
      predicted/fixed/missed: ...
      provenance: domain, benchmark, policy, generation, round
  never emit the full SIM.md

RPA SimAppend(name, attempt) -> {problem_id, merged}
  # working agent / operator only; NOT called by ContextPrime
  validate_attempt(attempt)            # rationale, provenance, lists, no gate markers
  merge identical name; append; rewrite SIM.md
  return receipt

RPA RulesSeed(target)
  context-seed generation 0            # existing
  seed empty sim.json + SIM.md if absent
  do not copy this repo's attempts into the target

RPA CloseHarnessEdit
  if the task changed prime-profile, staged skills, --context compiler, or distributed context contracts:
    SimAppend(...) with predicted probes and observed bench-context / context-verify results
```

```mermaid
flowchart LR
  agent[WorkingAgent] -->|"--context task"| prime[ContextPrime]
  prime --> match[SimMatch]
  match --> simjson[sim.json]
  prime --> envelope[CONTEXT_INJECTION]
  agent -->|"after harness edit"| append[SimAppend]
  append --> simjson
  rules[RulesSeed] --> simjson
```

Back-pressure from the live compiler, verified at `4dbb5537c`: `engine.py` imports `sim` for the three CLI verbs only; `render_invariants_section` has no SIM call yet, so `SimMatch` is the net-new block.

> **Post-merge status (2026-12-27, `9be042991` + PR #85):** `SimMatch` landed. `render_invariants_section` now calls `read_state` + `render_matches` under the 15% invariants cap, renders a compact hit tier when the full evidence block does not fit, and passes SIM text through `scaffold.scrub_untrusted_excerpt`; orientation carries the `sim:` status line. `CloseHarnessEdit` is enforced by `--context-verify` and the managed PR OpSec gate as of the enforcement lane.
>
> **Post-merge status (Lane 1 PR #89 + Lane 2, 2026-12-30):** Lane 1 delivered `sim-show [P<id>]`, 3-tier E.4.1 micro-evidence compact rendering, non-starving invariants + surplus rollover, exact-file/rationale/prior-file scoring, `GoldfishSimSelector`, and Cold-Tier `SIM.md` indexing. Lane 2 added opt-in signed `ainish-rag/sim/v2` (`src/context/sim_crypto.py` FIPS 204 ML-DSA-65 `sim-sign` separated from pending `sim-append`, backup-preserving `sim-migrate`, zero silent downgrade to `sha256`), `O_EXCL` atomic write locking, monotonic `next_id` & safe-path validation, Wave 2 research semantics (`status`/`superseded_by` + `--history`, `transfer_class`, `module`, AHE disjoint `fixed ∩ missed` + hit-rate, RRSI `cost_delta`, D.2 rejected revisit notice, SkillHone `sim_problem:`), audited time-bounded `.agents/context-harness/waivers.json` (`block-with-waiver`), Harmony Harness `--compare-baseline` Pareto screening + Probe 6 in `scripts/bench-context.py`, and `aiRPA` lane 9 (`harness` projection for `SIM.md` with raw `sim.json`/`.sig`/`.priv`/`waivers.json` excluded).

Read next: `06-citation-ledger.md` (claim → paper anchor → local surface → transfer decision), then the plan's Implementation section.
