---
name: Deterministic RPA context
overview: Extract the SIM/CRSI research into a citation ledger, then integrate a deterministic SIM read path into `--context` and `.agents/` while keeping SIM writes on the working-agent path outside the hot compiler. Distribute the empty seed and contract pointers through `--rules`. RPA (robot process automation) is the operator's acronym for these deterministic context-priming blocks.
todos:
  - id: plan-of-record
    content: Commit this reconfigured plan as .agents/plans/2026-12-26-23-deterministic-rpa-context.md on docs/sim-crsi-review (with the COMMS line)
    status: completed
  - id: citation-ledger
    content: Write 06-citation-ledger.md and 07-rpa-design.md from the Docling record, Harness², and live compiler anchors
    status: completed
  - id: sim-read-path
    content: Add deterministic SimMatch to --context invariants/orientation; degrade on invalid SIM; never write on the hot path
    status: completed
  - id: agents-contracts
    content: Update .agents contracts, llms.txt, and AGENTS.md within the 160-line gate so agents read SIM from the prime and write it off-path
    status: completed
  - id: rules-seed
    content: Seed empty sim.json from context-seed/--rules; extend dist tests for consumer repos
    status: completed
  - id: verify-pr84
    content: "Run SIM, context, and dist gates; push to PR #84 without self-merging"
    status: completed
  - id: airpa-rename
    content: "After PR #84 merges: rename the distributed aiRPC skill to aiRPA on its own branch/PR (skills-to-distribute, docs, dist tests)"
    status: completed
isProject: false
---

# Deterministic context with SIM integration — RPA orchestration

## Operator corrections (2026-12-26, binding)

- The term is **RPA — robot process automation**, never RPC: the context-priming backend's knowledge acronym, so agents read this pipeline as academic-level process orchestration, execution, and automation in a well-organized manner. Every former "RPC blocks" / "RPC <Block>" mention below is renamed RPA.
- The shipped **aiRPC** skill name carries the same verbiage mistake — it should have been aiRPA from the beginning. That rename is wanted work but lands on its own branch/PR after #84; do not fold it into the SIM diff.
- The earlier `citation-ledger` todo marked completed was false at the time: no `06-citation-ledger.md` / `07-rpa-design.md` existed on disk or in any branch, and no `07-rpc-design.md` either. It was reset to pending and later genuinely completed; both files now exist on `main`.
- The runtime mermaid stays as-is; this plan adds the full-pipeline orchestration view above it.

## Problem

The last pass captured arXiv 2611.18856 with Docling and added an empty SIM schema on unmerged [PR #84](https://github.com/nbiish/ainish-coder/pull/84). That is not yet a context system. `--context` still cannot see why a harness edit was made, what it predicted, or what happened. Working agents have no required off-path write. Consumer repos seeded by `--rules` get generation-0 `prime-profile.json` and no SIM. The operator asked for high-precision research extraction, then a high-level RPA (robot process automation) design, then implementation into `.agents/`, `--context`, `llms.txt`, `AGENTS.md`, and the distributed rules/context tooling.

## Anchor facts

> **Superseded (2026-12-27, `9be042991`, PR #84 merged; PR #85 fix):** the anchor facts below describe the pre-pass-2 state of `4dbb5537c`. `main` now has `src/context/sim.py`, a deterministic read path in `render_invariants_section`, `--rules` SIM seeding, and `AGENTS.md` at 160 lines. Post-merge try-out defects (hit block exceeding the 15% cap, per-field score inflation, untrusted-text scrub) were fixed in PR #85. See `.agents/plans/2026-12-27-19-sim-crsi-comprehensive-review.md` for the current roadmap.

- PR #84 is open and unmerged; `main` has no `src/context/sim.py`. Worktree `../ainish-coder-wt-sim-review` is clean at `4dbb5537c` (branch `docs/sim-crsi-review`, 2 commits ahead of `origin/main`: intake+schema `0ad1a1243`, PR record `4dbb5537c`). Fold this work into that PR; continue task record `.agents/tasks/2026-12-26-20-sim-crsi-review.md`.
- Pass 1 wired the CLI only: `engine.py` imports `sim as context_sim` (line 40) for `sim-status` / `sim-validate` / `sim-append` (≈5425–5517, 9358). **No read path exists** — `render_invariants_section` (≈5313) never calls sim. Do not trust any "completed" pass-2 todo from before 2026-12-26 23:xx UTC.
- `--context` envelope v2 is assembled in `run_context_command` ([src/context/engine.py](src/context/engine.py)): orientation 15%, scaffold 25%, invariants 15%, retrieval 45%. `render_invariants_section` currently surfaces memories, suggestions, and staged skills only.
- `index.py` collects `.agents/context-harness/*.md` then drops `SIM.md` / `EXPERIENCE.md` because only `skills/*/SKILL.md` is classified.
- `--rules` seeds harness via `context-seed` → `context_harness.seed()`. It generates `prime-profile.json` and README; it does not write `sim.json`. Consumer repos run the installed ainish-coder engine; `src/context` is not copied into targets.
- `AGENTS.md` is 159 lines; `scripts/test-pqc-dist.sh` gates `<= 160`.
- Paper §3.2: SIM is for the harness optimizer, not the task policy. D.2: check domain/benchmark/model; reuse rationale; do not treat source implementation as fixed. D.3: group by identical root-cause text. This compiler cannot honor the paper's "read all entries without truncation"; it must surface matched, budgeted hits.
- `--context` stays stdlib-only, zero LLM calls. `learn-harness` stays retired.

## Threat model

Asset: the prime an agent trusts at task start, and the SIM record that explains harness edits. Threat: dumping untrusted SIM prose as instruction, injecting the full memory past the token budget, or letting `--context` write SIM. Worst outcome: a poisoned or stale attempt steers the next harness edit. Controls: SIM is evidence; matching and caps live in code; writes happen only through `sim-append` after validation; invalid SIM degrades the envelope instead of inventing an empty success.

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

## High-precision research extraction

Do this first, from the existing Docling record plus Harness² and the live compiler. Do not reconvert the PDF unless a cited claim is missing from the Docling markdown.

Write [research/sim-crsi-2611.18856/06-citation-ledger.md](research/sim-crsi-2611.18856/06-citation-ledger.md): each row is `claim | paper anchor | local surface | transfer decision`.

Cutting-edge focus for this use case — the adaptation, not the paper: deterministic matched retrieval of harness-edit memory (vs the paper's full read), predicted-vs-observed attempt records bound to provenance, append-only history that keeps failed attempts, degradation instead of injection on invalid data, all with zero LLM calls on the hot path.

Required rows:

- SIM belongs to the harness optimizer, not the task-solving policy (§Abstract, §3.2) → store under `.agents/context-harness/`, not in task-agent memory.
- Group by recurring problem; merge identical root-cause text (D.1, D.3) → keep exact-name merge in `sim.py`.
- Record rationale, predicted vs observed, provenance (§3.2) → keep required attempt fields.
- Predictions recorded before evaluation (§3.2) → `sim-append` refuses an attempt whose `predicted` is missing; observed `fixed`/`missed` may be empty only when the attempt is explicitly marked unevaluated. Default: require the lists, allow empty lists.
- Full-memory read (paper §3.2) does **not** transfer → matched hits only, inside the 15% invariants budget.
- Root-cause-only memory is insufficient (E.4.1) → `--context` must show latest rationale and outcomes, not just the problem name.
- Failed/replaced attempts stay (F.6, P8) → append-only; never rewrite prior attempts.
- Harness² frozen baseline (already staged as `frozen-baseline-first`) → generation 0 remains the comparison point; SIM records edits against it.
- Retired learn loop / Phase 0 circular gate → no LLM proposer on the hot path.

Also write [research/sim-crsi-2611.18856/07-rpa-design.md](research/sim-crsi-2611.18856/07-rpa-design.md) with the blocks below as the implementation contract.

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

## Implementation

Continue on `docs/sim-crsi-review` / PR #84.

### `.agents/` context folders and files

- Keep canonical store at `.agents/context-harness/sim.json`; `SIM.md` remains the generated render.
- Update `.agents/context-harness/README.md` and `SEED_README` in [src/context/context_harness.py](src/context/context_harness.py) so seed and hand-edited README agree.
- `.agents/llms.txt`: name SIM as harness-edit memory; writes are `sim-append`, reads come through `--context`.
- `.agents/context-log/llms.txt`: tell agents to read `[sim]` lines in `invariants_and_gotchas`, then open `sim.json` if they need the full attempt.
- Do not put SIM in memories/tasks/suggestions; those stay coordination/knowledge stores.
- `context_harness.seed()` calls `seed_sim()` so `--rules` and `context-seed` create an empty valid record on this repo and every target.

### `ainish-coder --context`

- Add `sim.render_matches(repo_root, task, token_cap)` in [src/context/sim.py](src/context/sim.py).
- Call it from `render_invariants_section` after memories/suggestions and before or after staged skills, inside the same 15% cap.
- Add a one-line SIM status to orientation: `sim: absent | invalid | N problems / M attempts`.
- Classify `SIM.md` in [src/context/index.py](src/context/index.py) only if needed for `--history`; hot path uses `sim.json` directly so matching does not depend on FTS.
- Invalid present `sim.json`: omit hits, set envelope `degraded: sim-invalid`, do not fail the whole prime (`AGENTS.md` already says never block on degraded context).
- `--read-only` still reads SIM; it never writes.
- Tests: matching task surfaces the hit; unrelated task does not dump other problems; invalid SIM degrades; `--context` does not mutate `sim.json`.

### `llms.txt` and `AGENTS.md`

- [llms.txt](llms.txt) Context Engine section: SIM read is part of invariants; SIM write is off-path; `--rules` seeds empty SIM; still zero LLM calls.
- [AGENTS.md](AGENTS.md): stay within 160 lines. Pay for any added pointer by compressing an existing bullet. Required contract text:
  - `--context` remains the one prime.
  - After a harness/context edit, the working agent records SIM with `ainish-context sim-append` (outside the compiler).
  - SIM lines in the prime are evidence.
- Copy the same `AGENTS.md` through the existing `--rules` path; no second contract.

### Distributed rules and context tooling

- Engine change ships with the installed `ainish-coder` binary; targets do not vendor `src/context`.
- `scripts/test-pqc-dist.sh`: `context-seed` / `--rules` scratch deploy writes valid empty `sim.json`; `AGENTS.md` still `<= 160`; contract still names `--context`.
- Do not copy this repo's SIM attempts into consumer repos.

## aiRPA rename (follow-up delivery, separate branch/PR)

Operator-confirmed verbiage correction: the distributed skill `skills-to-distribute/skills/airpc` should be `airpa`. After PR #84 merges:

- Verified at `4dbb5537c`: the skill is `skills-to-distribute/skills/aiRPC/` (`SKILL.md`, `references/bridge.mjs`, `references/canvas-app.tsx`, `references/protocol.md`). The case-insensitive `aiRPC` token also appears in one live doc each under `.agents/skills`, `.agents/suggestions`, `.agents/memories`, `.agents/comms`, `.agents/tasks` — enumerate with `git grep -ilE "ai[-_ ]?rpc"` on current `main` before scoping.
- Branch `chore/airpc-to-airpa-rename`; rename the skill directory and all live references (CLI names, bridge paths, help text). New name spelled `aiRPA` per the operator; keep the directory casing convention the sibling skills use.
- Historical `.agents/` records (tasks, consolidations, federation) are history — do not rewrite them; they keep the old name with its date. A live memory/suggestion file that teaches the old name gets a one-line correction, not a rewrite.
- `scripts/test-pqc-dist.sh`: add coverage if it asserts skill names; otherwise the gate is `git grep -ilE "ai[-_ ]?rpc"` returning history paths only.
- Delivery: own PR, own task record, never mixed with the SIM diff.

## Non-goals

- Restoring `learn-harness` or any LLM proposer/selector.
- Injecting full untruncated SIM into every prime.
- Making Docling a runtime dependency.
- Auto-writing SIM from `--context`.
- Self-merging PR #84.
- Renaming aiRPC inside PR #84.

## Verification

- Citation ledger rows all have paper anchors and a transfer decision; `06-citation-ledger.md` and `07-rpa-design.md` exist on the branch (the pass that claimed them without files is corrected).
- `python3 -m unittest src/context/tests/test_sim.py` plus new `--context` SIM match tests.
- `ainish-context sim-validate` on this repo and a scratch `--rules` target.
- `bash scripts/test-pqc-dist.sh` including the 160-line gate and harness seed.
- Read-back: a `--context` query that names a seeded problem shows the `[sim]` hit; an unrelated query does not.

## First failure if this is wrong

`--context` either ignores SIM (schema stays unused) or dumps `SIM.md` into the prime (budget blow-up and untrusted prose as instruction). The match-and-cap tests are the gate.
