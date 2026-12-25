"""Tests for read-only Fortune-500 repository security posture verifier (`src/security_posture.py`)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[2]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import security_posture  # noqa: E402


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class TestSecurityPosture(unittest.TestCase):
    def test_flags_unpinned_action_and_missing_governance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root / ".github" / "workflows" / "opsec-pr-gate.yml",
                "name: G\npermissions:\n  contents: read\njobs:\n  a:\n    steps:\n      - uses: actions/checkout@v4\n",
            )
            rep = security_posture.evaluate_posture(root)
            self.assertEqual(rep["verdict"], "fail")
            self.assertTrue(rep["checks"]["workflows_cicd_sec"]["unpinned_actions"])
            self.assertIn("SECURITY.md", rep["checks"]["governance_and_supply_chain"]["missing"])

    def test_passes_hardened_repo_and_exports_ruleset_without_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sha = "11bd71901bbe5b1630ceea73d27597364c9af683"
            for wf in ("opsec-pr-gate.yml", "security-supply-chain.yml"):
                _write(
                    root / ".github" / "workflows" / wf,
                    f"name: {wf}\npermissions:\n  contents: read\njobs:\n  a:\n    steps:\n      - uses: actions/checkout@{sha}\n",
                )
            _write(
                root / ".github" / "scripts" / "opsec" / "opsec-rules.json",
                json.dumps({"schema": "local-router/opsec-rules/v1", "rules": [{"id": f"r-{i}"} for i in range(29)]}),
            )
            _write(root / ".github" / "scripts" / "opsec" / "pqc-gate.py", "# gate\n")
            _write(root / ".gitleaks.toml", "title = 'g'\n")
            _write(root / "AGENTS.md", "# AGENTS\n")
            _write(root / ".agents" / "skills" / "ainish-security" / "SKILL.md", "---\nname: ainish-security\n---\n")
            _write(root / ".agents" / "skills" / "pqc-secrets" / "SKILL.md", "---\nname: pqc-secrets\n---\n")
            _write(root / "SECURITY.md", "# Security\n")
            _write(root / ".github" / "CODEOWNERS", "* @owner\n")
            _write(root / ".github" / "dependabot.yml", "version: 2\nupdates:\n  - cooldown:\n      default-days: 7\n")
            for h in ("pre-commit", "commit-msg", "pre-push"):
                _write(root / ".git" / "hooks" / h, "#!/bin/sh\nexit 0\n")

            rep = security_posture.evaluate_posture(root)
            self.assertEqual(rep["verdict"], "pass")
            self.assertEqual(rep["score"], "4/4")

            solo = security_posture.build_ruleset_payload(multi_maintainer=False)
            multi = security_posture.build_ruleset_payload(multi_maintainer=True)
            pr_solo = next(r for r in solo["rules"] if r["type"] == "pull_request")
            pr_multi = next(r for r in multi["rules"] if r["type"] == "pull_request")
            self.assertEqual(pr_solo["parameters"]["required_approving_review_count"], 0)
            self.assertEqual(pr_multi["parameters"]["required_approving_review_count"], 1)


if __name__ == "__main__":
    unittest.main()
