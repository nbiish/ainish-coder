---
date: 2026-12-28
topic: Pre-merge blockers found in PR #87 and live harness signing/profile gaps
status: resolved
resolved_by: ["PR #96 (d7dfc3d02)", "PR #97 (d7151812c)", "PR #98 (6b3ed5eb1)", "PR #99 (sim-gate.py)"]
severity: high
related_prs: ["#87", "#88", "#96", "#97", "#98", "#99"]
---

# [RESOLVED] Pre-Merge Blockers in PR #87 (`feat/sim-enforcement-and-docs`) & Live Harness Gaps

All four findings below are resolved on `main`: (1) consumer CI guard landed in PR #96 and standalone `.github/scripts/opsec/sim-gate.py` in PR #99; (2) fail-closed `verify.py` + expanded `HARNESS_SURFACE_PATHS` landed in PR #96; (3) real FIPS 204 ML-DSA-65 `sim_crypto.py` + honest `AGENTS.sig` / audit-receipt verification landed in PR #98 & PR #99; (4) `prime-profile.json` v2 `section_caps` migrated in PR #97.

## 1. [CRITICAL — Fix before merging PR #87] Fleet-breaking CI command in `.github/workflows/opsec-pr-gate.yml`

- `src/deploy_opsec_ci.sh` lines 115–123 copy `.github/workflows/opsec-pr-gate.yml` verbatim into every enrolled consumer repository on `--rules` and `--rules-sync --all`.
- PR #87 adds a PR-triggered step that unconditionally executes `python3 src/context/engine.py sim-validate` and `python3 src/context/engine.py context-verify`.
- Consumer repositories do **not** vendor `src/context/engine.py`. Merging PR #87 as-is and triggering `--rules-sync --all` will cause every consumer repo's PR CI to fail with `can't open file 'src/context/engine.py'`.
- **Fix:** Guard the step (`if [ -f "src/context/engine.py" ]; then ... elif [ -f ".github/scripts/opsec/sim-gate.py" ]; then ... fi`) just like the PQC gate directly above it, and add a consumer-repo simulation test to `scripts/test-pqc-dist.sh`.

## 2. [HIGH — Fix before merging PR #87] Fail-open `git show` exception + 9 missing harness paths in `src/context/verify.py`

- In PR #87's `_check_sim_contract()`, `except (subprocess.CalledProcessError, ValueError, TypeError)` sets `new_attempts = len(_attempt_signature(data))`, silently falling open if `git show <base_ref>:...` fails on a shallow clone, invalid ref, or malformed base JSON.
- **Fix:** Distinguish "file absent at `base_ref`" (`git cat-file -e` returning non-zero when `base_ref` itself resolves) from git/parse errors (which must return `status: "block"` fail-closed).
- `HARNESS_SURFACE_PATHS` omits: `src/context/verify.py`, `src/context/evergreen.py`, `src/context/invariants.py`, `src/context/context_log.py`, `bin/ainish-context`, `src/deploy_rules_sync.sh`, `src/deploy_opsec_ci.sh`, `src/templates/llms.txt`, and `.agents/context-log/llms.txt`.

## 3. [HIGH — Wave 1 Security] Avoid hash-only verification when implementing `sim/v2` ML-DSA-65 signing

- `src/context/engine.py:8848-8872` checks `.agents/canonical/AGENTS.sig` by comparing `sig_data["sha256"]` against the file's SHA-256 without invoking ML-DSA-65 signature verification on the fast path.
- Any `sim/v2` detached signature verifier (PR #88 §4.1) MUST run real FIPS 204 ML-DSA-65 verification against a pinned public key via the existing `pqc-secrets` / `cryptography>=47` path, or fail closed / explicitly report unverified state (`AGENTS.md` #11: no silent downgrade).

## 4. [MEDIUM — Wave 1 Debt] Retired `elephant`/`goldfish` keys in `.agents/context-harness/prime-profile.json`

- `.agents/context-harness/prime-profile.json` and `src/context/context_harness.py` still define and validate retired v1 `section_caps` keys (`orientation`, `retrieval`, `elephant`, `goldfish`), while `src/context/engine.py` ignores `harness_settings["section_caps"]` in favor of hardcoded `CONTEXT_SECTION_CAPS`.
- Migrate `prime-profile.json` and `context_harness.py` to v2 section caps (`orientation`, `scaffold`, `invariants`, `retrieval`) in Wave 1 with backwards-compatible v1 reading.
