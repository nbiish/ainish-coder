# `.agents/context-harness/` — the per-repo context harness

Written by `ainish-coder --rules` at generation 0. Harness-edit history is recorded off the compiler with `ainish-context sim-append`.

| File | What it is |
|---|---|
| `prime-profile.json` | Bounded retrieval tuning for this repository only. Numbers and short token lists; nothing here can execute. |
| `skills/<name>/` | STAGED skills. Reached only through `--context`, never auto-loaded. |
| `EXPERIENCE.md` | Why the live generation is what it is, with the evidence behind it. |
| `sim.json` | Self-Improvement Memory: harness problems grouped by root cause, with rationale, predicted vs observed outcomes, lifecycle status, and provenance. Canonical store (`ainish-rag/sim/v1` default; opt-in signed `ainish-rag/sim/v2`). |
| `sim.json.sig` | Detached FIPS 204 ML-DSA-65 signature over canonical `sim.json` bytes (v2 only; written solely by operator `ainish-context sim-sign`). |
| `sim-signer.mldsa65.pub` | Pinned ML-DSA-65 public key anchor for `sim.json.sig` verification (refuses silent rotation unless `--rotate-anchor`). |
| `sim.v1.backup.json` | Immutable pre-migration backup written automatically by `ainish-context sim-migrate`. |
| `waivers.json` | Optional audited `CloseHarnessEdit` waivers (`ainish-rag/sim-waivers/v1`: branch-scoped, <=14-day expiry, explicit path coverage, scrubbed reason >=16 chars). |
| `SIM.md` | Human render of `sim.json`. Generated; do not edit by hand. |
| `history/` | Every past generation, immutable. |
| `rejected/` | Proposals refused, with the condition that refused them. |

## Self-Improvement Memory

SIM records harness-edit history: why each edit was made, what it predicted, what was observed. It does not propose or select edits.

Read it through `ainish-coder --context "<task>"` — matched past edits surface as `[sim]` lines in `invariants_and_gotchas` (advisory evidence; pass `--history` to include `resolved`/`superseded`/`stale` problems), and orientation shows `sim: absent | invalid | pending | invalid_sig | unverified | N problems / M attempts`. Inspect full attempt history read-only with `ainish-context sim-show [P<id>]`. Write it only off the compiler (writes acquire an atomic `O_EXCL` `.agents/context-harness/sim.json.lock`):

    ainish-context sim-status
    ainish-context sim-show [P<id>] [--history]
    ainish-context sim-validate [--require-signed]
    # --stdin takes a {name, attempt[, status, superseded_by]} envelope (optional Wave 2 fields:
    # transfer_class, module, outcome_state, predicted_at, evaluated_at, cost_delta):
    python3 -c 'import json; print(json.dumps({"name": "root-cause hypothesis", "attempt": json.load(open("attempt.json"))}))' \
      | ainish-context sim-append --stdin

Opt-in signed `ainish-rag/sim/v2` separates working-agent appends (never read signing keys; invalidate stale `.sig` into explicit `pending` state) from authorized operator signing and abstract lesson promotion:

    ainish-context sim-migrate           # preserves sim.v1.backup.json; leaves v2 pending
    ainish-context sim-sign              # operator FIPS 204 ML-DSA-65 sign + pin anchor
    ainish-context sim-promote-lesson P5 --slug <name> --dry-run  # operator abstract skill scaffold (reused_* only)

Unsigned (`pending`), tampered (`invalid_sig`), or non-PQC-verifiable (`unverified`) v2 stores never silently downgrade to `sha256` and emit 0 `[sim]` hits until verified. Staged skills may cite optional `sim_problem: P<id>` frontmatter validated against `sim.json`. Non-behavioral harness refactors may supply a time-bounded, path-exhaustive waiver in `.agents/context-harness/waivers.json` (`ainish-rag/sim-waivers/v1`) inspected by `ainish-coder --context-verify`.

Or pass the fields directly (all flags required except optional `--missed`):

    ainish-context sim-append --name 'root-cause hypothesis' --round 1 --accepted \
      --what 'what changed' --rationale 'why' --files 'src/context/engine.py' \
      --predicted 'probe-ok' --fixed 'probe-ok' --passed 1 --total 1 \
      --domain context-compiler --benchmark 'unittest test_sim.py' \
      --policy deterministic-v2 --harness-generation 0

## Rollback in three lines

    ls .agents/context-harness/history/
    ainish-coder --context-rollback <generation>
    ainish-coder --context-status

## Revoking a promoted skill

    rm -rf .agents/skills/learned-<name>/

A promoted pack is standing prompt surface for every agent harness in this repository.
That is why the learner never promotes; only you do.
