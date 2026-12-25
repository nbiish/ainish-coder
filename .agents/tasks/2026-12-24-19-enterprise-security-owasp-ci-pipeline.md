# Task: Fortune-500 Enterprise OWASP Security Skill & Distributed CI/OpSec/Worktree Pipeline

- status: done
- verification: 137/137 Python tests; 6/6 opsec-ci.test.mjs; 468/468 test-pqc-dist.sh; bin/security_gate.py PASS; opsec-gate --pr PASS (0/29) + SARIF 2.1.0; actionlint+shellcheck 0; zizmor medium+ 0; scratch `--rules` deploy ships SHA-pinned workflows, pqc-gate.py, check_cargo_audit.py, 29-rule book, SECURITY.md/CODEOWNERS/dependabot; PR #74 CI green on `c79411fb8` (guard, OpSec, gitleaks, PQC, cargo-audit, dependency-review, CodeQL, actionlint+zizmor)
- lane: security-ci
- branch: feat/enterprise-owasp-security-ci
- worktree: ../ainish-coder-wt-sec-ci
- plan: .agents/plans/2026-12-24-19-enterprise-security-owasp-ci-pipeline.md
- objective: Upgrade distributed `ainish-security` skill (OWASP Top 10:2025, API Top 10, verified LLM Top 10 2026 v1.0, ASI01-10, CICD-SEC-1-10, NIST SSDF, SLSA 1.2, OpenSSF Scorecard), expand `config/opsec-rules.json` to 29 rules + SARIF 2.1.0, SHA-pin all GitHub Actions workflows, ship auto-detecting SCA/CodeQL/Trivy/Scorecard workflows + governance templates + worktree-safe non-mutating hooks, and add read-only `ainish-coder --security-posture`.
- scope: skills-to-distribute/skills/ainish-security/, .agents/skills/ainish-security/, config/opsec-rules.json, scripts/opsec/, .github/workflows/, .github/CODEOWNERS, .github/dependabot.yml, SECURITY.md, src/templates/governance/, src/deploy_opsec_ci.sh, src/deploy_github_actions.sh, src/deploy_rules_sync.sh, src/security_posture.py, bin/ainish-coder, bin/security_gate.py, llms.txt, src/context/tests/test_security_posture.py, .agents/
