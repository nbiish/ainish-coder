"""Tests for 3-tier evergreen memory lifecycle and deterministic `[STALE-REF]` liveness pruning."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

CONTEXT_DIR = Path(__file__).resolve().parents[1]
if str(CONTEXT_DIR) not in sys.path:
    sys.path.insert(0, str(CONTEXT_DIR))

import engine  # noqa: E402
import evergreen  # noqa: E402
import index as ctx_index  # noqa: E402


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class TestEvergreenLifecycle(unittest.TestCase):
    def test_extract_code_path_refs_preserves_dotdirs_and_ignores_urls_and_placeholders(self) -> None:
        text = (
            "Check `.agents/skills/pqc-secrets/SKILL.md`, `src/rag/src/main.rs`, "
            "https://example.com/src/fake.py, ~/src/local.py, and `src/<slug>/foo.py`."
        )
        refs = evergreen.extract_code_path_refs(text)
        self.assertIn(".agents/skills/pqc-secrets/SKILL.md", refs)
        self.assertIn("src/rag/src/main.rs", refs)
        self.assertFalse(any("fake.py" in r or "local.py" in r or "<slug>" in r for r in refs))

    def test_check_entry_liveness_distinguishes_dead_migration_and_general_lessons(self) -> None:
        live = {"src/context/engine.py", "bin/ainish-coder", ".agents/skills/pqc-secrets/SKILL.md"}

        dead = evergreen.check_entry_liveness(
            "Seven clap bool flags remain in `src/rag/src/main.rs` (`2026-11-12.md`)", live
        )
        self.assertEqual(dead["status"], "stale")
        self.assertEqual(dead["missing"], ["src/rag/src/main.rs"])
        self.assertIn("[STALE-REF: missing src/rag/src/main.rs]", dead["tag"])

        migration = evergreen.check_entry_liveness(
            "Moved `src/rag/rag.py` into `src/context/engine.py` (`2026-11-19.md`)", live
        )
        self.assertEqual(migration["status"], "active")

        general = evergreen.check_entry_liveness(
            "Darwin BSD xargs lacks -r; always use while-read loops (`2026-09-23.md`)", live
        )
        self.assertEqual(general["status"], "active")

        external = evergreen.check_entry_liveness(
            "External checkout runs `bin/agents-doctor.js` via launchd (`2026-11-26.md`)", live
        )
        self.assertEqual(external["status"], "active")

    def test_consolidation_demotes_dead_anchors_to_cold_archive_out_of_default_retrieval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "src" / "live_worker.py", "def run_worker():\n    return True\n")
            mdir = root / ".agents" / "memories"
            _write(
                mdir / "2026-11-01-09-memory.md",
                "- 09:00 `src/deleted_crate/main.rs`: dead zombie bug note\n"
                "- 09:05 `src/live_worker.py`: always flush checkpoint before shutdown\n",
            )
            for day in (10, 11, 12):
                _write(mdir / f"2026-11-{day:02d}-09-memory.md", f"- 09:00 keep recent day {day}\n")

            res = engine.run_context_consolidate(root, folder="memories", dry_run=False)
            self.assertTrue(res["ok"])
            written_name = res["folders"]["memories"]["written"][0]
            digest_text = (mdir / written_name).read_text(encoding="utf-8")
            self.assertIn("## Archived / Stale", digest_text)
            self.assertIn("[STALE-REF: missing src/deleted_crate/main.rs]", digest_text)
            self.assertIn("always flush checkpoint before shutdown", digest_text)

            with ctx_index.open_index(root, read_only=False) as idx:
                live_hits = idx.search_chunks("flush checkpoint shutdown", limit=5, include_cold=False)
                self.assertTrue(any("flush checkpoint" in h["content"] for h in live_hits))
                zombie_default = idx.search_chunks("dead zombie bug note", limit=5, include_cold=False)
                self.assertFalse(any("dead zombie" in h["content"] for h in zombie_default))
                zombie_hist = idx.search_chunks("dead zombie bug note", limit=5, include_cold=True)
                self.assertTrue(any("dead zombie" in h["content"] for h in zombie_hist))

    def test_symbol_liveness_auto_demotes_deleted_internal_symbols_with_zero_false_positives(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root / "src" / "worker.py",
                "LIVE_BATCH_LIMIT = 8\n\n"
                "def _run_live_helper():\n    return LIVE_BATCH_LIMIT\n",
            )
            mdir = root / ".agents" / "memories"
            _write(
                mdir / "2026-11-01-09-memory.md",
                "- 09:00 `_pack_consolidation_batches` packs 4 items per Hermes call\n"
                "- 09:02 `CONTEXT_ROLE_TIERS` pins per-role Hermes/pi runtimes\n"
                "- 09:05 `_run_live_helper` respects `LIVE_BATCH_LIMIT` and `AINISH_CONTEXT_LOG`\n"
                "- 09:08 Darwin BSD xargs -r is illegal; use while-read loops\n",
            )
            for day in (10, 11, 12):
                _write(mdir / f"2026-11-{day:02d}-09-memory.md", f"- 09:00 keep recent day {day}\n")

            res = engine.run_context_consolidate(root, folder="memories", dry_run=False)
            self.assertTrue(res["ok"])
            digest_text = (mdir / res["folders"]["memories"]["written"][0]).read_text(encoding="utf-8")
            self.assertIn("[STALE-REF: missing symbol _pack_consolidation_batches]", digest_text)
            self.assertIn("[STALE-REF: missing symbol CONTEXT_ROLE_TIERS]", digest_text)
            # Live helper, env var, and general Darwin lesson remain in Warm ## Insights.
            insights_sec = digest_text.split("## Insights", 1)[1].split("## Recurring", 1)[0]
            self.assertIn("_run_live_helper", insights_sec)
            self.assertIn("Darwin BSD xargs -r", insights_sec)
            self.assertNotIn("_pack_consolidation_batches", insights_sec)
            self.assertNotIn("CONTEXT_ROLE_TIERS", insights_sec)

            with ctx_index.open_index(root, read_only=False) as idx:
                hot_deleted = idx.search_chunks("_pack_consolidation_batches Hermes call", include_cold=False)
                self.assertFalse(any("_pack_consolidation_batches" in h["content"] for h in hot_deleted))
                hist_deleted = idx.search_chunks("_pack_consolidation_batches Hermes call", include_cold=True)
                self.assertTrue(any("_pack_consolidation_batches" in h["content"] for h in hist_deleted))
                hot_live = idx.search_chunks("_run_live_helper LIVE_BATCH_LIMIT", include_cold=False)
                self.assertTrue(any("_run_live_helper" in h["content"] for h in hot_live))


if __name__ == "__main__":
    unittest.main()
