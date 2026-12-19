"""Tests for deterministic zero-LLM context priming, orientation, and structured rollup."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

CONTEXT_DIR = Path(__file__).resolve().parents[1]
if str(CONTEXT_DIR) not in sys.path:
    sys.path.insert(0, str(CONTEXT_DIR))

import engine  # noqa: E402


def _write(path: Path, text: str, *, mtime: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


class TestDeterministicContextInjection(unittest.TestCase):
    def _seed_repo(self, root: Path) -> None:
        _write(root / "AGENTS.md", "# AGENTS\nUniversal contract.\n")
        _write(root / ".agents" / "llms.txt", "# Agents\nLocal map.\n")
        _write(
            root / ".agents" / "wiki" / "01-architecture.md",
            "## 1. Overview\nDeterministic graph-first context architecture.\n",
        )
        _write(
            root / ".agents" / "tasks" / "2026-12-19-02-sample.md",
            "# Task: Sample\n- status: in_progress\n- objective: Test deterministic context\n",
        )
        _write(
            root / ".agents" / "plans" / "2026-12-19-02-sample.md",
            "---\nplan_format: ainish/plan/v1\nstatus: implementing\nbranch: feat/sample\n---\n"
            "# Plan: Sample\n\n## 5. Todos\n- [x] **T1** Done\n- [ ] **T2** Pending\n",
        )
        _write(
            root / ".agents" / "comms" / "2026-12-19-team.md",
            "### [2026-12-19T02:00Z] checkin | agent\n- status: active\n- objective: Testing\n",
        )

    def test_run_context_command_is_deterministic_and_zero_llm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_repo(root)
            with mock.patch.object(engine.DecisionEngine, "route", return_value={
                "retrieval_strategy": "hybrid_rerank",
                "context_budget_tokens": 1200,
                "source": "local-calibrated",
                "next_action": "retrieve",
            }):
                t0 = time.monotonic()
                inj = engine.run_context_command(root, "deterministic context architecture", json_out=False)
                elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 5.0)
            self.assertEqual(inj["provenance"]["mode"], "deterministic")
            self.assertFalse(inj["degraded"])
            sources = [s["source"] for s in inj["sections"]]
            self.assertIn("orientation", sources)
            self.assertNotIn("elephant", sources)
            self.assertNotIn("goldfish", sources)
            rendered = engine.render_injection_text(inj)
            self.assertIn("<CONTEXT_INJECTION>", rendered)
            self.assertIn("mode=deterministic", rendered)
            self.assertIn("folders:", rendered)

    def test_orientation_surfaces_newest_plan_and_folder_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_repo(root)
            for idx in range(1, 5):
                _write(
                    root / ".agents" / "memories" / f"2026-11-{idx:02d}-10-memory.md",
                    f"- 10:00 fact number {idx}\n",
                )
            text = engine.render_orientation_section(root, 500)
            self.assertIn("newest plan: `2026-12-19-02-sample.md`", text)
            self.assertIn("todos: 1 done, 1 open", text)
            self.assertIn("memories 4o/0d (1 pending)", text)

    def test_budget_below_floor_is_reported_degraded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_repo(root)
            with mock.patch.object(engine.DecisionEngine, "route", return_value={
                "retrieval_strategy": "skip_retrieval",
                "context_budget_tokens": 1200,
                "source": "local-calibrated",
                "next_action": "direct",
            }):
                inj = engine.run_context_command(root, "hello", budget=100, json_out=False)
            self.assertEqual(inj["budget"]["cap"], engine.CONTEXT_BUDGET_FLOOR)
            self.assertTrue(inj["degraded"])
            self.assertTrue(any("floor" in n for n in inj["degrade_notes"]))

    def test_normalize_argv_leading_context_flag(self) -> None:
        self.assertEqual(engine.normalize_argv(["--context", "my task"]), ["context", "my task"])
        self.assertEqual(engine.normalize_argv(["context", "my task"]), ["context", "my task"])
        self.assertEqual(engine.normalize_argv(["--context"]), ["context"])


class TestDeterministicConsolidation(unittest.TestCase):
    def test_memories_rollup_protects_three_newest_and_classifies_resolved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mdir = root / ".agents" / "memories"
            _write(mdir / "2026-11-01-09-memory.md", "- 09:00 old insight alpha\n- 09:05 [RESOLVED] old bug fixed\n")
            _write(mdir / "2026-11-02-09-memory.md", "- 09:00 old insight alpha\n- 09:10 second insight beta\n")
            for day in (10, 11, 12):
                _write(mdir / f"2026-11-{day:02d}-09-memory.md", f"- 09:00 keep day {day}\n")

            res = engine.run_context_consolidate(root, folder="memories", dry_run=False)
            self.assertTrue(res["ok"])
            entry = res["folders"]["memories"]
            self.assertEqual(entry["originals"], 5)
            self.assertEqual(entry["originals_after"], 3)
            self.assertEqual(len(entry["written"]), 1)
            self.assertEqual(sorted(entry["removed"]), [
                "2026-11-01-09-memory.md",
                "2026-11-02-09-memory.md",
            ])
            # Newest 3 remain intact.
            for day in (10, 11, 12):
                self.assertTrue((mdir / f"2026-11-{day:02d}-09-memory.md").is_file())
            digest_text = (mdir / entry["written"][0]).read_text(encoding="utf-8")
            self.assertIn("engine: deterministic-rollup", digest_text)
            self.assertIn("old bug fixed", digest_text)
            self.assertIn("old insight alpha", digest_text)
            self.assertIn("second insight beta", digest_text)
            self.assertIn("[seen 2x]", digest_text)
            self.assertIn("2026-11-01-09-memory.md", digest_text)
            self.assertIn("2026-11-02-09-memory.md", digest_text)

    def test_plans_rollup_preserves_open_todos_verbatim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdir = root / ".agents" / "plans"
            _write(
                pdir / "2026-11-01-10-old.md",
                "---\nplan_format: ainish/plan/v1\nstatus: implementing\nbranch: feat/old\n"
                "task_record: .agents/tasks/2026-11-01-10-old.md\n---\n"
                "# Plan: Old Feature\n\n## 1. Problem\nLegacy path needs cleanup.\n\n"
                "## 5. Todos\n- [x] **T1** Finished step\n- [ ] **T2** Keep this open todo visible\n",
            )
            for day in (10, 11, 12):
                _write(pdir / f"2026-11-{day:02d}-10-keep.md", f"---\nstatus: done\n---\n# Plan {day}\n")

            res = engine.run_context_consolidate(root, folder="plans", dry_run=False)
            entry = res["folders"]["plans"]
            self.assertEqual(entry["originals_after"], 3)
            digest_text = (pdir / entry["written"][0]).read_text(encoding="utf-8")
            self.assertIn("Keep this open todo visible", digest_text)
            self.assertIn("Legacy path needs cleanup.", digest_text)
            self.assertIn("1 done / 1 open", digest_text)

    def test_rolling_compaction_omits_checked_digest_items(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tdir = root / ".agents" / "tasks"
            _write(
                tdir / "consolidates.tasks-01.md",
                "---\nformat: ainish/context-digest/v1\nfolder: tasks\nsources:\n  - old.md\n---\n"
                "# Digest\n\n## Accomplished\n- [x] Drop this checked item\n- Keep this open fact\n\n"
                "## Unfinished\n- Keep this pending item\n\n## Insights\n- (none)\n\n## Recurring\n- (none)\n",
            )
            _write(
                tdir / "consolidates.tasks-02.md",
                "---\nformat: ainish/context-digest/v1\nfolder: tasks\nsources:\n  - old2.md\n---\n"
                "# Digest\n\n## Accomplished\n- Second digest fact\n\n"
                "## Unfinished\n- (none)\n\n## Insights\n- (none)\n\n## Recurring\n- (none)\n",
            )
            for day in (10, 11, 12):
                _write(tdir / f"2026-11-{day:02d}-10-keep.md", f"# Task {day}\n- status: done\n")

            res = engine.run_context_consolidate(root, folder="tasks", dry_run=False)
            entry = res["folders"]["tasks"]
            self.assertEqual(entry["digests_after"], 1)
            digest_text = (tdir / entry["written"][0]).read_text(encoding="utf-8")
            self.assertNotIn("Drop this checked item", digest_text)
            self.assertIn("Keep this open fact", digest_text)
            self.assertIn("Keep this pending item", digest_text)
            self.assertIn("Second digest fact", digest_text)

    def test_verify_digest_file_fails_closed_when_source_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "consolidates.bad.md"
            _write(
                p,
                "---\nformat: ainish/context-digest/v1\nsources:\n  - a.md\n---\n"
                "Deterministic rollup summary covering enough detail for structural validation.\n\n"
                "## Accomplished\n- Completed item recorded from a.md cleanly\n\n"
                "## Unfinished\n- (none recorded in this rollup)\n\n"
                "## Insights\n- (none recorded in this rollup)\n\n"
                "## Recurring\n- (none recorded in this rollup)\n",
            )
            ok, reason = engine._verify_digest_file(p, ["a.md", "missing.md"])
            self.assertFalse(ok)
            self.assertIn("missing.md", reason)

    def test_dry_run_writes_and_deletes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mdir = root / ".agents" / "memories"
            for day in range(1, 6):
                _write(mdir / f"2026-11-{day:02d}-09-memory.md", f"- 09:00 note {day}\n")
            res = engine.run_context_consolidate(root, folder="memories", dry_run=True)
            self.assertTrue(res["ok"])
            self.assertEqual(len(list(mdir.glob("*.md"))), 5)
            self.assertEqual(res["folders"]["memories"]["written"], [])
            self.assertEqual(len(res["folders"]["memories"]["planned"]), 1)

    def test_wiki_review_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "AGENTS.md", "# AGENTS\n")
            res = engine.run_wiki_review(root, dry_run=False, background=True)
            self.assertTrue(res["ok"])
            self.assertEqual(res["engine"], "deterministic")
            self.assertGreater(len(res["updated"]), 0)

    def test_context_digest_review_check_and_prune(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdir = root / ".agents" / "plans"
            digest = _write(
                pdir / "consolidates.2026-11-01.md",
                "---\nformat: ainish/context-digest/v1\nfolder: plans\nsources:\n  - a.md\n---\n"
                "# Digest\n\n## Accomplished\n- First finished item\n- Second finished item\n\n"
                "## Unfinished\n- Open item\n\n## Insights\n- (none)\n\n## Recurring\n- (none)\n",
            )
            checked = engine.run_context_digest(root, folder="plans", check=["plans:1"], dry_run=False)
            self.assertTrue(checked["ok"])
            self.assertIn("- [x] First finished item", digest.read_text(encoding="utf-8"))
            pruned = engine.run_context_digest(root, folder="plans", prune=True, dry_run=False)
            self.assertTrue(pruned["ok"])
            after = digest.read_text(encoding="utf-8")
            self.assertNotIn("First finished item", after)
            self.assertIn("Second finished item", after)
            self.assertIn("Open item", after)

    def test_orientation_skips_protocol_block_and_sorts_by_filename_date(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            day = engine.datetime.now(engine.timezone.utc).strftime("%Y-%m-%d")
            _write(
                root / ".agents" / "comms" / f"{day}-team.md",
                "<PROTOCOL>\n### [<ISO-8601-UTC>] <agent>\n- status: <placeholder>\n</PROTOCOL>\n\n"
                "### [2026-12-19T12:00Z] real-agent\n- status: active\n- objective: Real work item\n",
            )
            older = _write(root / ".agents" / "tasks" / "2026-11-01-10-old.md", "# Old\n- status: done\n")
            newer = _write(root / ".agents" / "tasks" / "2026-12-19-10-new.md", "# New\n- status: in_progress\n")
            # Force older file to have a NEWER mtime (simulating a git merge/checkout).
            now = time.time()
            os.utime(newer, (now - 100, now - 100))
            os.utime(older, (now, now))
            out = engine.render_orientation_section(root, 600)
            self.assertNotIn("<placeholder>", out)
            self.assertIn("Real work item", out)
            self.assertIn("newest task record: `2026-12-19-10-new.md`", out)

    def test_retrieve_context_surfaces_literal_filename_match(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "src" / "example_tool.sh", "#!/bin/bash\necho hello\n")
            res = engine.retrieve_context(
                root,
                "Add a flag to example_tool.sh",
                None,
                None,
                {"retrieval_strategy": "hybrid_rerank", "candidate_pool_size": 8},
            )
            self.assertTrue(res["hits"])
            self.assertEqual(res["hits"][0]["path"], "src/example_tool.sh")


if __name__ == "__main__":
    unittest.main()
