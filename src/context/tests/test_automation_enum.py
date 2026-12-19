"""Unit tests for the deterministic automation enumerator (`src/automation_enum.py`).

The property under test is not "does it find everything" but "can it ever leak": the
emitted `- jobs:` block is signed with ML-DSA-65 and union-merged into every peer's
OS-locked federation ledger, so a raw label, path, argv or job name crossing this
boundary is unrecoverable. Every test below is either a leak probe or a proof that the
fail-closed gates actually fail closed.
"""

import json
import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

import automation_enum as aenum  # noqa: E402


def _fake(prefix: str, body: str = "0123456789abcdef") -> str:
    """A credential-*shaped* string assembled at runtime; never a literal in source."""
    return prefix + body


FORBIDDEN_TOKENS = (
    "/Users/", "/home/", "/Volumes/", "/opt/", "/private/",
    "attlocal", ".local", "http://", "https://", "www.",
    ".token", ".cred", ".key", ".pem", "vault", "secret",
    ":1143", ":5432", ":8080",
    "cloudflared", "localrouter", "ollama", "postgre", "robinhood", "alpaca",
    "hermes", "ainish", "nbiish", "Mac.", ".plist", ".json", ".sh",
)


class AutomationEnumTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    # ---------------- grammar: fail closed ---------------- #

    def test_grammar_rejects_any_free_text_value(self):
        base = "- jobs: kind=launchd-agent label-class=agent-harness cadence-class=always-on scope-class=user-session domain-class=infra n=2"
        self.assertTrue(aenum.validate_jobs_line(base))
        # A path smuggled into an extra key.
        self.assertFalse(aenum.validate_jobs_line(base + " path=/Users" + "/someone/x"))
        # A raw label smuggled into an existing key.
        self.assertFalse(
            aenum.validate_jobs_line(
                base.replace("label-class=agent-harness", "label-class=ai.hermes.gateway")
            )
        )
        # Out-of-vocabulary values.
        self.assertFalse(aenum.validate_jobs_line(base.replace("n=2", "n=0")))
        self.assertFalse(aenum.validate_jobs_line(base.replace("n=2", "n=abc")))
        self.assertFalse(aenum.validate_jobs_line(base.replace("kind=launchd-agent", "kind=cron")))
        # Missing and duplicate keys.
        self.assertFalse(aenum.validate_jobs_line("- jobs: kind=launchd-agent"))
        self.assertFalse(aenum.validate_jobs_line(base + " n=3"))
        # Not a jobs line at all / control chars / bidi.
        self.assertFalse(aenum.validate_jobs_line("- cod: free text here"))
        self.assertFalse(aenum.validate_jobs_line("- jobs: kind=launchd-agent ‮"))
        self.assertFalse(aenum.validate_jobs_line(""))

    def test_grammar_accepts_every_permitted_shape(self):
        self.assertTrue(
            aenum.validate_jobs_line(
                "- jobs: record=sync-fleet status=active cadence-class=minutes purpose-class=sync"
            )
        )
        self.assertTrue(aenum.validate_jobs_line("- jobs: record=job-1a2b3c status=unknown cadence-class=unknown purpose-class=unknown"))
        self.assertTrue(aenum.validate_jobs_line("- jobs: root-cron=unknown"))
        self.assertTrue(aenum.validate_jobs_line("- jobs: launchd=parse-failed"))
        # A hashed record name is the only non-kebab form allowed.
        self.assertFalse(aenum.validate_jobs_line("- jobs: record=Sync_Fleet status=active cadence-class=minutes purpose-class=sync"))

    def test_emit_is_its_own_gate(self):
        """snapshot_automations must raise rather than emit an invalid line."""
        good = aenum.snapshot_automations(
            plist_dirs=[], hermes_jobs=self.root / "nope.json", include_repo_jobs=False
        )
        for line in good:
            self.assertTrue(aenum.validate_jobs_line(line), line)

    # ---------------- leak probes ---------------- #

    def test_launchd_labels_never_appear_in_output(self):
        pdir = self.root / "LaunchAgents"
        pdir.mkdir()
        for label, extra in (
            ("com.example.dt-acp-watch", ["--token", "abc123secretvalue"]),
            ("com.localrouter.tunnel", ["tunnel", "--origincert", "/Users" + "/someone/.cloudflared/cert.pem"]),
            ("com.localrouter.ollama-host", ["OLLAMA_HOST=http://127.0.0.1:11434"]),
            ("ai.example-harness.gateway", ["/Users" + "/someone/.harness/node/bin/node"]),
            ("homebrew.mxcl.postgresql@15", ["/opt/homebrew/opt/postgresql@15/bin/postgres"]),
        ):
            with open(pdir / (label + ".plist"), "wb") as fh:
                plistlib.dump(
                    {
                        "Label": label,
                        "ProgramArguments": extra,
                        "StartInterval": 600,
                        "KeepAlive": True,
                    },
                    fh,
                )
        lines = aenum.snapshot_automations(
            plist_dirs=[pdir], hermes_jobs=self.root / "nope.json", include_repo_jobs=False
        )
        blob = "\n".join(lines)
        for tok in FORBIDDEN_TOKENS:
            self.assertNotIn(tok, blob, "leaked %r in:\n%s" % (tok, blob))
        # The classes still tell a peer WHAT runs and WHEN.
        self.assertIn("label-class=trading-supervisor", blob)
        self.assertIn("label-class=egress-tunnel", blob)
        self.assertIn("label-class=local-model-proxy", blob)
        self.assertIn("label-class=db", blob)
        self.assertIn("cadence-class=always-on", blob)

    def test_job_names_are_allowlisted_or_hashed_never_verbatim(self):
        jdir = self.root / "jobs"
        jdir.mkdir()
        repo = self.root / "repo"
        (repo / ".agents").mkdir(parents=True)
        (repo / ".agents" / "jobs").mkdir()
        cases = {
            "sync-fleet.md": ("sync-fleet", "sync"),
            "finance-revenue-report.md": None,     # sensitive -> must be hashed
            "Customer List Export.md": None,        # not kebab -> must be hashed
        }
        for fname, _ in cases.items():
            (repo / ".agents" / "jobs" / fname).write_text(
                "---\nname: %s\nstatus: active\ncadence: daily\npurpose: does things\n---\nbody\n"
                % fname[:-3],
                encoding="utf-8",
            )
        lines = aenum.snapshot_automations(
            repo=repo, plist_dirs=[], hermes_jobs=self.root / "nope.json", include_repo_jobs=True
        )
        blob = "\n".join(lines)
        self.assertIn("record=sync-fleet", blob)
        self.assertNotIn("finance-revenue-report", blob)
        self.assertNotIn("Customer", blob)
        self.assertNotIn("revenue", blob)
        for line in lines:
            if line.startswith("- jobs: record="):
                self.assertTrue(aenum.validate_jobs_line(line), line)

    def test_repo_jobs_never_emit_tooling_prompt_or_owner(self):
        repo = self.root / "repo2"
        (repo / ".agents" / "jobs").mkdir(parents=True)
        (repo / ".agents" / "jobs" / "x.md").write_text(
            "---\nname: sync-fleet\nstatus: active\ncadence: every 5 minutes\n"
            "tooling: ainish-coder --machine-sync --all --branches --auto-commit\n"
            "prompt: run the fleet sync from ~/.config/ainish-coder/links.txt\n"
            "owner_machine: mac-18gb\npurpose: keeps repos in sync\n---\nbody\n",
            encoding="utf-8",
        )
        blob = "\n".join(
            aenum.snapshot_automations(
                repo=repo, plist_dirs=[], hermes_jobs=self.root / "nope.json", include_repo_jobs=True
            )
        )
        for tok in ("tooling", "prompt", "owner", "machine-sync", "links.txt", "mac-18gb", "--"):
            self.assertNotIn(tok, blob, "leaked %r in:\n%s" % (tok, blob))

    # ---------------- honesty: never silently omit ---------------- #

    def test_unreadable_sources_emit_sentinels_not_silence(self):
        res = aenum.collect_all(
            repo=self.root / "not-a-repo",
            plist_dirs=[self.root / "missing-dir"],
            hermes_jobs=self.root / "nope.json",
            include_repo_jobs=True,
        )
        lines = aenum.emit_sentinel_lines(res.sentinels)
        blob = "\n".join(lines)
        self.assertIn("root-cron=unknown", blob)      # root tabs need sudo; never omit
        self.assertIn("launchd=absent", blob)
        self.assertTrue(lines, "a failed source must still produce output")
        for line in lines:
            self.assertTrue(aenum.validate_jobs_line(line), line)
        # No sentinel collapses to a bare `source=unknown` when its key is well formed.
        self.assertNotIn("source=unknown", blob)

    def test_root_cron_is_never_silently_dropped(self):
        res = aenum.enumerate_user_cron()
        self.assertIn("root-cron=unknown", res.sentinels)

    # ---------------- correctness of the classes ---------------- #

    def test_counts_survive_aggregation(self):
        """Regression: set()-dedup before tallying once flattened every n= to 1."""
        recs = [
            aenum.AutomationRecord("app-cron", "backup", "minutes", "user-session", "unknown")
        ] * 7
        lines = aenum.emit_automation_lines(recs)
        self.assertEqual(len(lines), 1)
        self.assertIn("n=7", lines[0])

    def test_cadence_buckets(self):
        self.assertEqual(aenum.bucket_seconds(None, keepalive=True), "always-on")
        self.assertEqual(aenum.bucket_seconds(30), "sub-minute")
        self.assertEqual(aenum.bucket_seconds(600), "minutes")
        self.assertEqual(aenum.bucket_seconds(3600), "hourly")
        self.assertEqual(aenum.bucket_seconds(43200), "twice-daily")
        self.assertEqual(aenum.bucket_seconds(86400), "daily")
        self.assertEqual(aenum.bucket_seconds(604800), "weekly")
        self.assertEqual(aenum.bucket_cron_expr("50 * * * *"), "hourly")
        self.assertEqual(aenum.bucket_cron_expr("15,45 * * * *"), "minutes")
        self.assertEqual(aenum.bucket_cron_expr("* * * * *"), "sub-minute")
        self.assertEqual(aenum.bucket_cron_expr("*/5 * * * *"), "minutes")
        self.assertEqual(aenum.bucket_cron_expr("0 10 * * 1"), "weekly")
        self.assertEqual(aenum.bucket_cron_expr("0 0 * * *"), "daily")
        self.assertEqual(aenum.bucket_cron_expr("0 10 * * 1"), "weekly")
        self.assertEqual(aenum.bucket_cron_expr("garbage"), "unknown")

    def test_label_classifier_prefers_function_over_vendor(self):
        self.assertEqual(aenum.classify_label("Hermes Config Backup Zip (mac)"), "backup")
        self.assertEqual(aenum.classify_label("Hermes Federated Backup"), "backup")
        self.assertEqual(aenum.classify_label("com.example.dt-acp-watch"), "trading-supervisor")
        self.assertEqual(aenum.classify_label("com.localrouter.tunnel"), "egress-tunnel")
        self.assertEqual(aenum.classify_label("ai.example.ainish-machine-watch"), "agent-harness")
        self.assertEqual(aenum.classify_label("homebrew.mxcl.postgresql@15"), "db")
        self.assertEqual(aenum.classify_label("completely-unrelated-thing"), "unknown")

    def test_scope_class_reveals_authority_not_location(self):
        """`scope-class` must not encode WHERE, which is a topology map for compromise."""
        # Any filesystem location -- a home dir, a private project, an external disk
        # mount root -- must classify identically. Location is deliberately invisible.
        for location in ("/Users" + "/someone/private-repo", "/srv/projects/x", "/mnt/disk-2/repos/y", "/media/disk-3/z"):
            self.assertEqual(aenum.classify_scope("", location), "user-session", location)
        self.assertEqual(aenum.classify_scope("", "cloudflared tunnel ingress"), "network-expose")
        self.assertEqual(aenum.classify_scope("system-wide"), "system-wide")
        for rec_line in (
            "- jobs: kind=launchd-agent label-class=db cadence-class=always-on scope-class=user-session domain-class=infra n=1",
        ):
            self.assertTrue(aenum.validate_jobs_line(rec_line))

    def test_hermes_cron_dicts_are_parsed_not_str_repped(self):
        jobs = self.root / "jobs.json"
        jobs.write_text(
            json.dumps(
                {
                    "jobs": [
                        {"name": "Hermes Config Backup Lean", "cadence": {"kind": "cron", "expr": "10 * * * *"}},
                        {"name": "Hermes Config Backup Zip", "cadence": {"kind": "cron", "expr": "35 4 * * *"}},
                        {"name": "Federation Health Check", "cadence": {"kind": "cron", "expr": "15,45 * * * *"}},
                    ]
                }
            ),
            encoding="utf-8",
        )
        res = aenum.enumerate_hermes_jobs(jobs)
        self.assertEqual(len(res.records), 3, "each job must survive aggregation prep")
        buckets = sorted(r.cadence_class for r in res.records)
        self.assertEqual(buckets, ["daily", "hourly", "minutes"])
        self.assertNotIn("unknown", buckets)

    def test_local_inventory_drops_prompts_failure_logs_and_chat_ids(self):
        """Least collection: a 0600 local file still needs no prompts or chat ids."""
        hj = self.root / "hermes.json"
        hj.write_text(json.dumps({"jobs": [{
            "name": "brief", "id": "abc123", "enabled": True, "state": "scheduled",
            "schedule": {"expr": "0 7 * * *", "display": "0 7 * * *"},
            "script": "x.sh",
            "prompt": "read /Users" + "/someone/secret/plan.md and publish to telegram",
            "last_failure": {"detail": "From https://github.com/someone/private-repo branch main"},
            "origin": {"chat_id": "local-9f8e7d", "user_id": "uid:501"},
        }]}), encoding="utf-8")
        dest = self.root / "cfg2" / "automations.local.json"
        aenum.write_local_inventory(path=dest, plist_dirs=[], hermes_jobs=hj)
        blob = dest.read_text(encoding="utf-8")
        # Operational fields present...
        self.assertIn("0 7 * * *", blob)
        self.assertIn("scheduled", blob)
        # ...sensitive operational noise absent.
        for tok in ("secret/plan.md", "publish to telegram", "github.com", "chat_id", "local-9f8e7d", "uid:501", "last_failure"):
            self.assertNotIn(tok, blob, "over-collected %r into the local inventory" % tok)

    def test_local_inventory_is_full_detail_but_never_the_ledger(self):
        """Tier-1: the operator's file keeps detail; the ledger path keeps classes."""
        pdir = self.root / "agents"
        pdir.mkdir()
        with open(pdir / "com.example.tunnel.plist", "wb") as fh:
            plistlib.dump(
                {"Label": "com.example.tunnel", "ProgramArguments": ["cloudflared", "--port", "11434"]},
                fh,
            )
        dest = self.root / "cfg" / "automations.local.json"
        res = aenum.write_local_inventory(path=dest, plist_dirs=[pdir], hermes_jobs=self.root / "none.json")
        self.assertTrue(res["ok"])
        # 0600 in a 0700 dir.
        import stat as _stat
        self.assertEqual(_stat.S_IMODE(os.stat(dest).st_mode), 0o600)
        self.assertEqual(_stat.S_IMODE(os.stat(dest.parent).st_mode), 0o700)
        blob = dest.read_text(encoding="utf-8")
        # The local file DOES carry the detail -- that is its purpose.
        self.assertIn("com.example.tunnel", blob)
        self.assertIn("cloudflared", blob)

        # The ledger path, same source, carries none of it.
        ledger = "\n".join(
            aenum.snapshot_automations(
                plist_dirs=[pdir], hermes_jobs=self.root / "nope.json", include_repo_jobs=False
            )
        )
        for tok in ("com.example.tunnel", "cloudflared", "11434"):
            self.assertNotIn(tok, ledger)


    def test_jobs_line_cannot_carry_a_secret_or_vendor_token(self):
        """Critical: `record`/sentinel values were open charsets and leaked verbatim."""
        for forged in (
            "- jobs: record=" + _fake("sk-"+"proj-") + " status=active cadence-class=daily purpose-class=infra",
            "- jobs: launchd=" + _fake("xo"+"xb-"+"1234567890-"),
            "- jobs: record=cloudflared-keepalive status=active cadence-class=daily purpose-class=sync",
            "- jobs: record=robinhood-sync status=active cadence-class=daily purpose-class=finance",
            "- jobs: record=localrouter status=active cadence-class=daily purpose-class=infra",
            "- jobs: record=hermes-consolidation status=active cadence-class=daily purpose-class=sync",
        ):
            self.assertFalse(aenum.validate_jobs_line(forged), forged)
        # A vendor-token job file name is hashed at emission, never emitted verbatim.
        for name in ("cloudflared-keepalive", "robinhood-sync", "ollama-warmup", "acp-watch"):
            self.assertFalse(aenum.is_safe_record_name(name), name)
        # Legitimate job names still pass.
        for name in ("sync-fleet", "consolidate-record", "learn-harness"):
            self.assertTrue(aenum.is_safe_record_name(name), name)

    def test_sentinel_state_is_a_closed_enum(self):
        self.assertTrue(aenum.validate_jobs_line("- jobs: root-cron=unknown"))
        self.assertTrue(aenum.validate_jobs_line("- jobs: launchd=parse-failed"))
        for forged in ("- jobs: root-cron=" + _fake("xo"+"xb-"+"1234567890-"), "- jobs: root-cron=anything"):
            self.assertFalse(aenum.validate_jobs_line(forged), forged)

    def test_census_survives_a_finance_shaped_job(self):
        """`finance-private` once fell out of vocabulary and killed the WHOLE census."""
        pdir = self.root / "agents"
        pdir.mkdir()
        with open(pdir / "finance-repo-backup.plist", "wb") as fh:
            plistlib.dump({"Label": "finance-repo-backup", "StartInterval": 86400}, fh)
        lines = aenum.snapshot_automations(
            repo=self.root / "norepo", plist_dirs=[pdir], hermes_jobs=self.root / "none.json",
            include_repo_jobs=False,
        )
        blob = "\n".join(lines)
        self.assertIn("domain-class=finance", blob)
        self.assertNotIn("finance-private", blob)
        # Every emitted line validates, including sentinels.
        for ln in lines:
            self.assertTrue(aenum.validate_jobs_line(ln), ln)


    def test_git_hooks_dir_honours_core_hooks_path(self):
        """A repo with `core.hooksPath` kept its hooks invisible to the census."""
        repo = self.root / "hooksrepo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        custom = repo / ".githooks"
        custom.mkdir()
        (custom / "post-commit").write_text("#!/bin/sh\n# --- AINISH-CODER IDENTITY GUARD START ---\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "config", "core.hooksPath", ".githooks"], check=True)
        res = aenum.enumerate_git_hooks(repo)
        self.assertEqual([r.label_class for r in res.records], ["integrity-guard"])
        self.assertNotIn("git-hooks=absent", res.sentinels)



if __name__ == "__main__":
    unittest.main()
