# Task: Add `tailremote` distributable skill & install TailRemote on macOS

- status: done
- lane: tailremote-skill
- branch: feat/tailremote-skill
- worktree: ../ainish-coder-wt-tailremote-skill
- plan: .agents/plans/2026-12-30-18-tailremote-skill.md
- scope: skills-to-distribute/skills/tailremote/SKILL.md, skills-to-distribute/skills/llms.txt, .agents/skills/llms.txt, src/help.sh, scripts/test-pqc-dist.sh, .agents/context-harness/{sim.json,SIM.md}, .agents/plans/2026-12-30-18-tailremote-skill.md, .agents/tasks/2026-12-30-18-tailremote-skill.md, .agents/comms/2026-12-30-team.md, .agents/memories/2026-12-30-18-memory.md
- objective: Verify and install TailRemote v2.5.1 in Direct Network (Local LAN) mode on `mac-18gb`, and add a security-hardened selectable `tailremote` skill pack to `skills-to-distribute/skills/` with DOX index, CLI help, regression tests, and SIM record.
- verification:
  - macOS host install: `TailRemote-2.5.1-arm64.dmg` SHA-256 verified against `SHA256SUMS.txt` and GitHub release digest (`872f186e9733a88fcfa41b5e506c01239c2e3f7a4322173bd8d2d197c25d3c17`); `codesign --verify --deep --strict` valid (`Authority=Developer ID Application: Red Dawn Digital LLC (SM85ZMALZ9)`); `spctl --assess` accepted (`Notarized Developer ID`); symlinked `~/.local/bin/tailremote`; Direct mode enabled (`port 7444`, tokens redacted); TailRemote GUI opened for macOS Screen Recording & Accessibility grants.
  - `cmp -s skills-to-distribute/skills/llms.txt .agents/skills/llms.txt` -> identical
  - `bash -n src/help.sh scripts/test-pqc-dist.sh` -> OK
  - `bash scripts/test-pqc-dist.sh` -> 501/501 PASS
  - `python3 -m unittest discover -s src/context/tests -p 'test_*.py'` -> 176/176 PASS
  - `./bin/ainish-context sim-validate --json` -> `ok: true`, 6 problems (`P1`–`P6`), `sim_md_current: true`
  - `./bin/ainish-context context-verify --plan .agents/plans/2026-12-30-18-tailremote-skill.md --base origin/main --json` -> 0 blocking
  - `python3 bin/security_gate.py .` -> PASS
  - `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD` -> PASS (0 active findings across 29 rules)
- rebuild_verdict: no-rebuild-needed
