"""Tests for deterministic multi-lens collective review, EGM drift report, synthesis check,
operator abstract SIM lesson promotion, and standalone consumer sim-gate.py."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CONTEXT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = CONTEXT_DIR.parents[1]
if str(CONTEXT_DIR) not in sys.path:
    sys.path.insert(0, str(CONTEXT_DIR))

import collective  # noqa: E402
import context_harness  # noqa: E402
import sim  # noqa: E402
import sim_crypto  # noqa: E402
import verify as ctx_verify  # noqa: E402


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(root),
        check=True,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )


def _init_repo(root: Path) -> None:
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.name", "Test Operator")
    _git(root, "config", "user.email", "test@example.invalid")
    _write(root / "AGENTS.md", "# AGENTS\nContract.\n")
    _write(root / "llms.txt", "# Root DOX\nOwns `src/core.py`.\n")
    _write(root / "src" / "core.py", "def compute_total(x):\n    return x * 2\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "chore: seed")


class TestCollectiveUpgrade(unittest.TestCase):
    def test_multi_lens_and_phase_review_packets_preserve_isolation_and_distinct_digests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_repo(root)
            _write(root / ".agents" / "comms" / "2026-12-30-team.md", "ELEPHANT_CHAT_NEVER_LEAK\n")
            plan = _write(
                root / ".agents" / "plans" / "2026-12-30-06-demo.md",
                "---\nstatus: implementing\nbranch: main\n---\n# Plan\nModifies `src/core.py`.\n",
            )
            pkt_sec = ctx_verify.build_review_packet(
                root, mode="plan", plan_path=plan, base_ref="main",
                lens="security_auditor", phase="review", profile="compact",
            )
            pkt_all = ctx_verify.build_review_packet(
                root, mode="plan", plan_path=plan, base_ref="main",
                lens="all", phase="brainstorm", profile="standard",
            )
            self.assertTrue(pkt_sec["session_isolated"])
            self.assertEqual(pkt_sec["lens"], "security_auditor")
            self.assertEqual(pkt_sec["phase"], "review")
            self.assertEqual(pkt_sec["budget"]["cap"], 1200)
            self.assertEqual(pkt_all["lens"], "all")
            self.assertEqual(pkt_all["phase"], "brainstorm")
            self.assertNotEqual(pkt_sec["packet_sha256"], pkt_all["packet_sha256"])
            self.assertIn("comprehension", pkt_all["dispatch"]["slm_capable"])
            self.assertIn("security_auditor", pkt_all["dispatch"]["frontier_recommended"])
            rendered = ctx_verify.render_review_packet_text(pkt_sec)
            self.assertIn("phase=review | lens=security_auditor", rendered)
            self.assertNotIn("ELEPHANT_CHAT_NEVER_LEAK", rendered)

    def test_drift_report_detects_missing_paths_symbols_and_stale_wiki(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_repo(root)
            old_sha = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"], cwd=str(root),
                capture_output=True, text=True, check=True,
            ).stdout.strip()
            for i in range(6):
                _write(root / "src" / f"extra_{i}.py", f"def fn_{i}():\n    return {i}\n")
                _git(root, "add", "-A")
                _git(root, "commit", "-m", f"chore: commit {i}")
            _write(
                root / ".agents" / "wiki" / "05-research.md",
                f"---\nsource_commit: {old_sha}\n---\n# Research\nUses `src/ghost_module.py` and `missing_helper()`.\n",
            )
            rep = collective.run_drift_report(root, stale_wiki_commits=5)
            self.assertEqual(rep["verdict"], "drift_detected")
            self.assertEqual(rep["total_missing_paths"], 1)
            self.assertEqual(rep["total_missing_symbols"], 1)
            self.assertEqual(len(rep["stale_wiki_pages"]), 1)

            # Packet in drift phase embeds the drift report directly.
            pkt_drift = ctx_verify.build_review_packet(root, phase="drift", lens="codebase_details")
            self.assertTrue(pkt_drift["target"].startswith("drift:drift_detected"))
            self.assertIn("src/ghost_module.py", ctx_verify.render_review_packet_text(pkt_drift))

            # Clean wiki + live symbols yields clean verdict.
            head_sha = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"], cwd=str(root),
                capture_output=True, text=True, check=True,
            ).stdout.strip()
            _write(
                root / ".agents" / "wiki" / "05-research.md",
                f"---\nsource_commit: {head_sha}\n---\n# Research\nUses `src/core.py` and `compute_total()`.\n",
            )
            rep_clean = collective.run_drift_report(root, stale_wiki_commits=5)
            self.assertEqual(rep_clean["verdict"], "clean", rep_clean)

    def test_validate_synthesis_enforces_provenance_dissent_and_hygiene(self) -> None:
        good = (
            "# Collective Synthesis\n"
            "packet_sha256: abcdef0123456789\n\n"
            "## Blocker\n- None.\n\n"
            "## Major\n- `src/core.py:L1`: add input bounds check.\n\n"
            "## Preserved Dissent\n- Master 4 preferred a smaller diff without a new module.\n\n"
            "VERDICT: ready\n"
        )
        ok = collective.validate_synthesis(good, expected_packet_sha="abcdef0123456789")
        self.assertTrue(ok["ok"], ok)
        self.assertEqual(ok["verdict"], "ready")

        # Missing Preserved Dissent fails closed.
        no_dissent = "packet_sha256: abcdef0123456789\n## Blocker\n- none\nVERDICT: ready\n"
        bad1 = collective.validate_synthesis(no_dissent)
        self.assertFalse(bad1["ok"])
        self.assertTrue(any("Preserved Dissent" in e for e in bad1["errors"]))

        # Mismatched packet_sha256 fails closed.
        bad2 = collective.validate_synthesis(good, expected_packet_sha="0000000000000000")
        self.assertFalse(bad2["ok"])

        # Local path leak & bidi control char fail closed.
        bad3 = collective.validate_synthesis(good + "\nSee /Users/alice/secret/repo\n\u202e")
        self.assertFalse(bad3["ok"])
        self.assertTrue(any("local filesystem" in e for e in bad3["errors"]))
        self.assertTrue(any("bidi" in e for e in bad3["errors"]))

    def test_promote_sim_lesson_blocks_setting_dependent_and_stages_reused_directly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_repo(root)
            context_harness.seed(root)
            sim.seed_sim(root)
            base_att = {
                "round": 1, "accepted": True,
                "what": "Always validate untrusted JSON before accepting state",
                "rationale": "Fail-closed JSON schema checks stop silent fallbacks across repositories",
                "files": ["src/core.py"], "predicted": ["p1"], "fixed": ["p1"], "missed": [],
                "passed": 1, "total": 1, "domain": "context-compiler", "benchmark": "unittest",
                "policy": "deterministic-v2", "harness_generation": 0,
                "recorded_at": "2026-12-30T02:00:00Z", "module": "invariants_sim",
            }
            sim.append_attempt(root, name="repo local quirk", attempt={**base_att, "transfer_class": "setting_dependent"})
            sim.append_attempt(root, name="universal json guard", attempt={**base_att, "transfer_class": "reused_directly"})

            refused = collective.promote_sim_lesson(root, "P1", "local-quirk")
            self.assertFalse(refused["ok"])
            self.assertTrue(any("setting_dependent" in e for e in refused["errors"]))

            preview = collective.promote_sim_lesson(root, "P2", "fail-closed-json", dry_run=True)
            self.assertTrue(preview["ok"], preview)
            self.assertIn("sim_problem: P2", preview["preview"])

            staged = collective.promote_sim_lesson(root, "P2", "fail-closed-json", dry_run=False)
            self.assertTrue(staged["ok"], staged)
            self.assertEqual(context_harness.validate_tree(root), [])

    def test_standalone_consumer_sim_gate_validates_v1_v2_and_waivers(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "sim_gate_unit", str(REPO_ROOT / "scripts" / "opsec" / "sim-gate.py")
        )
        assert spec is not None and spec.loader is not None
        sg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sg)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Absent sim.json passes cleanly on fresh consumer repo.
            res_abs = sg.run_gate(root)
            self.assertTrue(res_abs["ok"], res_abs)
            self.assertFalse(res_abs["sim_present"])

            # 2. Valid seeded v1 passes.
            sim.seed_sim(root)
            sim.append_attempt(root, name="consumer harness fix", attempt={
                "round": 1, "accepted": True, "what": "Update profile",
                "rationale": "Keep consumer retrieval deterministic",
                "files": ["llms.txt"], "predicted": ["ok"], "fixed": ["ok"], "missed": [],
                "passed": 1, "total": 1, "domain": "consumer", "benchmark": "unittest",
                "policy": "deterministic-v2", "harness_generation": 0,
                "recorded_at": "2026-12-30T03:00:00Z",
            })
            self.assertTrue(sg.run_gate(root)["ok"])

            # 3. Signed v2 passes and 1-byte tamper fails closed.
            if sim_crypto._import_mldsa() is not None:
                sim.migrate_sim(root)
                key_p = root / "ephemeral.priv"
                key_p.write_text(os.urandom(32).hex() + "\n", encoding="utf-8")
                self.assertTrue(sim.sign_sim(root, priv_key_path=key_p)["ok"])
                key_p.unlink()
                res_v2 = sg.run_gate(root, require_signed=True)
                self.assertTrue(res_v2["ok"], res_v2)
                self.assertEqual(res_v2["signature_status"], "ok")

                raw = sim.sim_path(root).read_text(encoding="utf-8")
                sim.sim_path(root).write_text(raw.replace("Update profile", "Tamper profile"), encoding="utf-8")
                res_bad = sg.run_gate(root, require_signed=True)
                self.assertFalse(res_bad["ok"])
                sim.sim_path(root).write_text(raw, encoding="utf-8")

            # 4. Malformed waiver fails closed.
            _write(
                root / ".agents" / "context-harness" / "waivers.json",
                json.dumps({"format": "ainish-rag/sim-waivers/v1", "waivers": [{"id": "W1", "branch": "*", "reason": "short", "paths": ["*"]}]}),
            )
            res_w = sg.run_gate(root)
            self.assertFalse(res_w["ok"])


if __name__ == "__main__":
    unittest.main()
