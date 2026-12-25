---
format: ainish/suggestion/v1
date: 2026-12-24
status: resolved
resolution: Implemented all 5 rings in feat/enterprise-owasp-security-ci (ainish-security 2026-12 OWASP/CICD pass, 29-rule SARIF OpSec gate, 40-char SHA-pinned workflows, worktree-safe non-mutating hooks, pqc-gate.py + governance templates, and read-only --security-posture).
severity: high
topic: security-skill-and-ci-hardening-gaps
anchor_paths:
  - skills-to-distribute/skills/ainish-security/SKILL.md
  - skills-to-distribute/skills/ainish-security/references/ai-and-agentic.md
  - .github/workflows/opsec-pr-gate.yml
  - .github/workflows/opsec-pr-crawler.yml
  - config/opsec-rules.json
  - src/deploy_github_actions.sh
  - src/deploy_opsec_ci.sh
---

# Verified Security Skill & Distributed CI Hardening Gaps (2026-12-24 Audit)

Full remediation is planned in `.agents/plans/2026-12-24-19-enterprise-security-owasp-ci-pipeline.md`. Key verified findings on `main` (`37996d081`):

1. **Unpinned third-party GitHub Actions inside our own distributed workflows (`CICD-SEC-8`):** `.github/workflows/opsec-pr-gate.yml:36,57,126` and `.github/workflows/opsec-pr-crawler.yml:42,99` use mutable tags (`actions/setup-node@v4`, `actions/github-script@v7`, `gitleaks/gitleaks-action@v2`), and `config/opsec-rules.json` lacks a `ci-unpinned-github-action` rule.
2. **Over-broad crawler permissions (`CICD-SEC-5`):** `.github/workflows/opsec-pr-crawler.yml:21-23` grants top-level `contents: write` / `pull-requests: write` across all jobs and triggers on every `push` to `main`.
3. **Internal contradictions & stale refs in `ainish-security`:** `SKILL.md:340` cites `LLM03 = Excessive Agency` while `references/ai-and-agentic.md:654` lists `LLM03 = Supply chain`; `SKILL.md:201-209` still references retired Hermes `elephant`/`goldfish` `<CONTEXT_INJECTION>` sections; OWASP Top 10:2025 (`A01–A10`), API Top 10 (`API1–10`), and CI/CD Top 10 (`CICD-SEC-1–10`) are missing.
4. **JS/TS-only code-security rules in `config/opsec-rules.json`:** Missing Python `shell=True`/`pickle`/`yaml.load`, SQL string interpolation (`A05:2025`), Python/Go/Rust TLS bypass (`A04:2025`), Trojan Source bidi checks, fail-open security catches (`A10:2025`), and SARIF 2.1.0 output.
5. **Legacy worktree-broken mutating hooks in `src/deploy_github_actions.sh`:** Lines `27-31,150,178-280` disable `codeql.yml`/`zap-scan.yml`/`pqc-audit.yml`, write `.git/hooks/` directly (breaking git worktrees instead of using `git-common-dir`), auto-mutate files in `pre-commit`, and recommend `Read and write` default workflow permissions.
