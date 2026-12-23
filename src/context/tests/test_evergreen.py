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


if __name__ == "__main__":
    unittest.main()
