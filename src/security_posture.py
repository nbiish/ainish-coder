#!/usr/bin/env python3
"""Read-only Fortune-500 Enterprise Repository Security Posture Verifier.

Audits any repository against the OWASP Top 10:2025 / OWASP CI/CD Top 10 (CICD-SEC-1..10) /
NIST SSDF (SP 800-218) / OpenSSF Scorecard / FIPS 203-204 baseline distributed by `ainish-coder`.

Strictly read-only by default (never mutates remote GitHub settings or repository files).
Use `--export-ruleset <file.json>` to emit a human-reviewable GitHub Repository Ruleset payload.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

POSTURE_FORMAT = "ainish-coder/security-posture/v1"

_UNPINNED_ACTION_RE = re.compile(
    r"uses\s*:\s*['\"]?(?!\./|docker://)([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+)@(?!([0-9a-f]{40})\b)([^\s#'\"]+)"
)
_PR_TARGET_RE = re.compile(r"^\s*pull_request_target\s*:", re.M)
_WRITE_ALL_RE = re.compile(r"^\s*permissions\s*:\s*write-all\b", re.M)
_TOP_PERMS_RE = re.compile(r"^permissions\s*:", re.M)


def _resolve_hooks_dir(repo_root: Path) -> Optional[Path]:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=5,
        )
        if res.returncode == 0 and res.stdout.strip():
            raw = Path(res.stdout.strip())
            common = raw if raw.is_absolute() else (repo_root / raw).resolve()
            return common / "hooks"
    except (OSError, subprocess.SubprocessError):
        pass
    if (repo_root / ".git" / "hooks").is_dir():
        return repo_root / ".git" / "hooks"
    return None


def _check_workflows(repo_root: Path) -> Dict[str, Any]:
    wf_dir = repo_root / ".github" / "workflows"
    if not wf_dir.is_dir():
        return {
            "status": "fail",
            "workflows": 0,
            "unpinned_actions": [],
            "missing_permissions": [],
            "dangerous_triggers": [],
            "write_all": [],
            "missing_core": ["opsec-pr-gate.yml", "security-supply-chain.yml"],
        }
    files = sorted(p for p in wf_dir.iterdir() if p.is_file() and p.suffix.lower() in (".yml", ".yaml"))
    unpinned: List[str] = []
    missing_perms: List[str] = []
    pr_target: List[str] = []
    write_all: List[str] = []
    names = {p.name for p in files}

    for p in files:
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not _TOP_PERMS_RE.search(text):
            missing_perms.append(p.name)
        if _PR_TARGET_RE.search(text):
            pr_target.append(p.name)
        if _WRITE_ALL_RE.search(text):
            write_all.append(p.name)
        for ln_no, line in enumerate(text.splitlines(), 1):
            if "# opsec-allow:" in line or "opsec-ignore-line" in line:
                continue
            for m in _UNPINNED_ACTION_RE.finditer(line):
                unpinned.append(f"{p.name}:{ln_no} ({m.group(1)}@{m.group(3)})")

    missing_core = [w for w in ("opsec-pr-gate.yml", "security-supply-chain.yml") if w not in names]
    failed = bool(unpinned or missing_perms or pr_target or write_all or missing_core)
    return {
        "status": "fail" if failed else "pass",
        "workflows": len(files),
        "unpinned_actions": unpinned,
        "missing_permissions": missing_perms,
        "dangerous_triggers": pr_target,
        "write_all": write_all,
        "missing_core": missing_core,
    }


def _check_opsec_and_pqc(repo_root: Path) -> Dict[str, Any]:
    rules_candidates = [
        repo_root / "config" / "opsec-rules.json",
        repo_root / ".github" / "scripts" / "opsec" / "opsec-rules.json",
    ]
    rules_path = next((p for p in rules_candidates if p.is_file()), None)
    rule_count = 0
    if rules_path is not None:
        try:
            data = json.loads(rules_path.read_text(encoding="utf-8"))
            rule_count = len(data.get("rules") or [])
        except (OSError, ValueError):
            rule_count = 0

    pqc_gate = (repo_root / "bin" / "security_gate.py").is_file() or (
        repo_root / ".github" / "scripts" / "opsec" / "pqc-gate.py"
    ).is_file()
    gitleaks = (repo_root / "gitleaks.toml").is_file() or (repo_root / ".gitleaks.toml").is_file()

    ok = (rules_path is not None) and (rule_count >= 25) and pqc_gate and gitleaks
    return {
        "status": "pass" if ok else "fail",
        "rules_file": str(rules_path.relative_to(repo_root)) if rules_path else None,
        "rule_count": rule_count,
        "pqc_gate_present": pqc_gate,
        "gitleaks_config_present": gitleaks,
    }


def _check_hooks(repo_root: Path) -> Dict[str, Any]:
    hooks_dir = _resolve_hooks_dir(repo_root)
    if hooks_dir is None or not hooks_dir.is_dir():
        return {
            "status": "warn",
            "hooks_dir": None,
            "present": [],
            "missing": ["pre-commit", "commit-msg", "pre-push"],
        }
    present: List[str] = []
    missing: List[str] = []
    for name in ("pre-commit", "commit-msg", "pre-push"):
        hp = hooks_dir / name
        if hp.is_file():
            present.append(name)
        else:
            missing.append(name)
    return {
        "status": "pass" if not missing else "warn",
        "hooks_dir": str(hooks_dir.name),
        "present": present,
        "missing": missing,
    }


def _check_governance(repo_root: Path) -> Dict[str, Any]:
    agents_md = repo_root / "AGENTS.md"
    agents_lines = len(agents_md.read_text(encoding="utf-8", errors="replace").splitlines()) if agents_md.is_file() else 0
    agents_ok = agents_md.is_file() and agents_lines <= 160

    mandatory_skills = [
        s for s in ("ainish-security", "pqc-secrets")
        if (repo_root / ".agents" / "skills" / s / "SKILL.md").is_file()
    ]
    missing_skills = [s for s in ("ainish-security", "pqc-secrets") if s not in mandatory_skills]

    has_security_md = (repo_root / "SECURITY.md").is_file() or (repo_root / ".github" / "SECURITY.md").is_file()
    has_codeowners = (repo_root / ".github" / "CODEOWNERS").is_file() or (repo_root / "CODEOWNERS").is_file()
    dep_path = repo_root / ".github" / "dependabot.yml"
    has_dependabot = dep_path.is_file()
    has_cooldown = False
    if has_dependabot:
        try:
            has_cooldown = "cooldown:" in dep_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            has_cooldown = False

    missing: List[str] = []
    if not agents_ok:
        missing.append(f"AGENTS.md (lines={agents_lines}, must exist and be <=160)")
    for ms in missing_skills:
        missing.append(f".agents/skills/{ms}/SKILL.md")
    if not has_security_md:
        missing.append("SECURITY.md")
    if not has_codeowners:
        missing.append(".github/CODEOWNERS")
    if not has_dependabot:
        missing.append(".github/dependabot.yml")
    elif not has_cooldown:
        missing.append(".github/dependabot.yml cooldown:")

    return {
        "status": "pass" if not missing else "fail",
        "agents_lines": agents_lines,
        "mandatory_skills": mandatory_skills,
        "security_md": has_security_md,
        "codeowners": has_codeowners,
        "dependabot": has_dependabot,
        "dependabot_cooldown": has_cooldown,
        "missing": missing,
    }


def evaluate_posture(repo_root: Path) -> Dict[str, Any]:
    root = repo_root.resolve()
    wf = _check_workflows(root)
    opsec = _check_opsec_and_pqc(root)
    hooks = _check_hooks(root)
    gov = _check_governance(root)

    checks = {
        "workflows_cicd_sec": wf,
        "opsec_and_pqc": opsec,
        "worktree_hooks": hooks,
        "governance_and_supply_chain": gov,
    }
    statuses = [c["status"] for c in checks.values()]
    overall = "fail" if "fail" in statuses else ("warn" if "warn" in statuses else "pass")
    passed_count = sum(1 for s in statuses if s == "pass")

    return {
        "format": POSTURE_FORMAT,
        "repo": root.name,
        "verdict": overall,
        "score": f"{passed_count}/{len(checks)}",
        "frameworks": [
            "OWASP Top 10:2025",
            "OWASP API Top 10",
            "OWASP CI/CD Top 10 (CICD-SEC-1..10)",
            "OWASP LLM Top 10 2026 v1.0",
            "OWASP Agentic Top 10 (ASI01..ASI10)",
            "NIST SSDF SP 800-218 / 218A",
            "SLSA 1.2",
            "OpenSSF Scorecard",
            "FIPS 203/204/205",
        ],
        "checks": checks,
    }


def build_ruleset_payload(*, multi_maintainer: bool = False) -> Dict[str, Any]:
    """Build an auditable GitHub Repository Ruleset payload for `main` (never applied unattended)."""
    return {
        "name": "ainish-enterprise-main-protection",
        "target": "branch",
        "enforcement": "active",
        "conditions": {
            "ref_name": {
                "include": ["refs/heads/main"],
                "exclude": [],
            }
        },
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {"type": "required_signatures"},
            {
                "type": "pull_request",
                "parameters": {
                    "required_approving_review_count": 1 if multi_maintainer else 0,
                    "dismiss_stale_reviews_on_push": True,
                    "require_code_owner_review": bool(multi_maintainer),
                    "require_last_push_approval": False,
                    "required_review_thread_resolution": True,
                },
            },
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": True,
                    "required_status_checks": [
                        {"context": "OpSec, Privacy & Code Security Gate"},
                        {"context": "Secret Scan (gitleaks)"},
                    ],
                },
            },
        ],
    }


def render_text(report: Dict[str, Any]) -> str:
    lines = [
        f"security-posture [{report['verdict'].upper()}] | repo:`{report['repo']}` | score:{report['score']}",
    ]
    for name, c in report["checks"].items():
        lines.append(f"  [{c['status'].upper():4s}] {name}")
        if name == "workflows_cicd_sec":
            if c["unpinned_actions"]:
                lines.append(f"         unpinned actions: {', '.join(c['unpinned_actions'][:5])}")
            if c["missing_core"]:
                lines.append(f"         missing workflows: {', '.join(c['missing_core'])}")
            if c["missing_permissions"]:
                lines.append(f"         missing top-level permissions: {', '.join(c['missing_permissions'])}")
        elif name == "opsec_and_pqc":
            lines.append(
                f"         rules={c['rule_count']} ({c['rules_file'] or 'missing'}) | pqc_gate={c['pqc_gate_present']} | gitleaks={c['gitleaks_config_present']}"
            )
        elif name == "worktree_hooks":
            lines.append(
                f"         present={','.join(c['present']) or 'none'} | missing={','.join(c['missing']) or 'none'}"
            )
        elif name == "governance_and_supply_chain":
            if c["missing"]:
                lines.append(f"         missing: {', '.join(c['missing'])}")
            else:
                lines.append(
                    f"         AGENTS.md={c['agents_lines']}/160 | skills={','.join(c['mandatory_skills'])} | SECURITY.md + CODEOWNERS + dependabot(cooldown)"
                )
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Fortune-500 repository security posture verifier.")
    parser.add_argument("target", nargs="?", default=".", help="Repository path to inspect (default: .)")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON report")
    parser.add_argument("--export-ruleset", type=Path, default=None, help="Write auditable GitHub Ruleset JSON to file")
    parser.add_argument("--multi-maintainer", action="store_true", help="Require >=1 approving review & CODEOWNERS in exported ruleset")
    args = parser.parse_args(argv)

    if args.export_ruleset is not None:
        payload = build_ruleset_payload(multi_maintainer=bool(args.multi_maintainer))
        args.export_ruleset.parent.mkdir(parents=True, exist_ok=True)
        args.export_ruleset.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        if not args.json:
            print(f"Exported GitHub Ruleset payload -> {args.export_ruleset} (review before applying via gh api)")

    report = evaluate_posture(Path(args.target))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_text(report))
    return 1 if report["verdict"] == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
