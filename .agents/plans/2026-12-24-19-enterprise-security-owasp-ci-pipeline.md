---
plan_format: ainish/plan/v1
slug: enterprise-security-owasp-ci-pipeline
date: 2026-12-24
status: done
branch: feat/enterprise-owasp-security-ci
worktree: ../ainish-coder-wt-sec-ci
task_record: .agents/tasks/2026-12-24-19-enterprise-security-owasp-ci-pipeline.md
operator: operator
---

# Plan: Fortune-500 Enterprise Security Skill (`ainish-security`) & Distributed CI / OpSec / Worktree / Merge Security Pipeline

## 1. Problem

`ainish-coder` distributes the mandatory `ainish-security` skill (`skills-to-distribute/skills/ainish-security/`) and the PR CI OpSec/security suite (`src/deploy_opsec_ci.sh`, `src/deploy_github_actions.sh`, `.github/workflows/opsec-pr-*.yml`, `config/opsec-rules.json`, `bin/security_gate.py`) to every enrolled repository. A full standards and codebase audit on `2026-12-24` uncovered structural gaps relative to current 2025/2026 OWASP lists and Fortune-500 AppSec/DevSecOps operating standards:

1. **Standards coverage gaps & internal drift in `ainish-security`:**
   - Missing finalized **OWASP Top 10:2025 (`A01:2025–A10:2025`)** — notably new `A03:2025 Software Supply Chain Failures`, new `A10:2025 Mishandling of Exceptional Conditions` (fail-open error paths), and `SSRF` folded into `A01:2025`.
   - Missing **OWASP API Security Top 10 (`API1–API10`)** (BOLA, BOPLA, BFLA, Sensitive Business Flow Abuse, Improper Inventory, Unsafe API Consumption).
   - Missing **OWASP Top 10 CI/CD Security Risks (`CICD-SEC-1–10`)** (flow control, PPE, PBAC, 3rd-party Actions governance, artifact integrity, pipeline visibility), **OpenSSF Scorecard**, **OWASP SAMM/DSOMM**, and **SLSA 1.2 Source Track (L1–L4)**.
   - Internal contradictions inside `ainish-security`: `SKILL.md:340` cites `LLM03 = Excessive Agency` (2026 v1.0) while `references/ai-and-agentic.md:654` still lists `LLM03 = Supply chain` (2025 table); `SKILL.md:201-209` still describes retired Hermes `elephant`/`goldfish` LLM sections inside `<CONTEXT_INJECTION>` instead of Deterministic Context Compiler v2.
2. **Distributed CI / OpSec / Worktree / Merge enforcement gaps:**
   - Our own distributed workflows (`.github/workflows/opsec-pr-gate.yml:36,57,126` and `.github/workflows/opsec-pr-crawler.yml:42,99`) use **mutable version tags** (`actions/setup-node@v4`, `actions/github-script@v7`, `gitleaks/gitleaks-action@v2`) instead of immutable commit SHAs — violating `ainish-security/SKILL.md:247` and `CICD-SEC-8` / OpenSSF `Pinned-Dependencies`.
   - `.github/workflows/opsec-pr-crawler.yml:21-23` grants workflow-wide `contents: write` / `pull-requests: write` and runs on every push to `main` rather than scoping write permissions strictly to the PR-creation job.
   - `config/opsec-rules.json` (21 rules) has JS/TS-only code-security rules (`eval`, `exec` template literal, `rejectUnauthorized: false`, Node `createHash`) and lacks rules for Python dangerous calls (`shell=True`, `pickle.loads`, `yaml.load`, `os.system`), SQL interpolation (`A05:2025`), multi-language TLS bypass (`verify=False`, `InsecureSkipVerify`, `danger_accept_invalid_certs`), Trojan Source bidi overrides (`\u202a–\u202e`, `\u2066–\u2069`), unpinned GitHub Actions (`CICD-SEC-8`), AI/MCP unauthenticated `0.0.0.0` binds (`ASI02`/`ASI04`), and fail-open `except: pass` security handlers (`A10:2025`).
   - `src/deploy_github_actions.sh:27-31,150,178-280` actively disables `codeql.yml`, `zap-scan.yml`, and `pqc-audit.yml`, installs worktree-broken `.git/hooks/*` (ignoring `git rev-parse --git-common-dir`), auto-mutates files inside pre-commit (`sanitize.py` + `git add`), and instructs `Workflow permissions -> Read and write` (`CICD-SEC-5`).
   - Distributed repos lack Fortune-500 layered PR/Merge/Release gates: multi-ecosystem SCA + publish-age cooldown (`npm`/`pnpm`/`pip-audit`/`cargo-audit`/`govulncheck`/`dependency-review`), SAST + SARIF (`CodeQL` / `Semgrep OSS`), workflow static analysis (`actionlint` / `zizmor`), IaC/container scanning (`Trivy`), GitHub Rulesets / CODEOWNERS / merge-queue posture verification (`CICD-SEC-1`), SBOM v2.1 + interim CycloneDX CBOM + SLSA v1.2 + ML-DSA-65 + Cosign `>= 3.1.3` OIDC provenance (`CICD-SEC-9`), and weekly OpenSSF Scorecard monitoring.

## 2. Anchor Facts

- `skills-to-distribute/skills/ainish-security/SKILL.md:10,201-209,247,340-375` — last standards pass `2026-11-10`; §4 still names retired Hermes `elephant`/`goldfish` sections; §5 mandates SHA-pinned actions and SLSA 1.2 + SBOM v2.1; §11 lacks OWASP Top 10:2025, API Top 10, CI/CD Top 10, and OpenSSF Scorecard — established from reading `SKILL.md`.
- `skills-to-distribute/skills/ainish-security/references/ai-and-agentic.md:642-660` — contradicts `SKILL.md:340` (`LLM03 | Supply chain` vs `LLM03 = Excessive Agency`) — established from grepping `skills-to-distribute/skills/ainish-security/`.
- `.github/workflows/opsec-pr-gate.yml:36,57,126` and `.github/workflows/opsec-pr-crawler.yml:21-23,42,99` — unpinned `@v4`/`@v7`/`@v2` Actions and workflow-wide write permissions on crawler — established from reading both workflow files.
- `config/opsec-rules.json:1-480` — 21 rules total; `code-security` covers JS/TS only (`codesec-eval-or-new-function`, `codesec-tls-verify-disabled`, `codesec-shell-exec-interpolation`, `codesec-banned-classical-crypto`); `ci-hardening` has 4 rules (`pull_request_target`, script injection, `write-all`, `curl|sh`) and no unpinned-action or Trojan Source rule — established from reading `config/opsec-rules.json`.
- `src/deploy_opsec_ci.sh:122-138` vs `src/deploy_github_actions.sh:27-31,150,164-280` — `deploy_opsec_ci.sh` uses worktree-safe `_ainish_rules_target_hooks_dir`, while `deploy_github_actions.sh` overwrites `.git/hooks/` directly, disables `codeql.yml`/`zap-scan.yml`/`pqc-audit.yml`, and recommends broad workflow write permissions — established from reading both scripts.
- `bin/security_gate.py:17-57,200-241` — enforces PQC banned patterns, canonical `AGENTS.md` SHA-256, LF shell line endings, COMMS hygiene, and `.agents/skills/*/SKILL.md` frontmatter validation; currently runs only in `ainish-coder`'s `.github/workflows/security.yml` and is not bundled into consumer repos' `deploy_opsec_ci.sh` — established from reading `bin/security_gate.py` and `.github/workflows/security.yml`.
- Standards baseline verified `2026-12-24` against primary OWASP/NIST/SLSA/OpenSSF sources:
  - **OWASP Top 10:2025 (Final):** `A01` Broken Access Control (now includes SSRF), `A02` Security Misconfiguration, `A03` Software Supply Chain Failures (new), `A04` Cryptographic Failures, `A05` Injection, `A06` Insecure Design, `A07` Authentication Failures, `A08` Software or Data Integrity Failures, `A09` Security Logging and Alerting Failures, `A10` Mishandling of Exceptional Conditions (new).
  - **OWASP API Security Top 10 (2023):** `API1` BOLA, `API2` Broken Authentication, `API3` Broken Object Property Level Authorization, `API4` Unrestricted Resource Consumption, `API5` BFLA, `API6` Unrestricted Access to Sensitive Business Flows, `API7` SSRF, `API8` Security Misconfiguration, `API9` Improper Inventory Management, `API10` Unsafe Consumption of APIs.
  - **OWASP Top 10 for LLM Applications 2026 v1.0 (Final, 2026-08-03, verified against `genai.owasp.org` & `GenAI-LLM-Top10/2026/README.md`):** `LLM01` Prompt Injection (direct, indirect, tool output, memory, cross-modal), `LLM02` Sensitive Information Disclosure (incl. reasoning channel), `LLM03` Excessive Agency (up from #6), `LLM04` Supply Chain (down from #3), `LLM05` Data and Model Poisoning (down from #4; absorbs fine-tuning subversion), `LLM06` Unbounded Consumption (up from #10), `LLM07` Misinformation (up from #8), `LLM08` Hidden Context Exposure (renamed/re-scoped from System Prompt Leakage), `LLM09` Vector and Embedding Weaknesses (down from #7), `LLM10` Improper Output Handling (down from #5). Note: `references/ai-and-agentic.md:644-661` currently has 8 of 10 table rows mismatched against this final 2026 list.
  - **OWASP Top 10 for Agentic Applications 2026 (`ASI01–ASI10`):** `ASI01` Agent Goal Hijack, `ASI02` Tool Misuse & Exploitation, `ASI03` Identity & Privilege Abuse, `ASI04` Agentic Supply Chain Vulnerabilities, `ASI05` Unexpected Code Execution (RCE), `ASI06` Memory & Context Poisoning, `ASI07` Insecure Inter-Agent Communication, `ASI08` Cascading Failures, `ASI09` Human-Agent Trust Exploitation, `ASI10` Rogue Agents.
  - **OWASP Top 10 CI/CD Security Risks (`CICD-SEC-1–10`):** `1` Insufficient Flow Control, `2` Inadequate IAM, `3` Dependency Chain Abuse, `4` Poisoned Pipeline Execution (PPE), `5` Insufficient PBAC, `6` Insufficient Credential Hygiene, `7` Insecure System Configuration, `8` Ungoverned 3rd-Party Services, `9` Improper Artifact Integrity Validation, `10` Insufficient Logging & Visibility.
  - **Enterprise Governance & Supply Chain:** OWASP ASVS 5.0.0 (May 2025, 345 requirements L1–L3), OWASP Proactive Controls (2024), OWASP SAMM / DSOMM, NIST SSDF SP 800-218 v1.1 (final) + SP 800-218A (GenAI Profile; tracking v1.2 Rev 1 draft), SLSA v1.2 (Nov 2025, Build L0–L3 + Source L1–L4), OpenSSF Scorecard (17 checks), CISA/NSA SBOM Minimum Elements v2.1 + interim CycloneDX CBOM, FIPS 203/204/205 + NIST IR 8547 (final 2026-10-27) + CNSA 2.0.

## 3. Plan

### Target Fortune-500 Architecture (5 Defense-in-Depth Rings)

1. **Ring 0 — Distributed Security Contract (`skills-to-distribute/skills/ainish-security/` + `.agents/skills/ainish-security/` mirror):**
   - Update `SKILL.md` (`Standards state verified 2026-12-24`) and add §12 diff log (`What moved in the 2026-12 pass`):
     - Reconcile §4 (`<CONTEXT_INJECTION>` v2 deterministic compiler, `--context-verify`, `--context-review-packet`, removing retired Hermes `elephant`/`goldfish` text).
     - Add crisp **OWASP Top 10:2025 (`A01–A10`)** coverage (especially `A03` Supply Chain and `A10` Mishandling of Exceptional Conditions / fail-open audit rule).
     - Add **OWASP API Security Top 10 (`API1–API10`)** checklist into `references/code-and-infrastructure.md`.
     - Reconcile `references/ai-and-agentic.md` §12 table to match `OWASP LLM Top 10 2026 v1.0` verbatim (zero contradiction with `SKILL.md`) and map `ASI01–ASI10` directly to deterministic controls (`invariants.py`, `verify.py`, `opsec-gate.mjs`, `federation_pqc.py`, `pqc-secrets`).
     - Add a new focused reference: **`references/cicd-worktree-and-sdlc.md`** owning the full **Fortune-500 DevSecOps & CI/CD Security Contract** — mapping `CICD-SEC-1–10`, NIST SSDF (`PO`/`PS`/`PW`/`RV`), SLSA 1.2 Build + Source tracks, OpenSSF Scorecard 17 controls, OWASP ASVS 5.0 L1–L3 release gating, git worktree isolation & hook containment, GitHub Branch Protection / Rulesets / CODEOWNERS / Merge Queues, and emergency break-glass / incident-response procedures.
     - Refresh `references/deployable-standards.md` (`AGENTS_SECURITY.md`) so `--secure` targets receive the updated 2026-12 standard.
   - Mirror changes byte-identically to `.agents/skills/ainish-security/` (this repo's own copy).

2. **Ring 1 — Worktree-Safe Local Developer & Agent Hooks (`src/deploy_opsec_ci.sh`, `src/deploy_rules_sync.sh`, retiring mutating hooks in `src/deploy_github_actions.sh`):**
   - Consolidate all local security hooks onto `git rev-parse --git-common-dir` (100% git-worktree safe, macOS/Linux/WSL/Git Bash portable) using idempotent start/end markers:
     - **`pre-commit` (non-mutating, fail-closed, `< 1s`):** runs `opsec-gate.mjs --staged` (zero silent file rewriting), optional `gitleaks protect --staged --redact` when installed, and `ainish-coder --context-check --action commit` (blocks protected branch commits & active commitment conflicts).
     - **`commit-msg`:** existing deterministic harness-attribution trailer stripper (`AGENTS.md` #4).
     - **`pre-push` (fail-closed, `< 3s`):** runs `ainish-coder --context-verify --base origin/main` (plan anchor facts, diff hygiene, Trojan Source, missing owning tests) + `opsec-gate.mjs --pr --base origin/main --head HEAD` so bad diffs fail locally before ever touching a remote.
   - Deprecate/remove the destructive auto-mutating hook path and legacy workflow-disabling loop in `src/deploy_github_actions.sh` (route through `deploy_opsec_ci` + new enterprise CI deployer instead).

3. **Ring 2 — Expanded Deterministic OpSec & Multi-Language AppSec Rulebook (`config/opsec-rules.json` + `scripts/opsec/opsec-engine.mjs` + `bin/security_gate.py`):**
   - Expand `config/opsec-rules.json` from 21 rules to ~35 fail-closed, OWASP-mapped rules (every rule carrying `owasp` and `cwe` metadata fields and positive+negative unit tests in `scripts/opsec/opsec-ci.test.mjs`):
     - **`ci-hardening` (`CICD-SEC-4/5/7/8`):**
       - `ci-unpinned-github-action`: flags `uses: owner/repo@vX` / `@main` without a 40-char commit SHA pin (exempting local `./` actions).
       - `ci-workflow-write-top-level`: flags top-level `permissions:` granting `write` scope instead of job-scoped least privilege.
       - `ci-untrusted-checkout-in-pr-target` & `ci-script-injection-env-bypass`.
     - **`code-security` (Multi-language OWASP `A01–A10:2025` + `API1–10`):**
       - `codesec-trojan-source-bidi`: blocks Unicode bidi override / invisible control chars (`\u202a-\u202e`, `\u2066-\u2069`) across all tracked source & workflow files.
       - `codesec-python-shell-or-deser`: flags `subprocess.*shell=True`, `os.system(`, `pickle.loads(`, `yaml.load(` without `SafeLoader` (`CWE-78`/`CWE-502`).
       - `codesec-sql-string-interpolation`: flags SQL keywords inside Python f-strings / JS template literals passed to `.execute(`/`.query(` (`A05:2025` / `CWE-89`).
       - `codesec-tls-verify-disabled-multilang`: extends TLS-disable detection to Python `verify=False`, Go `InsecureSkipVerify:\s*true`, Rust `danger_accept_invalid_certs(true)` (`A04:2025` / `CWE-295`).
       - `codesec-fail-open-security-catch`: flags bare `except: pass` / `catch {}` in auth/verify/gate modules (`A10:2025` / `CWE-755`).
       - `codesec-ai-mcp-unsafe-bind`: flags unauthenticated `0.0.0.0` MCP/SSE server bindings or `--dangerously-skip-permissions` / unpinned `npx -y` inside committed configs/workflows (`ASI02`/`ASI04`).
     - **`secrets` / `privacy-opsec`:**
       - Add cloud/AI provider key patterns (Cloudflare, Stripe, Anthropic/OpenAI/GCP service-account JSON private keys, SSH private keys, PQC vault passphrase literals).
   - Add `SARIF 2.1.0` output flag (`--sarif <file>`) to `scripts/opsec/opsec-gate.mjs` so every finding uploads natively into GitHub Code Scanning / Security tab (Fortune-500 enterprise triage workflow!).
   - Distribute `bin/security_gate.py` (renamed/copied cleanly into `.github/scripts/opsec/pqc-gate.py`) via `deploy_opsec_ci.sh` so EVERY consumer repo gets PQC + canonical-contract + LF + skill-frontmatter enforcement in PR CI automatically.

4. **Ring 3 — Fortune-500 Distributed GitHub Actions CI/CD Security Suite (`src/deploy_opsec_ci.sh` + `.github/workflows/`):**
   - **Harden existing workflows first:**
     - Pin EVERY `uses:` action in `.github/workflows/opsec-pr-gate.yml`, `opsec-pr-crawler.yml`, `security.yml`, and `license-sync.yml` to immutable 40-char commit SHAs with `# vX.Y.Z` version comments.
     - Scope `opsec-pr-crawler.yml` top-level permissions to `permissions: {}` and grant `contents: write` / `pull-requests: write` ONLY on the Draft-PR job, running on `schedule` + `workflow_dispatch` (never burning write-token runs on every merge to `main`).
     - Add `actionlint` + `zizmor` job in `opsec-pr-gate.yml` whenever `.github/workflows/**` changes (`CICD-SEC-4/5/7/8`).
   - **Ship modular, auto-detecting Enterprise Security Workflows (opt-in tiering via `--rules` / `--ci-tier standard|enterprise`, zero breakage for repos without Rust/Node/Docker):**
     - **`opsec-pr-gate.yml` (Mandatory PR Gate — Merge-Blocking, `< 3 min`):**
       - `opsec-gate.mjs --pr --sarif` + SARIF upload (`security-events: write` job-scoped),
       - `gitleaks` (SHA-pinned),
       - `pqc-gate.py` (PQC banned primitives, canonical `AGENTS.md`, LF endings, skill YAML),
       - `workflow-hardening` (`actionlint` + `zizmor` on `.github/workflows/**`).
     - **`security-supply-chain.yml` (PR + Weekly — Auto-Detecting SCA, SAST, IaC & Dependency Review):**
       - GitHub `dependency-review-action` (SHA-pinned, fail on `high`/`critical` + denied licenses + publish-age check where supported),
       - Ecosystem-detected locked audits (`pip-audit`, `npm`/`pnpm audit --audit-level=high`, `cargo-audit` with fail-closed `check_cargo_audit.py` separating DB errors from real CVEs, `govulncheck`),
       - Auto-detected **CodeQL** (JS/TS, Python, Go, Rust, Actions) + optional **Semgrep OSS** (`p/owasp-top-ten`, `p/secrets`, `p/ci`) with SARIF upload,
       - Auto-detected **Trivy** (`fs` / `config`) when `Dockerfile`, `docker-compose*`, `*.tf`, or K8s YAML exist.
     - **`security-provenance-and-posture.yml` (Merge-to-Main + Release + Weekly — SLSA 1.2, SBOM/CBOM & Scorecard):**
       - Generates CycloneDX 1.6 **SBOM** (CISA/NSA Minimum Elements v2.1) + interim **CBOM** cryptographic inventory (`crypto` components from `pqc-secrets` / `ainish-context audit sbom`),
       - Emits **SLSA v1.2 Build Provenance** (`actions/attest-build-provenance`, SHA-pinned, keyless OIDC — zero long-lived tokens) and verifies ML-DSA-65 signed release manifests,
       - Runs weekly **OpenSSF Scorecard** (`ossf/scorecard-action`, SHA-pinned, SARIF upload).
   - **Ship Repository Governance Templates (`src/deploy_repo_governance.sh`, merge-safe, never clobbering custom files):**
     - `SECURITY.md` (RFC 9116 / Fortune-500 CVD policy, PQC disclosure contact, SLA response tiers),
     - `.github/CODEOWNERS` starter protecting `.github/workflows/`, `.github/scripts/`, `.agents/skills/`, `AGENTS.md`, `config/opsec-rules.json`,
     - `.github/dependabot.yml` with `cooldown` (publish-age window against 0-day supply-chain worms) + grouped security updates for `github-actions`, `npm`, `pip`, `cargo`, `gomod`.

5. **Ring 4 — Repository Posture Verifier (`ainish-coder --security-posture [--json] [--fix-dry-run]`):**
   - Pure-stdlib deterministic verifier checking a repo's live compliance against the Fortune-500 baseline (offline + optional `gh api` read-only branch-protection / ruleset check):
     - GitHub Rulesets / Branch Protection on `main`: PR required, approvals >= 1, required status checks (`opsec-gate`, `gitleaks`, `pqc-gate`, `dependency-review`), linear history / merge queue, signed commits, no force-push, no admin bypass (`CICD-SEC-1`).
     - Local worktree hook parity (`git-common-dir/hooks/{pre-commit,commit-msg,pre-push}` installed and non-mutating).
     - Workflow hygiene (`0` unpinned Actions, `0` `pull_request_target`, `0` top-level write permissions).
     - Supply-chain lockfiles pinned + publish-age cooldown configured + `SECURITY.md` + `CODEOWNERS` + `dependabot.yml` present.
     - Emits a NIST SSDF + OWASP `CICD-SEC` + OpenSSF Scorecard readiness scorecard JSON (`ainish-coder/security-posture/v1`).

### Non-goals

- Zero paid/proprietary vendor lock-in: every distributed scanner is pure stdlib (Node/Python) or free GitHub-native / CNCF / OpenSSF OSS (`gitleaks`, `CodeQL`, `Semgrep OSS`, `Trivy`, `actionlint`, `zizmor`, `Scorecard`, `dependency-review`, `pip-audit`, `cargo-audit`, `govulncheck`).
- Never silently mutate user source files inside git hooks or CI workflows.
- Never bypass branch protection, disable existing gates, or weaken `AGENTS.md` (`<= 160` lines) / PQC mandates.
- Do not hand-edit `LICENSE`.

## 4. Clarifications

### 4.1 Scope & Rollout Strategy

- **Selected:** Plan completely in `.agents/plans/` first so every standards mapping, rule ID, workflow boundary, and verification gate is reviewable before cutting implementation PRs; deliver in 3 clean atomic PRs:
  - **PR 1 (Security Skill & Rulebook):** `ainish-security` 2026-12 pass + `references/cicd-worktree-and-sdlc.md` + expanded `config/opsec-rules.json` (OWASP/CWE metadata + SARIF output + `opsec-ci.test.mjs` fail-first tests).
  - **PR 2 (Distributed CI & Worktree Hooks):** SHA-pin all workflows, scope crawler perms, unify worktree-safe `pre-commit`/`pre-push` hooks, ship `pqc-gate.py` + `security-supply-chain.yml` + `security-provenance-and-posture.yml` + governance templates (`SECURITY.md`, `CODEOWNERS`, `dependabot.yml`) via `deploy_opsec_ci.sh`, retire destructive hooks in `deploy_github_actions.sh`.
  - **PR 3 (Posture Verifier & Fleet Verification):** `ainish-coder --security-posture [--json]`, integration into `scripts/test-pqc-dist.sh`, DOX (`llms.txt`, `.agents/llms.txt`, `.agents/wiki/`), and fleet rollout via `--rules-sync --all`.
- **asked:** operator

### 4.2 Resolved Design Decisions & Failure-Mode Mitigations (2026-12-24)

- **Private-Repo SAST Licensing Fallback (resolves GHAS paywall failure mode):** Gate the `codeql` job in `security-supply-chain.yml` cleanly on `if: github.event.repository.visibility == 'public' || vars.AINISH_ENABLE_CODEQL == 'true'`. Run `opsec-gate.mjs --pr --sarif`, changed-file **Semgrep OSS** (`p/owasp-top-ten`, `p/secrets`, `p/ci`), and ecosystem locked audits (`pip-audit`/`npm audit`/`cargo-audit`/`govulncheck`) on **all** public and private repos at $0 license cost so private non-GHAS consumer repos never red-fail on licensing.
- **GitHub Rulesets Governance (resolves unattended-authority & solo-repo lockout):** Keep `ainish-coder --security-posture [--json]` strictly **read-only** by default (detecting solo-maintainer vs. multi-maintainer topology so single-owner repos are not falsely penalized for lacking a second human reviewer while still checking PR-only merges, required CI checks, signed commits, no force-push, and `CODEOWNERS`). Add `--export-ruleset <file.json>` to emit an auditable GitHub Ruleset JSON payload the operator reviews and applies explicitly (never mutating remote GitHub settings unattended).
- **Multi-Language SAST False-Positive Guard:** Scope all `codesec-*` rules strictly to production source globs (excluding `tests/**`, `**/tests/**`, `*.test.*`, `*_test.*`, `scripts/opsec/**`), support audited inline escapes (`# opsec-allow: <reason>` / `// opsec-allow: <reason>`), and require a fail-first positive + negative test pair in `scripts/opsec/opsec-ci.test.mjs` for every rule.
- **SHA-Pin Freshness vs. 0-Day Supply-Chain Exposure:** Pair mandatory 40-char SHA pinning (`ci-unpinned-github-action`) with merge-safe `.github/dependabot.yml` (`package-ecosystem: "github-actions"`, `cooldown: { default-days: 7 }`, grouped weekly PRs) so pinned actions stay patched automatically without ingesting day-0 compromised tags.
- **Worktree & Windows/WSL Hook Resilience:** Every distributed hook resolves `REPO_TOP="$(git rev-parse --show-toplevel)"`, detaches stdin (`</dev/null` to prevent WSL `SIGTTIN` stalls), installs into `$(git rev-parse --git-common-dir)/hooks`, and names missing runtimes explicitly rather than silently skipping under `AINISH_OPSEC_HOOK=strict`.
- **asked:** operator (iteration directive 2026-12-24)

## 5. Todos

- [x] **T1 (PR 1)** Reconcile `skills-to-distribute/skills/ainish-security/SKILL.md` + `references/{code-and-infrastructure,ai-and-agentic,governance-and-cryptography,deployable-standards}.md` against verified OWASP Top 10:2025, API Top 10, LLM Top 10 2026 v1.0 (fixing all 8 drifted rows in `ai-and-agentic.md:650-661`), and ASI01–ASI10; add `references/cicd-worktree-and-sdlc.md`; mirror byte-identically to `.agents/skills/ainish-security/`.
- [x] **T2 (PR 1)** Expand `config/opsec-rules.json` + `scripts/opsec/{opsec-engine,opsec-gate}.mjs` with multi-language OWASP `A01–A10:2025` / `CICD-SEC` / `ASI` / Trojan Source / unpinned-Action rules, `owasp`/`cwe` tags, `--sarif` 2.1.0 output, and fail-first positive+negative tests in `scripts/opsec/opsec-ci.test.mjs`.
- [x] **T3 (PR 2)** SHA-pin every GitHub Action in `.github/workflows/{opsec-pr-gate,opsec-pr-crawler,security,license-sync}.yml`, narrow `opsec-pr-crawler.yml` permissions to job-scoped write on `schedule`/`workflow_dispatch`, and add `actionlint` + `zizmor` workflow-hardening checks.
- [x] **T4 (PR 2)** Bundle `pqc-gate.py`, `security-supply-chain.yml` (auto-detecting SCA + publish-age cooldown + CodeQL/SARIF + Trivy), `security-provenance-and-posture.yml` (CycloneDX SBOM + interim CBOM + SLSA v1.2 provenance + OpenSSF Scorecard), and merge-safe governance templates (`SECURITY.md`, `CODEOWNERS`, `dependabot.yml`) into `src/deploy_opsec_ci.sh`.
- [x] **T5 (PR 2)** Unify worktree-safe `git-common-dir` local hooks (`pre-commit`: `opsec-gate --staged` + `context-check`; `pre-push`: `context-verify` + `opsec-gate --pr`) and retire legacy mutating hooks / workflow-disabling code in `src/deploy_github_actions.sh`.
- [x] **T6 (PR 3)** Implement `ainish-coder --security-posture [--json]` (checking GitHub Rulesets/Branch Protection, hook parity, workflow SHA pinning, lockfile cooldowns, governance files) with NIST SSDF + OWASP `CICD-SEC` scorecard output.
- [x] **T7 (PR 3)** Add end-to-end scratch-repo deployment & negative-gate tests to `scripts/test-pqc-dist.sh` (proving every new rule & workflow check fails on vulnerable fixtures and passes on clean fixtures), update `llms.txt` / `.agents/llms.txt` / `.agents/wiki/`, and verify all gates green.
- [x] **T8 (Post-merge)** Run `ainish-coder --rules-sync --all` and `ainish-coder --security-posture` across enrolled fleet repositories to verify uniform Fortune-500 posture.

## 6. Verification

- `node --test scripts/opsec/opsec-ci.test.mjs` (every new OWASP/CICD/Trojan-Source/SARIF rule proven to FAIL on vulnerable input and PASS on clean input).
- `node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD --sarif /tmp/opsec.sarif` (0 active findings; valid SARIF 2.1.0 JSON).
- `python3 bin/security_gate.py .` (0 failures; validates all `SKILL.md` frontmatter and PQC invariants).
- `python3 -m unittest discover -s src/context/tests` (all suites pass).
- `bash scripts/test-pqc-dist.sh` (clean scratch-repo deploy verifies SHA-pinned workflows, worktree-safe hooks, `pqc-gate.py`, governance templates, and `ainish-security` mirror parity).
- `actionlint` / `zizmor` on `.github/workflows/*.yml` (0 errors/high findings).
- `./bin/ainish-coder --security-posture --json` (verifies `ainish-coder` itself meets its own Fortune-500 baseline).

## 7. Open Decisions

None (private-repo SAST fallback, read-only posture + `--export-ruleset`, SAST false-positive scoping, SHA-pin Dependabot cooldown, and worktree/WSL hook hardening all resolved in §4.2 on 2026-12-24).
