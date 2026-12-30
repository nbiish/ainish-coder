---
plan_format: ainish/plan/v1
slug: agents-single-main-and-hermes-cleanup
date: 2026-12-30
status: done
branch: chore/agents-single-main-and-hermes-cleanup
worktree: ../ainish-coder-wt-agents-hermes-cleanup
task_record: .agents/tasks/2026-12-30-01-agents-single-main-and-hermes-cleanup.md
operator: masters-council-approved
---

# Plan: Single-Main Iterative PR Lifecycle in AGENTS.md & Non-Deterministic Hermes Context Cleanup

## 1. Problem

Two operational defects remain on `main` (`b4f78950e`) after merging Lane 0 PR #96 and Lane 1 PR #89:
1. `AGENTS.md` (currently 160/160 lines) and `.agents/templates/worktree-merge.md` leave agents creating hanging duplicate PRs across multi-turn chats and abandoning stale worktrees (with no same-chat PR continuation rule, a contradictory pre-merge `git branch -d` sentence, no distinction between unapproved self-merge and operator-authorized merge + teardown, and no macOS `uchg` / Linux `+i` canonical unlock note).
2. Outdated **non-deterministic Hermes/pi agentic context & consolidation remnants** remain in `src/context/engine.py`, `bin/ainish-context.cmd`, `src/context/context_harness.py`, `.agents/context-harness/prime-profile.json`, and the obsolete consolidation-skills directory — while the operator explicitly requires **preserving the deterministic Elephant & Goldfish cognitive model in situ with SIM** (`src/context/verify.py`, `bin/context-packet.sh`, `bin/egm-check.sh`, `.agents/templates/egm-design.md`) and external host `hermes` CLI integrations (`src/automation_enum.py`, `src/federation_pqc.py`, `src/machine_sync.sh`, `.agents/skills/pqc-secrets/SKILL.md`, `src/context/evergreen.py`).

## 2. Anchor Facts

- Baseline `origin/main` is `b4f78950e` containing merged PR #96 (`d7dfc3d02`) and PR #89 (`b4f78950e`); Draft PR #88 is closed as superseded, and all 9 prior sibling/temp worktrees plus 7 merged local branches were swept clean — established by `gh pr view`, `git rev-parse`, and `git worktree list`.
- `AGENTS.md` is strictly capped at `<= 160` lines and checked for required contract phrases by `scripts/test-pqc-dist.sh` — established by `wc -l AGENTS.md` (160) and reading `scripts/test-pqc-dist.sh`.
- `.agents/templates/worktree-merge.md` currently prescribes local `git merge --no-ff` onto `main` instead of PR merge close-out, and omits unlocking immutable `.agents/canonical/` files (`chflags -R nouchg` / `chattr -i`) before `git worktree remove` — established by reading `.agents/templates/worktree-merge.md` and reproducing `Operation not permitted` on worktree removal.
- `src/context/engine.py` retains zero-caller dead `pi`/Hermes multi-agent runtime constants (`_PI_UNSET`, `_PI_BINARY`, `PI_BINARY_ENV`, `PI_TIMEOUT_ENV`, `PI_MODEL_IDS`, `PI_DEFAULT_MODEL`, `PI_THINKING_DEFAULT`, `PI_THINKING_IN_ROUTER`, `PI_MAX_ATTACHMENTS`, `PI_MAX_ATTACH_BYTES`, `REVIEW_MAX_TOKENS`) — established by `git grep` and direct read.
- `bin/ainish-context.cmd` checks `%LOCALAPPDATA%\hermes\bin\uv.exe` (`:uv_hermes`) even though `src/context/engine.py` is pure stdlib Python — established by reading `bin/ainish-context.cmd`.
- `src/context/context_harness.py` still holds retired v1 `CAP_KEYS` (`elephant`/`goldfish`) ignoring live `engine.py` `CONTEXT_SECTION_CAPS` (`orientation`, `scaffold`, `invariants`, `retrieval`) — established by reading `src/context/context_harness.py` and `.agents/context-harness/prime-profile.json`.
- `src/context/verify.py`, `bin/context-packet.sh`, `bin/egm-check.sh`, and `.agents/templates/egm-design.md` implement the operator-retained deterministic Elephant + Goldfish + SIM workflow — established by direct read and operator clarification.

## 3. Plan

### Threat model

**Asset:** Integrity of `main` across this repository and every consumer repository enrolled via `--rules`, plus reliability of the deterministic context compiler and Windows/macOS/Linux worktree lifecycle.
**Threats:** (1) Weakening `AGENTS.md` merge authority could allow prompt-injected unattended self-merges on unprotected branches; (2) deleting deterministic Elephant/Goldfish or external host `hermes` CLI integrations would break intentional operator workflows; (3) exceeding the 160-line `AGENTS.md` gate or removing tested assertions breaks `--rules` fleet distribution.
**Controls:** Keep unapproved/unattended self-merge strictly prohibited; require explicit operator approval before executing `gh pr merge --delete-branch` + local `main` fast-forward + worktree teardown; keep `AGENTS.md` at `<= 160` lines; touch ONLY verified dead non-deterministic Hermes/pi context & consolidation remnants while preserving Elephant/Goldfish + SIM and external host `hermes` integrations; verify with `unittest`, `bench-context.py`, `test-pqc-dist.sh`, `sim-validate`, `context-verify`, `security_gate.py`, and `opsec-gate.mjs`.

### Deliverables

1. **`AGENTS.md` (`<= 160` lines) & `.agents/templates/worktree-merge.md`:**
   - Replace `## Worktrees` + `## Git & Pull Request Protocol` with the Masters Council **Worktrees & Single-Main Iteration** + **Pull Requests & Merge Authority** contract (same-chat active PR reuse, pre-branch merged-worktree sweep, no unapproved self-merge, green-CI operator prompt, and atomic operator-approved merge + fast-forward + journal + teardown).
   - Update `.agents/templates/worktree-merge.md` to use PR merge close-out (`gh pr merge --delete-branch` + `git pull --ff-only origin main` + SHA read-back) and document unlocking immutable `.agents/canonical/` files (`chflags -R nouchg` on macOS / `chattr -i` on Linux) before `git worktree remove`.
2. **Deterministic local worktree orientation in `src/context/engine.py`:**
   - In `render_orientation_section()`, inspect local `git worktree list --porcelain` (zero network) and surface active unmerged sibling worktrees (`reuse active PR branch; avoid duplicate PRs`) vs already-merged sibling worktrees (`ready to sweep`). Emits 0 extra lines when no sibling worktrees exist.
3. **Targeted purge of dead non-deterministic Hermes/pi context & consolidation remnants (preserving Elephant + Goldfish + SIM):**
   - `git rm scripts/consolidation-skills/README.md` (retired 4-profile non-deterministic Hermes consolidation panel).
   - Remove dead zero-caller `_PI_UNSET`/`_PI_BINARY` and `PI_BINARY_ENV`..`REVIEW_MAX_TOKENS` constants from `src/context/engine.py`.
   - Remove dead `%LOCALAPPDATA%\hermes\bin\uv.exe` (`:uv_hermes`) fallback from `bin/ainish-context.cmd`.
   - Update `src/context/context_harness.py` and `.agents/context-harness/prime-profile.json`: migrate `CAP_KEYS` & `BASE_PROFILE["section_caps"]` to live `("orientation", "scaffold", "invariants", "retrieval")` (`0.15/0.25/0.15/0.45`) with backwards-compatible v1 reader mapping `elephant -> scaffold`, `goldfish -> invariants` (keeping `context_harness.py`'s full 8-marker learned-skill guard intact).
4. **Tests & Off-Compiler SIM Record:**
   - Add unit tests in `src/context/tests/test_index.py` (orientation active/merged worktree awareness + `context_harness` v2/v1-compat caps & narrowed `ACCEPTANCE_MARKERS`).
   - Add dist-gate assertions in `scripts/test-pqc-dist.sh` (`AGENTS.md` single-main/merge-authority rules, `scripts/consolidation-skills` absent, `PI_BINARY_ENV`/`PI_MODEL_IDS` absent from `engine.py`, `bin/ainish-context.cmd` free of `%LOCALAPPDATA%\hermes`).
   - Record the harness edit via `ainish-context sim-append` (`P4`) and regenerate `.agents/context-harness/SIM.md`.

## 4. Clarifications

- **Merge authority (`A1`):** Operator selected *Operator-authorized merge & full close-out* — never merge unapproved; reuse the active PR/branch across chat turns; on explicit operator approval, run `gh pr merge --delete-branch`, fast-forward local `main`, journal, and remove worktree + local branch.
- **Hermes vs. Elephant/Goldfish scope (`A2`):** Operator explicitly directed keeping the deterministic **Elephant + Goldfish + SIM** cognitive model in situ and external host `hermes` CLI integrations, while removing ONLY the outdated non-deterministic Hermes agentic context & consolidation system.

## 5. Todos

- [x] **T1** Update `AGENTS.md` (`<= 160` lines) and `.agents/templates/worktree-merge.md` with the single-main iterative PR & operator-authorized merge close-out protocol.
- [x] **T2** Remove dead non-deterministic Hermes/pi remnants (`scripts/consolidation-skills/`, dead `PI_*` constants in `src/context/engine.py`, `:uv_hermes` in `bin/ainish-context.cmd`) and migrate `src/context/context_harness.py` + `.agents/context-harness/prime-profile.json` (`section_caps` v2 w/ v1 compat).
- [x] **T3** Add local sibling-worktree awareness (active vs merged-ready-to-sweep) in `src/context/engine.py:render_orientation_section()`.
- [x] **T4** Add focused unit + dist tests, record SIM `P4` via `ainish-context sim-append`, verify all gates (`unittest`, `bench-context.py`, `test-pqc-dist.sh`, `sim-validate`, `context-verify`, `security_gate.py`, `opsec-gate`), push, and open ready PR for operator merge approval.

## 6. Verification

- `wc -l AGENTS.md` (`<= 160`)
- `python3 -m unittest discover -s src/context/tests -p 'test_*.py'`
- `python3 scripts/bench-context.py`
- `./bin/ainish-context sim-validate --json` (`ok: true`, `sim_md_current: true`)
- `./bin/ainish-context context-verify --base origin/main --json` (`blocking: []`, `sim_contract: pass`)
- `bash scripts/test-pqc-dist.sh`
- `python3 bin/security_gate.py .` & `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`
