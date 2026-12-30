---
plan_format: ainish/plan/v1
slug: tailremote-skill
date: 2026-12-30
status: done
branch: feat/tailremote-skill
worktree: ../ainish-coder-wt-tailremote-skill
task_record: .agents/tasks/2026-12-30-18-tailremote-skill.md
operator: nbiish
---

# Plan: Add hardened `tailremote` distributable skill and install TailRemote on macOS

## 1. Problem

The operator wants to connect across all federated machines (`mac-18gb`, `windows-128gb`, `wsl-94gb`) with TailRemote for low-latency P2P remote desktop access, and wants the `tailremote` agent skill packaged into `ainish-coder`'s distributable skills payload so agents in any enrolled repository can install, configure, inspect, and troubleshoot TailRemote consistently without copying raw external instructions that conflict with `AGENTS.md` or `ainish-security`.

## 2. Anchor Facts

- Distributable skill packs live in `skills-to-distribute/skills/` and are enumerated live by `src/skills_selection.sh` via `AINISH_SKILLS_SOURCE_REL` defined in `src/paths.sh` — established from `src/paths.sh` and `src/skills_selection.sh`.
- Mandatory packs (`ainish-security`, `pqc-secrets`) are defined exclusively in `_skill_mandatory` in `src/skills_selection.sh`; all other non-excluded directories under `skills-to-distribute/skills/` are optional/selectable via `--skills` / `--rules` / `--skills-sync` — established from `src/skills_selection.sh` and `scripts/test-pqc-dist.sh`.
- `skills-to-distribute/skills/llms.txt` and `.agents/skills/llms.txt` must remain byte-for-byte identical, and `.agents/skills/` is capped at `<= 6` local packs — established from `scripts/test-pqc-dist.sh`.
- `src/help.sh` documents the distributable skill pack catalog under `--skills-sync` — established from `src/help.sh`.
- `skills-to-distribute/skills` is in `HARNESS_SURFACE_PATHS` in `src/context/verify.py`, so edits there require a `sim-append` record in `.agents/context-harness/sim.json` (and regenerated `.agents/context-harness/SIM.md`) to satisfy `CloseHarnessEdit` — established from `src/context/verify.py`.
- Upstream `https://tailremote.com/SKILL.md` and GitHub release `LewisOrton/tailremote` `v2.5.1` (AGPL-3.0, published `2026-12-26T20:49:43Z`) ship `TailRemote-2.5.1-arm64.dmg` (531,874 bytes, SHA-256 `872f186e9733a88fcfa41b5e506c01239c2e3f7a4322173bd8d2d197c25d3c17`) with `SHA256SUMS.txt` and Apple Developer ID signature (`Red Dawn Digital LLC`) — established from live GitHub API and `SHA256SUMS.txt` inspection.
- Local host `mac-18gb` runs macOS 27.3.1 on `arm64`, has no Tailscale binary/app installed, has Mullvad VPN disconnected, and communicates with `windows-128gb` and `wsl-94gb` on LAN — established from `sw_vers`, `uname -m`, `mullvad status`, and `~/.config/ainish-coder/machines.txt`.
- Open PR `#99` (`feat/final-multi-agent-collective-upgrade`) is an unrelated parallel topic, so this work runs in its own worktree (`feat/tailremote-skill`) off `origin/main` (`6b3ed5eb1`) — established from `gh pr list` and `.agents/federation/2026-12-30.md`.

## 3. Plan

### Goals

- Verify SHA-256 checksum and Apple Developer ID code signature of `TailRemote-2.5.1-arm64.dmg`, install `/Applications/TailRemote.app`, symlink `tailremote` on `PATH` (`~/.local/bin/tailremote`), enable Direct Network (Local LAN) mode, start and verify host health via `tailremote status`, and open the TailRemote window for macOS permission grants / QR handoff.
- Author a security-hardened `skills-to-distribute/skills/tailremote/SKILL.md` aligned with `AGENTS.md`, `ainish-security`, and `ainish-coder`'s cross-machine federation model (`--machine-sync`, `--machine-run`, `wtf-is-going-on-mcp`, `computer-use`).
- Update `skills-to-distribute/skills/llms.txt`, `.agents/skills/llms.txt` (byte-identical), `src/help.sh`, and `scripts/test-pqc-dist.sh` regression assertions.
- Record the harness edit via `ainish-context sim-append`, verify all local gates, and open a PR for operator merge approval.

### Non-goals

- Installing Tailscale on `mac-18gb` or modifying firewall/router settings — operator selected Direct Network (Local LAN only).
- Installing TailRemote on remote peers (`windows-128gb`, `wsl-94gb`) — out of scope for this request ("install TailRemote on this machine").
- Mirroring `tailremote` into `.agents/skills/` or making it mandatory — operator chose selectable distributable pack only.

### Constraints and invariants

- **Supply chain fail-closed:** Verify `TailRemote-2.5.1-arm64.dmg` against both `SHA256SUMS.txt` and the GitHub release digest, mount read-only, and verify `codesign --verify --deep --strict` + `spctl --assess` (Developer ID `Red Dawn Digital LLC`) BEFORE copying to `/Applications` or executing the binary.
- **English-only & security-first skill contract:** Override upstream `"Reply in the user's language"` with English contract alignment; forbid auto-starring, secret/token logging (`?token=`, IPs, Tailnet names), and unapproved firewall/router/Remote-Unlock/Unattended changes; preserve all technical install/verify/troubleshoot/bug-escalation workflows across macOS, Windows, and Linux Wayland.
- **Single-source selection & byte-identical index:** Do not modify `_skill_mandatory`; keep `skills-to-distribute/skills/llms.txt` and `.agents/skills/llms.txt` identical; do not touch `main`.
- **No secret leakage in logs/commits/replies:** Redact any Direct `?token=` from commits, task records, COMMS, and memories.

### Proposed architecture

1. **Host install (`mac-18gb`, outside repo):** Download `TailRemote-2.5.1-arm64.dmg` + `SHA256SUMS.txt` into a temporary directory, verify SHA-256, attach DMG read-only (`hdiutil attach -nobrowse -readonly`), verify `codesign` and `spctl`, copy `TailRemote.app` to `/Applications/TailRemote.app`, detach DMG, symlink `~/.local/bin/tailremote -> /Applications/TailRemote.app/Contents/MacOS/TailRemote`, inspect `tailremote --help`, configure Direct mode, start host, verify `tailremote status`, and open the GUI (`open -a TailRemote`).
2. **Distributable skill (`feat/tailremote-skill` worktree):** Add `skills-to-distribute/skills/tailremote/SKILL.md`, register it in `skills-to-distribute/skills/llms.txt` + `.agents/skills/llms.txt` + `src/help.sh`, add selectable-pack & index regression checks to `scripts/test-pqc-dist.sh`, and record the harness addition via `./bin/ainish-context sim-append`.

### Interfaces and data

- Local host binary: `/Applications/TailRemote.app` + `~/.local/bin/tailremote` (already on `PATH`).
- New distributable skill: `skills-to-distribute/skills/tailremote/SKILL.md` (discovered automatically by `src/skills_selection.sh`).
- Updated DOX & CLI catalog: `skills-to-distribute/skills/llms.txt`, `.agents/skills/llms.txt`, `src/help.sh`.
- Regression coverage: `scripts/test-pqc-dist.sh` (`tailremote` selectable in `skills_selection_list`, non-mandatory, indexed in `llms.txt`, security/redaction invariants present).

### Files and symbols

- `skills-to-distribute/skills/tailremote/SKILL.md` — new hardened distributable skill pack for TailRemote across macOS, Windows, and Linux Wayland + federated cross-machine integration.
- `skills-to-distribute/skills/llms.txt` — add `tailremote` selection bullet and Child DOX index row.
- `.agents/skills/llms.txt` — byte-identical mirror of `skills-to-distribute/skills/llms.txt`.
- `src/help.sh` — update pack count and add `tailremote/` line under `--skills-sync`.
- `scripts/test-pqc-dist.sh` — add regression checks asserting `tailremote` is optional/selectable, listed in `skills-to-distribute/skills/llms.txt`, and enforces checksum/signature + redaction invariants.
- `.agents/context-harness/sim.json` & `.agents/context-harness/SIM.md` — updated via `./bin/ainish-context sim-append` to record the harness skill addition cleanly.
- `.agents/plans/2026-12-30-18-tailremote-skill.md`, `.agents/tasks/2026-12-30-18-tailremote-skill.md`, `.agents/comms/2026-12-30-team.md`, `.agents/memories/2026-12-30-18-memory.md` — coordination records.

### Alternatives considered

| Alternative | Why rejected |
|---|---|
| Copy `https://tailremote.com/SKILL.md` verbatim | Violates `AGENTS.md` English-only rule, lacks `ainish-coder` federation guidance (`--machine-run`, `wtf-is-going-on-mcp`, `computer-use`), and lacks explicit security-first stop conditions for network/firewall/Remote-Unlock/token hygiene. |
| Mirror `tailremote` into `.agents/skills/tailremote/` | Operator selected distributable-only to keep `ainish-coder`'s own standing `.agents/skills/` prompt surface at 5/6 packs. |
| Make `tailremote` a mandatory pack | Not every enrolled repo needs remote desktop tooling; optional/selectable matches `wtf-is-going-on-mcp`, `computer-use`, and `browser-use`. |

### Risks and mitigations

| Risk | Mitigation |
|---|---|
| Tampered release artifact or unsigned app bundle | Fail-closed SHA-256 verification against `SHA256SUMS.txt` + GitHub digest and `codesign --verify --deep --strict` + `spctl --assess` before installing or launching. |
| Direct `?token=` leaked into git history, COMMS, or logs | Never persist raw TailRemote URLs/tokens in repo files, COMMS, memories, or task records; instruct strict `<redacted>` hygiene in the skill. |
| `skills-to-distribute/skills/llms.txt` and `.agents/skills/llms.txt` drift | Copy verbatim and verify with `cmp -s` + `bash scripts/test-pqc-dist.sh`. |
| `CloseHarnessEdit` gate blocks PR because `skills-to-distribute/skills` is a harness surface | Record via `./bin/ainish-context sim-append` and verify with `./bin/ainish-context context-verify` and `./bin/ainish-context sim-validate --json`. |

## 4. Clarifications

### 4.1 Local macOS network mode for TailRemote

- **Question:** Tailscale is not installed on this Mac (`mac-18gb`). How should TailRemote networking be configured on this machine?
- **Options:** 1. (Recommended) Local LAN only (Direct Network); 2. Remote access via Tailscale; 3. Install app and CLI only (leave unconfigured).
- **Selected:** Local LAN only (Direct Network) — enable Direct mode now with no VPN install; matches existing LAN federation with `windows-128gb` and `wsl-94gb`.
- **Trade-off accepted:** No off-LAN remote access until Tailscale (or another mesh VPN) is installed and switched on later.
- **asked:** operator

### 4.2 Packaging tier of `tailremote` skill in `ainish-coder`

- **Question:** How should the `tailremote` skill be packaged in `ainish-coder`?
- **Options:** 1. (Recommended) Selectable distributable pack only (`skills-to-distribute/skills/tailremote/`); 2. Selectable distributable pack + local mirror in `.agents/skills/tailremote/`; 3. Mandatory pack for all `--rules` targets.
- **Selected:** Selectable distributable pack only — add to `skills-to-distribute/skills/tailremote/` (toggleable via `--skills` / `--rules`, like `wtf-is-going-on-mcp` and `computer-use`).
- **Trade-off accepted:** Agents working inside `ainish-coder` itself do not auto-load `tailremote` by default (keeps local `.agents/skills/` at 5/6 packs).
- **asked:** operator

## 5. Todos

- [x] **T1** Download `TailRemote-2.5.1-arm64.dmg` + `SHA256SUMS.txt`, verify SHA-256 and Apple Developer ID signature (`codesign` + `spctl`), install `/Applications/TailRemote.app`, symlink `~/.local/bin/tailremote`, enable Direct mode, start host, verify `tailremote status`, and open TailRemote GUI.
  - from: §3, §4.1 | done when: `/Applications/TailRemote.app` verified and installed, `tailremote status` reports healthy Direct-mode host, GUI opened | verify: `codesign --verify --deep --strict /Applications/TailRemote.app && which tailremote && tailremote status`
- [x] **T2** Author hardened `skills-to-distribute/skills/tailremote/SKILL.md` with cross-platform install/verify/configure/troubleshoot/bug-escalation workflows, `ainish-security` invariants, and `ainish-coder` cross-machine federation guidance.
  - from: §3, §4.2 | done when: `skills-to-distribute/skills/tailremote/SKILL.md` exists and passes OpSec/hygiene checks | verify: `test -f skills-to-distribute/skills/tailremote/SKILL.md`
- [x] **T3** Update `skills-to-distribute/skills/llms.txt`, mirror byte-identically to `.agents/skills/llms.txt`, and update `src/help.sh` catalog.
  - from: §3 | done when: `tailremote` listed in both indexes and `src/help.sh`, and `cmp -s` succeeds | verify: `cmp -s skills-to-distribute/skills/llms.txt .agents/skills/llms.txt`
- [x] **T4** Add `tailremote` selectable-pack and security-invariant regression assertions to `scripts/test-pqc-dist.sh`.
  - from: §3 | done when: `bash scripts/test-pqc-dist.sh` exercises and passes the new assertions | verify: `bash scripts/test-pqc-dist.sh`
- [x] **T5** Record the harness edit via `./bin/ainish-context sim-append` and run full verification gates (`test-pqc-dist.sh`, `unittest`, `sim-validate`, `context-verify`, `security_gate.py`, `opsec-gate.mjs`), then commit, push, and open PR.
  - from: §2, §3 | done when: all gates pass, records closed, PR open on `feat/tailremote-skill` | verify: `./bin/ainish-context context-verify && node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD`

## 6. Verification

- `codesign --verify --deep --strict --verbose=2 /Applications/TailRemote.app && spctl --assess --type execute --verbose=4 /Applications/TailRemote.app` — valid Apple Developer ID signature (`Red Dawn Digital LLC`).
- `tailremote status` — reports running host in Direct mode on `mac-18gb`.
- `bash scripts/test-pqc-dist.sh` — 0 failures, including new `tailremote` selectable-pack & index checks.
- `python3 -m unittest discover -s src/context/tests -p 'test_*.py'` — all tests pass.
- `./bin/ainish-context sim-validate --json` — `ok: true`, `sim_md_current: true`.
- `./bin/ainish-context context-verify` — 0 blocking issues.
- `python3 bin/security_gate.py .` and `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD` — PASS with 0 findings.

## 7. Open Decisions

None.
