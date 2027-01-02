# Task — Canonical Legal-File Exemption in Distributed OpSec/CI & Audit Suggestion Fixes

- date: 2027-01-02
- hour: 09
- status: in_progress
- branch: fix/opsec-license-exemption-and-suggestions
- plan: .agents/plans/2027-01-02-09-opsec-license-exemption-and-suggestions.md
- scope: scripts/opsec/opsec-engine.mjs, scripts/opsec/opsec-clean.mjs, scripts/opsec/opsec-ci.test.mjs, config/opsec-rules.json, src/agents_protection.sh, src/federation_pqc.py, src/context/tests/test_federation_pqc.py, scripts/test-pqc-dist.sh, llms.txt, .agents/suggestions/, .agents/plans/, .agents/tasks/, .agents/comms/, .agents/memories/, .agents/context-harness/
- compat: Strictly additive exemption for canonical root legal filenames on `privacy-opsec` rules; gitleaks and critical `secrets`/`code-security`/`ci-hardening` gates remain fail-closed everywhere, including legal files; `snapshot_canonical_contract` and `federation_pqc` fixes are backwards-compatible bug fixes; rollback via `git revert <merge-sha>`.
- budget: Zero network or LLM spend; zero added dependencies; Pareto context benchmark preserved within frozen baseline.

## Objective

Prevent distributed OpSec/gitleaks CI workflows from blocking canonical legal/license content that intentionally carries Rights Holder legal contact information across enrolled repos, while implementing the open audit suggestions (`agents_protection.sh:174` idempotent hash parse bug and `federation_pqc.py` truncated-protocol template rejection).

## Rebuild Verdict

- rebuild_verdict: no-rebuild-needed
