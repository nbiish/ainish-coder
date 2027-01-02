"""Tests for SOTERIA-style Guarded Transition System (GTS) and OutfitterBench conflict detection."""
from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

CONTEXT_DIR = Path(__file__).resolve().parents[1]
if str(CONTEXT_DIR) not in sys.path:
    sys.path.insert(0, str(CONTEXT_DIR))

import invariants  # noqa: E402


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class TestInvariants(unittest.TestCase):
    def test_protected_branch_blocks_edit_with_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gts = invariants.evaluate_gts_state(
                root,
                branch="main",
                head_commit="abc1234",
                dirty_count=0,
                target_paths=["src/app.py"],
            )
            self.assertEqual(gts["state"], "guarded_pre_edit")
            self.assertIn("read", gts["allowed"])
            self.assertIn("plan", gts["allowed"])
            blocked_actions = {b["action"]: b for b in gts["blocked"]}
            self.assertIn("edit", blocked_actions)
            self.assertEqual(blocked_actions["edit"]["guard"], "NON_PROTECTED_BRANCH")
            self.assertIn("git worktree add", blocked_actions["edit"]["recovery"])

    def test_isolated_branch_without_plan_blocks_commit_and_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gts = invariants.evaluate_gts_state(
                root,
                branch="feat/new-thing",
                head_commit="abc1234",
                dirty_count=0,
                target_paths=["src/app.py"],
            )
            blocked_actions = {b["action"]: b for b in gts["blocked"]}
            self.assertEqual(blocked_actions["edit"]["guard"], "PLAN_EXISTS")
            self.assertEqual(blocked_actions["commit"]["guard"], "PLAN_EXISTS")

    def test_detects_active_task_double_booking_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root / ".agents" / "plans" / "2026-12-21-01-lane-b.md",
                "---\nstatus: implementing\nbranch: feat/lane-b\n---\n# Plan B\n",
            )
            _write(
                root / ".agents" / "tasks" / "2026-12-21-01-lane-a.md",
                "# Task A\n- status: in_progress\n- branch: feat/lane-a\n- scope: src/context/engine.py, src/helper.py\n",
            )
            # Closed task must NOT trigger conflict.
            _write(
                root / ".agents" / "tasks" / "2026-12-20-01-done.md",
                "# Done\n- status: done\n- branch: feat/old\n- scope: src/context/engine.py\n",
            )
            verdict = invariants.check_action_consistency(
                root,
                action="edit",
                branch="feat/lane-b",
                head_commit="abc1234",
                dirty_count=0,
                target_paths=["src/context/engine.py"],
            )
            self.assertEqual(verdict["verdict"], "block")
            self.assertEqual(verdict["blocker"]["guard"], "NO_COMMITMENT_CONFLICT")
            self.assertEqual(len(verdict["gts"]["conflicts"]), 1)
            self.assertEqual(verdict["gts"]["conflicts"][0]["kind"], "active_task")
            self.assertIn("feat/lane-a", verdict["blocker"]["recovery"])

    def test_ignores_protocol_and_detects_peer_wip_conflict(self) -> None:
        now = datetime(2026, 12, 21, 18, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root / ".agents" / "federation" / "2026-12-21.md",
                "<PROTOCOL>\n### [<ISO>] peer | branch:x | state:wip\nsrc/app.py\n</PROTOCOL>\n\n"
                "### [2026-12-21T17:00Z] windows-128gb | branch:feat/peer | pr:none | tip:1234567 | state:wip\n"
                "- cod: editing src/context/engine.py\n",
            )
            conflicts = invariants.check_commitment_conflicts(
                root, "feat/local", ["src/context/engine.py"], now_utc=now
            )
            self.assertEqual(len(conflicts), 1)
            self.assertEqual(conflicts[0]["kind"], "peer_wip")
            self.assertIn("windows-128gb", conflicts[0]["branch"])

    def test_own_lane_task_and_fresh_gate_allow_all(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root / ".agents" / "plans" / "2026-12-21-01-mine.md",
                "---\nstatus: implementing\nbranch: feat/mine\n---\n# Mine\n",
            )
            _write(
                root / ".agents" / "tasks" / "2026-12-21-01-mine.md",
                "# Mine\n- status: in_progress\n- branch: feat/mine\n- scope: src/app.py\n",
            )
            _write(
                root / ".agents" / "rag" / "gate-status.json",
                '{"status": "GREEN", "commit": "abc1234"}',
            )
            verdict = invariants.check_action_consistency(
                root,
                action="edit",
                branch="feat/mine",
                head_commit="abc123456",
                dirty_count=0,
                target_paths=["src/app.py"],
            )
            self.assertEqual(verdict["verdict"], "allow")
            self.assertIn("pr_merge", verdict["gts"]["allowed"])

    def test_recovery_targets_managed_state_dir_not_parent_sibling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo-repo"
            root.mkdir()
            cmd = invariants.managed_worktree_recovery_cmd(root)
            self.assertIn("git worktree add", cmd)
            self.assertIn("ainish-coder", cmd)
            self.assertIn("worktrees", cmd)
            self.assertNotIn("../", cmd)

    def test_worktree_hygiene_blocks_pr_merge_never_edit_and_detects_stale_merged_records(self) -> None:
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            repo.mkdir()

            def _g(*args: str, cwd: Path = repo) -> None:
                subprocess.run(["git", *args], cwd=str(cwd), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            _g("init", "-b", "main")
            _g("config", "user.email", "t@t")
            _g("config", "user.name", "t")
            _g("config", "commit.gpgsign", "false")
            _write(repo / "app.py", "x = 1\n")
            _g("add", "-A")
            _g("commit", "-m", "init")

            # Merge feat/done into main, keep its clean worktree unswept, and leave its plan marked implementing.
            _g("checkout", "-b", "feat/done")
            _write(repo / "done.txt", "done\n")
            _g("add", "-A")
            _g("commit", "-m", "feat: done")
            _g("checkout", "main")
            _g("merge", "--no-ff", "feat/done", "-m", "Merge pull request #1 from nbiish/feat/done")
            _g("worktree", "add", str(base / "wt-done"), "feat/done")

            # Active lane worktree + plan.
            wt_active = base / "wt-active"
            _g("worktree", "add", "-b", "feat/active", str(wt_active), "main")
            _write(wt_active / ".agents" / "plans" / "2027-01-02-05-done.md", "---\nstatus: implementing\nbranch: feat/done\n---\n# Old\n")
            _write(wt_active / ".agents" / "plans" / "2027-01-02-06-active.md", "---\nstatus: implementing\nbranch: feat/active\n---\n# Active\n")
            _write(wt_active / ".agents" / "rag" / "gate-status.json", '{"status": "GREEN", "commit": "abc"}')

            hyg = invariants.inspect_worktree_hygiene(wt_active, current_worktree=wt_active, current_branch="feat/active", base_ref="main")
            self.assertEqual(len(hyg["merged_worktrees"]), 1)
            self.assertEqual(len(hyg["stale_merged_records"]), 1)
            self.assertEqual(hyg["stale_merged_records"][0]["branch"], "feat/done")

            gts = invariants.evaluate_gts_state(
                wt_active,
                branch="feat/active",
                head_commit="abc",
                dirty_count=0,
                target_paths=["app.py"],
                worktree_hygiene=hyg,
            )
            # Own single active worktree must NEVER self-block edit, while pr_merge blocks on WORKTREE_HYGIENE.
            self.assertIn("edit", gts["allowed"])
            blocked = {b["action"]: b["guard"] for b in gts["blocked"]}
            self.assertEqual(blocked.get("pr_merge"), "WORKTREE_HYGIENE")


if __name__ == "__main__":
    unittest.main()
