"""Tests for pure-stdlib SQLite FTS5/BM25 + AST/regex symbol & `.agents/` index."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CONTEXT_DIR = Path(__file__).resolve().parents[1]
if str(CONTEXT_DIR) not in sys.path:
    sys.path.insert(0, str(CONTEXT_DIR))

import engine  # noqa: E402
import index as ctx_index  # noqa: E402
import sim  # noqa: E402


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class TestContextIndex(unittest.TestCase):
    def test_indexes_full_consolidates_past_1400_bytes_and_tiers_cold_sections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            padding = "\n".join(f"  - 2026-11-{i:02d}-old-memory.md" for i in range(1, 55))
            digest = (
                "---\nformat: ainish/context-digest/v1\nfolder: memories\nsources:\n"
                f"{padding}\n---\n\n"
                "# Digest — `.agents/memories`, 2026-11+\n\n"
                "## Accomplished\n- Historical completed milestone alpha\n\n"
                "## Insights\n"
                "- Never use BSD xargs -r on Darwin hosts; use portable while-read loops (`2026-11-01.md`)\n"
                "- [STALE-REF: missing src/legacy/old.rs] Retired legacy crate flag defect (`2026-11-02.md`)\n\n"
                "## Unfinished\n- Migrate webhook retry backoff queue (`2026-11-03.md`)\n\n"
                "## Recurring\n- (none recorded in this rollup)\n"
            )
            self.assertGreater(len(digest), 2000)
            _write(root / ".agents" / "memories" / "consolidates.2026-11-01.md", digest)

            with ctx_index.open_index(root, read_only=False) as idx:
                # Active insight past byte 1400 is found in default hot+warm search.
                hits = idx.search_chunks("BSD xargs Darwin while-read", limit=5, include_cold=False)
                self.assertTrue(hits)
                self.assertEqual(hits[0]["path"], ".agents/memories/consolidates.2026-11-01.md")
                self.assertGreater(hits[0]["start_line"], 50)
                self.assertEqual(hits[0]["tier"], "warm")

                # Stale / accomplished items are excluded by default, reachable with include_cold=True.
                stale_default = idx.search_chunks("Retired legacy crate flag defect", limit=5, include_cold=False)
                self.assertFalse(any("Retired legacy crate" in h["content"] for h in stale_default))
                stale_hist = idx.search_chunks("Retired legacy crate flag defect", limit=5, include_cold=True)
                self.assertTrue(any("Retired legacy crate" in h["content"] for h in stale_hist))

    def test_strips_protocol_and_excludes_live_sidecars_and_context_log(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            protocol = "<PROTOCOL>\n" + ("boilerplate guidance line\n" * 80) + "</PROTOCOL>\n\n"
            for day in (19, 20, 21, 22, 23):
                _write(
                    root / ".agents" / "federation" / f"2026-12-{day:02d}.md",
                    protocol
                    + f"### [2026-12-{day:02d}T10:00Z] peer-box | branch:feat/day-{day} | state:wip\n"
                    + f"- cod: fedmarker{day} -> testing -> done\n",
                )
            _write(root / ".agents" / "comms" / "2026-12-23-identity-guard.live.txt", "secret_live_sidecar_marker\n")
            _write(root / ".agents" / "context-log" / "2026-12-23.md", "### [2026-12-23T01:00Z]\n- query: echo_loop_marker\n")

            with ctx_index.open_index(root, read_only=False) as idx:
                # Newest federation entry after </PROTOCOL> is indexed and searchable.
                fed_hits = idx.search_chunks("fedmarker23", limit=4, include_cold=False)
                self.assertTrue(fed_hits)
                self.assertNotIn("<PROTOCOL>", fed_hits[0]["content"])
                # Day 19 (> 3 days old) is Cold Tier.
                old_default = idx.search_chunks("fedmarker19", limit=4, include_cold=False)
                self.assertEqual(old_default, [])
                old_hist = idx.search_chunks("fedmarker19", limit=4, include_cold=True)
                self.assertTrue(old_hist)
                self.assertEqual(old_hist[0]["path"], ".agents/federation/2026-12-19.md")
                # `.live.txt` and `context-log/*.md` are never indexed.
                self.assertEqual(idx.search_chunks("secret_live_sidecar_marker", include_cold=True), [])
                self.assertEqual(idx.search_chunks("echo_loop_marker", include_cold=True), [])

    def test_consumer_repo_fileless_resolution_and_call_test_edges(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "AGENTS.md", "# AGENTS\nContract.\n")
            _write(root / "llms.txt", "# Root\n")
            _write(root / "app" / "llms.txt", "# App\n")
            _write(
                root / "app" / "billing" / "invoice_reconciler.py",
                "def reconcile_overdue_invoices(account_id, grace_days=7):\n"
                "    return {'account': account_id, 'grace_days': grace_days}\n",
            )
            _write(
                root / "app" / "cli.py",
                "from app.billing.invoice_reconciler import reconcile_overdue_invoices\n"
                "def main():\n    return reconcile_overdue_invoices('acct-1')\n",
            )
            _write(
                root / "tests" / "test_invoice_reconciler.py",
                "from app.billing.invoice_reconciler import reconcile_overdue_invoices\n"
                "def test_reconcile():\n    assert reconcile_overdue_invoices('a')['grace_days'] == 7\n",
            )
            _write(
                root / ".agents" / "memories" / "2026-12-22-10-memory.md",
                "- 10:00 `app/billing/invoice_reconciler.py`: never mutate `grace_days` default below 7 for EU VAT compliance.\n",
            )

            with ctx_index.open_index(root, read_only=False) as idx:
                cands = idx.resolve_candidate_files("fix overdue invoices reconciliation grace period")
                self.assertTrue(cands)
                self.assertEqual(cands[0]["path"], "app/billing/invoice_reconciler.py")
                rel = idx.related_for_paths(["app/billing/invoice_reconciler.py"])
                self.assertEqual(rel["dox"], ["llms.txt", "app/llms.txt"])
                self.assertIn("app/cli.py", rel["callers"])
                self.assertIn("tests/test_invoice_reconciler.py", rel["tests"])
                invs = idx.active_invariants_for(["app/billing/invoice_reconciler.py"], "grace_days overdue invoices")
                self.assertTrue(any("EU VAT compliance" in it["text"] for it in invs))

    def test_read_only_mode_creates_no_disk_artifacts_and_python_bm25_fallback_works(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "AGENTS.md", "# AGENTS\nContract.\n")
            _write(root / "pkg" / "router.py", "def dispatch_webhook_event(payload):\n    return payload\n")

            inj = engine.run_context_command(
                root,
                "Explain webhook event dispatch",
                profile="compact",
                read_only=True,
                json_out=False,
            )
            self.assertTrue(inj["provenance"]["read_only"])
            self.assertEqual(inj["budget"]["cap"], 900)
            self.assertFalse((root / ".agents" / "rag" / "context-index.db").exists())
            self.assertFalse((root / ".agents" / "context-log").exists())

            # Force pure-Python BM25 fallback and confirm it returns identical hits without FTS5.
            with mock.patch.object(ctx_index, "has_fts5_support", return_value=False):
                with ctx_index.open_index(root, read_only=True) as idx:
                    self.assertEqual(idx.backend, "python-bm25")
                    hits = idx.search_chunks("dispatch_webhook_event", limit=4)
                    self.assertTrue(hits)
                    self.assertEqual(hits[0]["path"], "pkg/router.py")


class TestContextSimReadPath(unittest.TestCase):
    """`--context` reads SIM; it never writes it, and a broken record degrades.

    The hot path must not turn an invalid `sim.json` into "no harness-edit history".
    """

    _ATTEMPT = {
        "round": 1,
        "accepted": True,
        "what": "Raise retrieval snippet window from 3 to 5 lines",
        "rationale": "Short windows hid the owning test next to the failing symbol",
        "files": ["src/context/scaffold.py"],
        "predicted": ["scaffold-owning-test"],
        "fixed": ["scaffold-owning-test"],
        "missed": [],
        "passed": 3,
        "total": 4,
        "domain": "context-compiler",
        "benchmark": "bench-context.py",
        "policy": "deterministic-v2",
        "harness_generation": 0,
        "recorded_at": "2026-12-26T22:00:00Z",
    }

    def _prime(self, root: Path, task: str) -> str:
        inj = engine.run_context_command(root, task, profile="compact", read_only=True)
        self.assertEqual(inj["provenance"]["read_only"], True)
        return engine.render_injection_text(inj)

    def test_matched_hit_reaches_envelope_without_mutating_sim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "AGENTS.md", "# AGENTS\nContract.\n")
            sim.seed_sim(root)
            sim.append_attempt(
                root, name="Short retrieval windows hid the owning test", attempt=dict(self._ATTEMPT)
            )
            sim_file = sim.sim_path(root)
            before = sim_file.read_bytes()

            text = self._prime(root, "fix the scaffold retrieval window truncation")

            self.assertIn("[sim] P1", text)
            self.assertIn("- sim: 1 problems / 1 attempts", text)
            self.assertNotIn("degraded=true", text)
            self.assertEqual(sim_file.read_bytes(), before, "--context mutated sim.json")

            unrelated = self._prime(root, "add a github actions badge to the readme")
            self.assertNotIn("[sim] P", unrelated)

    def test_matched_hit_reaches_envelope_at_default_route_and_compact_profile(self) -> None:
        # Regression: the full ~211-token hit block cannot fit the 15% invariants
        # cap at the default route budget (1200 -> 180) or compact profile
        # (900 -> 135). The adaptive compact tier must keep the hit visible.
        long_attempt = dict(self._ATTEMPT)
        long_attempt.update({
            "what": (
                "Add a deterministic SimMatch read path to --context (matched [sim] hits in "
                "invariants, sim: status line in orientation, sim-invalid degradation) and "
                "seed empty sim.json from context-seed/--rules"
            ),
            "rationale": "R" * 260,
            "files": [
                "src/context/sim.py", "src/context/engine.py",
                "src/context/context_harness.py", "AGENTS.md", "llms.txt",
                ".agents/llms.txt", "scripts/test-pqc-dist.sh",
            ],
            "predicted": ["a", "b", "c"],
            "fixed": ["a", "b", "c"],
            "benchmark": "unittest test_sim.py+test_index.py; scripts/test-pqc-dist.sh; --context-verify",
        })
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "AGENTS.md", "# AGENTS\nContract.\n")
            sim.seed_sim(root)
            sim.append_attempt(
                root,
                name="--context could not see past harness edits, so a fresh agent repeated or second-guessed them",
                attempt=long_attempt,
            )
            task = "Fresh agent repeats harness edits because context compiler cannot see them"
            for profile in (None, "compact", "standard", "deep"):
                with self.subTest(profile=profile):
                    inj = engine.run_context_command(root, task, profile=profile, read_only=True)
                    text = engine.render_injection_text(inj)
                    self.assertIn(
                        "[sim] P1", text,
                        f"hit vanished at profile={profile} (budget={inj.get('budget', {})})",
                    )
                    self.assertNotIn("degraded=true", text)

    def test_invalid_sim_degrades_instead_of_passing_as_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "AGENTS.md", "# AGENTS\nContract.\n")
            sim.sim_path(root).parent.mkdir(parents=True, exist_ok=True)
            sim.sim_path(root).write_text('{"format": "nope"}', encoding="utf-8")

            text = self._prime(root, "fix the scaffold retrieval window truncation")

            self.assertIn("- sim: invalid", text)
            self.assertIn("degraded=true", text)
            self.assertIn("sim-invalid", text)
            self.assertNotIn("[sim] P", text)

    def test_absent_sim_is_not_a_degradation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "AGENTS.md", "# AGENTS\nContract.\n")

            text = self._prime(root, "anything at all")

            self.assertIn("- sim: absent", text)
            self.assertNotIn("degraded=true", text)

    def test_invariants_non_starvation_and_single_sim_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "AGENTS.md", "# AGENTS\nContract.\n")
            _write(root / "src" / "scaffold.py", "def render_window():\n    return 5\n")
            _write(
                root / ".agents" / "memories" / "2026-12-28-05-memory.md",
                "- 05:00 `src/scaffold.py`: always preserve sibling invariant gotcha when rendering window.\n",
            )
            sim.seed_sim(root)
            sim.append_attempt(
                root,
                name="Short retrieval windows hid the owning test in scaffold",
                attempt=dict(self._ATTEMPT),
            )
            calls = []
            orig_read = sim.read_state

            def counting_read(repo_root):
                calls.append(repo_root)
                return orig_read(repo_root)

            orig_engine_read = engine.context_sim.read_state
            engine.context_sim.read_state = counting_read
            try:
                inj = engine.run_context_command(
                    root,
                    "Fix short retrieval windows in src/scaffold.py",
                    profile="compact",
                    read_only=True,
                )
            finally:
                engine.context_sim.read_state = orig_engine_read

            text = engine.render_injection_text(inj)
            self.assertEqual(len(calls), 1, f"expected single read_state call, got {len(calls)}")
            self.assertIn("[sim] P1", text)
            self.assertIn("ainish-context sim-show P1", text)
            self.assertIn("preserve sibling invariant gotcha", text)

    def test_sim_md_indexed_in_cold_tier_for_history_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "AGENTS.md", "# AGENTS\nContract.\n")
            sim.seed_sim(root)
            sim.append_attempt(
                root,
                name="UniqueHistoricalSimAnchor diagnosis",
                attempt=dict(self._ATTEMPT, what="UniqueHistoricalSimAnchor edit"),
            )
            with ctx_index.open_index(root, read_only=False) as idx:
                hot = idx.search_chunks("UniqueHistoricalSimAnchor", include_cold=False)
                cold = idx.search_chunks("UniqueHistoricalSimAnchor", include_cold=True)
            self.assertFalse(any(h["path"].endswith("SIM.md") for h in hot))
            self.assertTrue(any(h["path"].endswith("SIM.md") for h in cold))

    def test_orientation_surfaces_active_and_merged_sibling_worktrees(self) -> None:
        import os
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            repo.mkdir()
            def _g(*args: str, cwd: Path = repo) -> None:
                subprocess.run(["git", *args], cwd=str(cwd), check=True, capture_output=True, text=True)
            _g("init", "-b", "main")
            _g("config", "user.name", "Test Operator")
            _g("config", "user.email", "test@example.invalid")
            _write(repo / "AGENTS.md", "# AGENTS\nContract.\n")
            _g("add", "-A")
            _g("commit", "-m", "chore: init")
            # 1. A truly merged branch (distinct commit merged into main via --no-ff, clean worktree).
            _g("checkout", "-b", "feat/merged-stream")
            _write(repo / "merged.txt", "landed\n")
            _g("add", "-A")
            _g("commit", "-m", "feat: merged work")
            _g("checkout", "main")
            _g("merge", "--no-ff", "feat/merged-stream", "-m", "Merge feat/merged-stream")
            _g("worktree", "add", str(base / "wt-merged"), "feat/merged-stream")
            # 2. A freshly cut branch at main's tip with uncommitted edits (must be active, not merged).
            _g("worktree", "add", "-b", "feat/fresh-dirty", str(base / "wt-fresh"), "main")
            _write(base / "wt-fresh" / "wip.txt", "wip\n")
            # 3. An active unmerged branch with commits ahead of main.
            _g("worktree", "add", "-b", "feat/active-stream", str(base / "wt-active"), "main")
            _write(base / "wt-active" / "new.txt", "unmerged work\n")
            _g("add", "-A", cwd=base / "wt-active")
            _g("commit", "-m", "feat: active work", cwd=base / "wt-active")

            prev_cwd = os.getcwd()
            os.chdir(str(repo))
            try:
                orient = engine.render_orientation_section(repo, 400)
            finally:
                os.chdir(prev_cwd)
            self.assertIn("active worktrees (reuse active PR branch; do not stack duplicate PRs):", orient)
            self.assertIn("`feat/active-stream`", orient)
            self.assertIn("`feat/fresh-dirty`", orient)
            self.assertIn("merged worktrees (ready to sweep): `feat/merged-stream`", orient)

    def test_context_harness_validates_v2_and_legacy_v1_section_caps(self) -> None:
        import context_harness as ch

        v2 = dict(ch.BASE_PROFILE)
        self.assertEqual(ch.validate_profile(v2), [])
        v1 = dict(ch.BASE_PROFILE, section_caps={"orientation": 0.12, "retrieval": 0.54, "elephant": 0.20, "goldfish": 0.14})
        self.assertEqual(ch.validate_profile(v1), [])
        bad = dict(ch.BASE_PROFILE, section_caps={"orientation": 0.5, "scaffold": 0.5, "invariants": 0.2, "retrieval": 0.2})
        self.assertTrue(any("over 1.0" in e for e in ch.validate_profile(bad)))
        self.assertTrue(set(sim.ACCEPTANCE_MARKERS).issubset(set(ch.ACCEPTANCE_MARKERS)))

    def test_nested_dot_worktrees_never_indexed_with_or_without_git(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            _write(root / "src" / "real.py", "def real_live_fn():\n    return 42\n")
            _write(root / ".worktrees" / "wt-1" / "src" / "leaked.py", "def leaked_worktree_symbol():\n    return 99\n")
            _write(
                root / ".worktrees" / "wt-1" / ".agents" / "memories" / "2027-01-02-05-memory.md",
                "- leaked_worktree_memory_token should never enter index\n",
            )
            # Non-git rglob fallback MUST exclude `.worktrees/`
            files_nogit = ctx_index.list_repo_files(root)
            self.assertFalse(any(".worktrees" in f for f in files_nogit), files_nogit)
            with ctx_index.open_index(root, read_only=False, refresh=True) as idx:
                hits = idx.search_chunks("leaked_worktree_symbol leaked_worktree_memory_token", limit=5, include_cold=True)
                self.assertFalse(any(".worktrees" in str(h.get("path", "")) for h in hits), hits)
                self.assertFalse(any("leaked_worktree" in str(h.get("content", "")) for h in hits), hits)


if __name__ == "__main__":
    unittest.main()
