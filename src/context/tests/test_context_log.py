"""Tests for gitignored, scrubbed daily `.agents/context-log/` audit trail."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

CONTEXT_DIR = Path(__file__).resolve().parents[1]
if str(CONTEXT_DIR) not in sys.path:
    sys.path.insert(0, str(CONTEXT_DIR))

import context_log  # noqa: E402
import engine  # noqa: E402


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class TestContextLog(unittest.TestCase):
    def test_append_scrubs_secrets_paths_and_bidi_and_reads_tail(self) -> None:
        now = datetime(2026, 12, 22, 23, 5, 12, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = context_log.append_context_log(
                root,
                task="Fix token leak\u202e sk-1234567890abcdefghijklmnop in /Users" + "/example/code/app.py",
                branch="fix/audit",
                task_mode="fix",
                context_sha256="abcdef0123456789",
                tokens_used=512,
                tokens_cap=1200,
                elapsed_ms=142.4,
                hits=[{"path": "src/app.py", "start_line": 10, "end_line": 25}],
                gts={"allowed": ["read", "plan"], "blocked": [{"action": "edit", "guard": "PLAN_EXISTS"}]},
                conflicts=[],
                injection_flags=["bidi_or_zero_width_stripped"],
                degraded=False,
                now_utc=now,
                scrub_secrets=engine.scrub_sensitive_content,
                redact_paths=engine.redact_local_user_paths,
                scrub_untrusted=engine.scaffold.scrub_untrusted_excerpt,
            )
            self.assertIsNotNone(p)
            raw = p.read_text(encoding="utf-8")
            self.assertNotIn("\u202e", raw)
            self.assertNotIn("sk-1234567890abcdefghijklmnop", raw)
            self.assertNotIn("/Users" + "/example", raw)
            self.assertIn("mode:fix", raw)
            self.assertIn("sha:abcdef0123456789", raw)
            self.assertIn("src/app.py:L10-L25", raw)
            self.assertIn("edit(PLAN_EXISTS)", raw)

            res = context_log.read_context_log(root, date="2026-12-22", tail=5)
            self.assertEqual(res["total"], 1)
            self.assertEqual(len(res["entries"]), 1)

    def test_opt_out_env_disables_logging(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.dict(os.environ, {context_log.DISABLE_ENV: "off"}):
                out = context_log.append_context_log(
                    root,
                    task="hello",
                    branch="main",
                    task_mode="feat",
                    context_sha256="0123456789abcdef",
                    tokens_used=100,
                    tokens_cap=1200,
                    elapsed_ms=10.0,
                )
            self.assertIsNone(out)
            self.assertFalse(context_log.context_log_dir(root).exists())

    def test_prune_removes_only_expired_dated_files_and_keeps_llms_txt(self) -> None:
        now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ldir = context_log.context_log_dir(root)
            _write(ldir / "llms.txt", "# keep\n")
            _write(ldir / "2026-12-01.md", "# old\n")
            _write(ldir / "2026-12-20.md", "# recent\n")
            res = context_log.prune_context_logs(root, days=14, now_utc=now)
            self.assertEqual(res["removed"], ["2026-12-01.md"])
            self.assertTrue((ldir / "llms.txt").is_file())
            self.assertTrue((ldir / "2026-12-20.md").is_file())
            self.assertFalse((ldir / "2026-12-01.md").exists())

    def test_run_context_command_logs_entry_automatically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "AGENTS.md", "# AGENTS\nContract.\n")
            _write(root / "src" / "demo.py", "def run():\n    return 1\n")
            with mock.patch.dict(os.environ, {context_log.DISABLE_ENV: "on"}):
                engine.run_context_command(root, "Explain src/demo.py", json_out=False)
            res = context_log.read_context_log(root, tail=5)
            self.assertEqual(res["total"], 1)
            self.assertIn("Explain src/demo.py", res["entries"][0]["query"])


if __name__ == "__main__":
    unittest.main()
