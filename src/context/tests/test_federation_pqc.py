"""Unit tests for PQC agent-read-only cross-machine federation CoD engine (`src/federation_pqc.py`)."""

import importlib.util
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FED_PATH = ROOT / "src" / "federation_pqc.py"
SPEC = importlib.util.spec_from_file_location("federation_pqc", FED_PATH)
fed = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fed)


def _fake(prefix: str, body: str = "0123456789abcdef") -> str:
    """A credential-*shaped* string assembled at runtime; never a literal in source."""
    return prefix + body


class FederationPQCTest(unittest.TestCase):
    def setUp(self):
        self._old_no_imm = os.environ.get("AINISH_FEDERATION_NO_IMMUTABLE")
        # Keep temp dir cleanup simple in Python tests while still testing POSIX 0444 read-only lock.
        os.environ["AINISH_FEDERATION_NO_IMMUTABLE"] = "1"
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.keys = self.root / "keys"

    def tearDown(self):
        for p in self.root.rglob("*"):
            if p.is_file() and not p.is_symlink():
                try:
                    os.chmod(p, 0o644)
                except OSError:
                    pass
        self.tmp.cleanup()
        if self._old_no_imm is None:
            os.environ.pop("AINISH_FEDERATION_NO_IMMUTABLE", None)
        else:
            os.environ["AINISH_FEDERATION_NO_IMMUTABLE"] = self._old_no_imm

    def _pair_identities(self):
        pub_a = fed.init_identity("mac-18gb", self.keys)
        pub_b = fed.init_identity("windows-128gb", self.keys)
        pub_a_path = self.keys / "mac-18gb" / "identity.pub.json"
        pub_b_path = self.keys / "windows-128gb" / "identity.pub.json"
        fed.trust_peer("mac-18gb", "windows-128gb", pub_b_path, self.keys)
        fed.trust_peer("windows-128gb", "mac-18gb", pub_a_path, self.keys)
        return pub_a, pub_b

    def test_pqc_roundtrip_union_merge_and_readonly_lock(self):
        self._pair_identities()
        src_a = self.root / "a-2026-11-25.md"
        dst_b = self.root / "b" / ".agents" / "federation" / "2026-11-25.md"
        env_path = self.root / "env.pqc.json"

        src_a.write_text(
            "# FEDERATION CoD — 2026-11-25\n\n---\n\n"
            "### [2026-11-25T13:00:00Z] mac-18gb | branch:feat/a | pr:#16 | tip:1111111 | state:pr-open\n"
            "- scope: src/a.py\n"
            "- cod: built a -> verified -> open PR\n"
            "- integrate: new-pr\n",
            encoding="utf-8",
        )
        dst_b.parent.mkdir(parents=True, exist_ok=True)
        dst_b.write_text(
            "# FEDERATION CoD — 2026-11-25\n\n---\n\n"
            "### [2026-11-25T13:05:00Z] windows-128gb | branch:feat/b | pr:none | tip:2222222 | state:wip\n"
            "- scope: src/b.py\n"
            "- cod: built b -> testing -> sync\n"
            "- integrate: standalone\n",
            encoding="utf-8",
        )

        fed.seal_envelope("mac-18gb", "windows-128gb", src_a, env_path, "2026-11-25", self.keys, repo_name="demo")
        raw_env = env_path.read_text(encoding="utf-8")
        # Plaintext CoD body must NOT appear in ciphertext envelope.
        self.assertNotIn("built a", raw_env)
        self.assertIn("ML-KEM-768", raw_env)
        self.assertIn("ML-DSA-65", raw_env)

        res = fed.open_envelope("windows-128gb", "mac-18gb", env_path, dst_b, self.keys)
        self.assertTrue(res["verified"])
        self.assertTrue(res["changed"])

        merged = dst_b.read_text(encoding="utf-8")
        self.assertIn("mac-18gb | branch:feat/a", merged)
        self.assertIn("windows-128gb | branch:feat/b", merged)
        # File must be locked read-only (no write bits).
        mode = stat.S_IMODE(dst_b.stat().st_mode)
        self.assertEqual(mode & 0o222, 0)

    def test_tampered_ciphertext_and_fingerprint_change_fail_closed(self):
        self._pair_identities()
        src_a = self.root / "a.md"
        dst_b = self.root / "b.md"
        env_path = self.root / "env.pqc.json"
        src_a.write_text(
            "### [2026-11-25T13:00:00Z] mac-18gb | branch:feat/a | pr:none | tip:1111111 | state:wip\n"
            "- cod: step1 -> step2\n",
            encoding="utf-8",
        )
        fed.seal_envelope("mac-18gb", "windows-128gb", src_a, env_path, "2026-11-25", self.keys)

        # Tamper with ciphertext -> AES-256-GCM fails closed.
        env_doc = json.loads(env_path.read_text(encoding="utf-8"))
        ct = bytearray(fed._b64d(env_doc["ciphertext_b64"]))
        ct[0] ^= 0xFF
        env_doc["ciphertext_b64"] = fed._b64e(bytes(ct))
        tampered = self.root / "tampered.pqc.json"
        tampered.write_text(json.dumps(env_doc), encoding="utf-8")
        with self.assertRaises(Exception):
            fed.open_envelope("windows-128gb", "mac-18gb", tampered, dst_b, self.keys)

        # Unexpected peer key rotation -> trust_peer fails closed.
        rogue_keys = self.root / "rogue-keys"
        fed.init_identity("mac-18gb", rogue_keys)
        rogue_pub = rogue_keys / "mac-18gb" / "identity.pub.json"
        with self.assertRaises(PermissionError):
            fed.trust_peer("windows-128gb", "mac-18gb", rogue_pub, self.keys)

    def test_secret_pii_bidi_scrubber_and_deterministic_snapshot(self):
        repo = self.root / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "feat/demo", str(repo)], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@example.com"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "t"], check=True)
        (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "app.py"], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-qm", "feat: test " + _fake("sk-"+"live-") + " /Users/alice/x \u202e"],
            check=True,
        )
        # Sensitive untracked file name must be redacted in scope.
        (repo / ".env.local").write_text("SECRET=abc\n", encoding="utf-8")

        res = fed.deterministic_snapshot(repo, "mac-18gb", "2026-11-25")
        dest = Path(res["dest"])
        text = dest.read_text(encoding="utf-8")
        self.assertNotIn(_fake("sk-"+"live-"), text)
        self.assertNotIn("/Users/alice", text)
        self.assertNotIn("\u202e", text)
        self.assertNotIn(".env.local", text)
        self.assertIn("[REDACTED-TOKEN]", text)
        self.assertIn("[redacted-path]", text)
        self.assertEqual(stat.S_IMODE(dest.stat().st_mode) & 0o222, 0)

    def test_sensitive_name_scrubber_closes_token_and_tunnel_gaps(self):
        """Names that previously sailed through must now collapse (2026-11-29 gap closure)."""
        for name in (
            "lr-inference.token",
            "tunnel.cred",
            "token.txt",
            "tunnel.json",
            "site.ovpn",
            "tauri-updater.key",
            "vault.pqc",
            "secrets.bundle.json",
            "id_ed25519",
        ):
            out = fed.scrub_text("before %s after" % name)
            self.assertNotIn(name, out, "leaked: %s -> %s" % (name, out))
            self.assertIn("[redacted-path]", out)

    def test_scrubber_redacts_host_port_url_but_preserves_timestamps(self):
        # Machine identifiers must survive; infrastructure identifiers must not.
        self.assertNotIn("attlocal.net", fed.scrub_text("on Mac.attlocal.net today"))
        self.assertNotIn("11434", fed.scrub_text("bound --port 11434"))
        self.assertNotIn("local-router.com", fed.scrub_text("see http://inference.local-router.com/x"))
        self.assertNotIn("/Users/someone", fed.scrub_text("at /Users/someone/code/x"))
        self.assertNotIn("0:0:0:0:0:0:0:1", fed.scrub_text("peer 0:0:0:0:0:0:0:1 connected"))
        # The entry header gate is keyed on the ISO-8601 stamp; it must not be mangled.
        ts = "2026-11-29T02:00:00Z"
        self.assertIn(ts, fed.scrub_text("### [%s] mac-18gb" % ts))
        self.assertIn("->", fed.scrub_text("built -> verified -> sync"))
        self.assertIn("ai.example.ainish-machine-watch", fed.scrub_text("ai.example.ainish-machine-watch"))

    def test_received_entries_are_scrubbed_not_just_generated_ones(self):
        """Receive-side gap: sensitive names inside a peer cod: line used to pass verbatim."""
        self._pair_identities()
        src_a = self.root / "a.md"
        dst_b = self.root / "b.md"
        env_path = self.root / "env.pqc.json"
        src_a.write_text(
            "### [2026-11-25T13:00:00Z] mac-18gb | branch:feat/a | pr:none | tip:1111111 | state:wip\n"
            "- cod: rotated vault.pqc and lr-inference.token -> verified -> sync\n"
            "- integrate: standalone\n",
            encoding="utf-8",
        )
        fed.seal_envelope("mac-18gb", "windows-128gb", src_a, env_path, "2026-11-25", self.keys)
        res = fed.open_envelope("windows-128gb", "mac-18gb", env_path, dst_b, self.keys)
        self.assertTrue(res["verified"])
        merged = dst_b.read_text(encoding="utf-8")
        self.assertNotIn("vault.pqc", merged)
        self.assertNotIn("lr-inference.token", merged)
        self.assertIn("[redacted-path]", merged)


    def _seal_and_open(self, body: str, date: str = "2026-11-29"):
        """Helper: seal `body` from mac-18gb and open it on windows-128gb."""
        self._pair_identities()
        src_a = self.root / "src.md"
        dst_b = self.root / "b" / ".agents" / "federation" / ("%s.md" % date)
        dst_b.parent.mkdir(parents=True, exist_ok=True)
        env_path = self.root / "env.pqc.json"
        src_a.write_text(body, encoding="utf-8")
        fed.seal_envelope("mac-18gb", "windows-128gb", src_a, env_path, date, self.keys)
        res = fed.open_envelope("windows-128gb", "mac-18gb", env_path, dst_b, self.keys)
        return res, dst_b.read_text(encoding="utf-8")

    def test_jobs_lines_survive_the_signed_roundtrip(self):
        res, merged = self._seal_and_open(
            "# FEDERATION CoD — 2026-11-29\n\n---\n\n"
            "### [2026-11-29T02:00:00Z] mac-18gb | branch:automations | pr:none | tip:0000000 | state:ready\n"
            "- jobs: kind=launchd-agent label-class=agent-harness cadence-class=always-on scope-class=user-session domain-class=infra n=2\n"
            "- jobs: record=sync-fleet status=active cadence-class=minutes purpose-class=sync\n"
            "- jobs: root-cron=unknown\n"
        )
        self.assertTrue(res["verified"])
        self.assertIn("label-class=agent-harness", merged)
        self.assertIn("record=sync-fleet", merged)
        self.assertIn("root-cron=unknown", merged)

    def test_forged_jobs_line_is_dropped_on_receive_not_truncated(self):
        """A peer cannot smuggle free text past the allowlist inside a - jobs: line."""
        res, merged = self._seal_and_open(
            "### [2026-11-29T02:00:00Z] mac-18gb | branch:automations | pr:none | tip:0000000 | state:ready\n"
            "- jobs: kind=launchd-agent label-class=agent-harness cadence-class=always-on scope-class=user-session domain-class=infra n=1\n"
            "- jobs: kind=launchd-agent label-class=agent-harness cadence-class=always-on scope-class=user-session domain-class=infra n=1 path=/Users/someone/.ssh/id_ed25519\n"
            "- jobs: kind=launchd-agent label-class=com.localrouter.tunnel cadence-class=always-on scope-class=network-expose domain-class=infra n=1\n"
            "- cod: free prose that is not a jobs line -> survives as normal cod text\n"
        )
        self.assertTrue(res["verified"])
        self.assertNotIn("id_ed25519", merged)
        self.assertNotIn("com.localrouter.tunnel", merged)
        self.assertNotIn("/Users/", merged)
        # The valid line survives; the prose cod: line survives; only the forgeries go.
        self.assertIn("label-class=agent-harness", merged)
        self.assertIn("free prose that is not a jobs line", merged)

    def test_sealed_ledger_leak_probe(self):
        """End-to-end: what a peer ends up holding must contain no infrastructure token."""
        res, merged = self._seal_and_open(
            "### [2026-11-29T02:00:00Z] mac-18gb | branch:automations | pr:none | tip:0000000 | state:ready\n"
            "- jobs: kind=launchd-agent label-class=trading-supervisor cadence-class=always-on scope-class=user-session domain-class=finance n=1\n"
            "- jobs: kind=launchd-agent label-class=egress-tunnel cadence-class=always-on scope-class=network-expose domain-class=infra n=1\n"
            "- jobs: launchd=parse-failed\n"
            "- jobs: root-cron=unknown\n"
        )
        self.assertTrue(res["verified"])
        for tok in (
            "/Users/", "/Volumes/", "/opt/", "attlocal", ".local", ".token", ".pem",
            ":1143", ":5432", "http://", "https://", "cloudflared", "localrouter",
            "ollama", "postgre", "robinhood", "alpaca", "hermes", "ainish", "someone",
            "Mac.", ".plist", "vault", "secret", "finance\U0001f4c8",
        ):
            self.assertNotIn(tok, merged, "leaked %r into the peer ledger" % tok)
        # The classes still tell the peer what runs and when.
        self.assertIn("label-class=trading-supervisor", merged)
        self.assertIn("label-class=egress-tunnel", merged)
        self.assertIn("cadence-class=always-on", merged)
        self.assertIn("root-cron=unknown", merged)

    def test_automation_state_replaces_by_key_not_union_append(self):
        """Hourly re-emission must not triple the daily ledger."""
        repo = self.root / "repo"
        (repo / ".agents" / "federation").mkdir(parents=True)
        dest = repo / ".agents" / "federation" / "2026-11-29.md"

        def census(ts, n):
            return (
                "### [%s] mac-18gb | branch:automations | pr:none | tip:0000000 | state:ready\n"
                "- jobs: kind=launchd-agent label-class=db cadence-class=always-on scope-class=user-session domain-class=infra n=%d"
                % (ts, n)
            )

        fed.merge_federation_entries(dest, [census("2026-11-29T01:00:00Z", 1)], date_str="2026-11-29")
        fed.merge_federation_entries(dest, [census("2026-11-29T02:00:00Z", 2)], date_str="2026-11-29")
        fed.merge_federation_entries(dest, [census("2026-11-29T03:00:00Z", 3)], date_str="2026-11-29")
        text = dest.read_text(encoding="utf-8")

        self.assertEqual(text.count("branch:automations"), 1, "state must replace, not accumulate")
        self.assertIn("n=3", text)
        self.assertNotIn("n=1", text)
        self.assertNotIn("n=2", text)

    def test_event_blocks_still_union_append_alongside_state(self):
        repo = self.root / "repo2"
        (repo / ".agents" / "federation").mkdir(parents=True)
        dest = repo / ".agents" / "federation" / "2026-11-29.md"
        state = ("### [2026-11-29T01:00:00Z] mac-18gb | branch:automations | pr:none | tip:0000000 | state:ready\n"
                 "- jobs: root-cron=unknown")
        ev_a = ("### [2026-11-29T02:00:00Z] mac-18gb | branch:feat/a | pr:none | tip:1111111 | state:wip\n"
                "- cod: step1 -> step2")
        ev_b = ("### [2026-11-29T03:00:00Z] windows-128gb | branch:feat/b | pr:none | tip:2222222 | state:wip\n"
                "- cod: step3 -> step4")
        fed.merge_federation_entries(dest, [state, ev_a], date_str="2026-11-29")
        fed.merge_federation_entries(dest, [state, ev_b], date_str="2026-11-29")
        text = dest.read_text(encoding="utf-8")
        self.assertIn("feat/a", text)
        self.assertIn("feat/b", text)
        self.assertEqual(text.count("branch:automations"), 1)


    def test_validated_dotted_machine_names_survive_the_hostname_scrubber(self):
        """Regression: MACHINE_RE permits dots, so `web.home` is a LEGAL machine name.

        The hostname pattern once rewrote it to `<host>` in the entry header, destroying the
        identity and collapsing every dotted machine onto one replace-by-key slot.
        """
        for machine in ("web.home", "dev.box.lan", "node.internal", "mac-18gb"):
            blk = (
                "### [2026-11-29T02:00:00Z] %s | branch:feat/x | pr:none | tip:1111111 | state:wip\n"
                "- cod: a -> b -> c" % machine
            )
            out = fed.scrub_entry_block(blk)
            self.assertIsNotNone(out, machine)
            self.assertIn("] %s | branch:" % machine, out.splitlines()[0], machine)
            self.assertEqual(fed._entry_machine(out), machine)
            self.assertNotIn("<host>", out)

        # The machine slot is still scrubbed when it is NOT a legal machine name.
        forged = "### [2026-11-29T02:00:00Z] " + _fake("sk-"+"live-") + " | branch:b | pr:none | tip:1 | state:wip\n- cod: x"
        self.assertNotIn(_fake("sk-"+"live-"), fed.scrub_entry_block(forged))


    def test_scrubber_does_not_mangle_legitimate_commit_and_branch_text(self):
        """Over-match regressions: real cod:/branch: content must survive intact."""
        # Flag names that merely CONTAIN a secret word are not secrets.
        for text in (
            "feat(cli): add --keychain flag then --port flag",
            "feat: --tokenizer --keyword --monkey-patch",
            "feat: --no-ff-peers and --ff-peers",
        ):
            self.assertEqual(fed.scrub_text(text), text)
        # Dotted branch names and paths are content, not hostnames.
        for text in ("feat/my.home", "release/1.0.local", "fix/db.lan",
                     "feat/agent.home.assistant", "src/local/README", "config/lan.md"):
            self.assertEqual(fed.scrub_text(text), text)
        # MAC addresses and hex ids are not IPv6.
        self.assertEqual(fed.scrub_text("nic aa:bb:cc:dd:ee:ff"), "nic aa:bb:cc:dd:ee:ff")
        self.assertIn("1f:2e:3d:4c:5b:6a:7f", fed.scrub_text("sha 1f:2e:3d:4c:5b:6a:7f"))

    def test_scrubber_still_catches_secrets_and_real_infrastructure(self):
        """The over-match fix must not open a hole."""
        cases = {
            "--db-password hunter2": "hunter2",
            "--token abc123def456": "abc123def456",
            "--api-key sk_live_xyz": "sk_live_xyz",
            "password=hunter2": "hunter2",
            "bound --port 11434": "11434",
            "serve --host 10.0.0.5": "10.0.0.5",
            "connect 127.0.0.1:11434": "11434",
            "host Mac.attlocal.net": "attlocal.net",
            "peer fe80::1 up": "fe80::1",
            "full 2001:0db8:85a3:0000:0000:8a2e:0370:7334": "2001:0db8",
        }
        for text, needle in cases.items():
            self.assertNotIn(needle, fed.scrub_text(text), text)


    def test_peer_cannot_replace_another_machines_census(self):
        """Critical: a forged header claimed another machine and replaced its census."""
        import tempfile as _tf
        genuine = ("### [2026-11-29T01:00:00Z] mac-18gb | branch:automations | pr:none | tip:0000000 | state:ready\n"
                   "- jobs: kind=launchd-agent label-class=db cadence-class=always-on scope-class=user-session domain-class=infra n=3")
        forged = ("### [2026-11-29T23:00:00Z] mac-18gb | branch:automations | pr:none | tip:0000000 | state:ready\n"
                  "- jobs: kind=launchd-agent label-class=db cadence-class=always-on scope-class=user-session domain-class=infra n=1")
        own = ("### [2026-11-29T23:00:00Z] peer-evil | branch:automations | pr:none | tip:0000000 | state:ready\n"
               "- jobs: kind=launchd-agent label-class=updater cadence-class=daily scope-class=user-session domain-class=unknown n=2")
        d = Path(_tf.mkdtemp())
        dest = d / "2026-11-29.md"
        fed.merge_federation_entries(dest, [genuine], date_str="2026-11-29")
        fed.merge_federation_entries(dest, [forged, own], date_str="2026-11-29", sender="peer-evil")
        text = dest.read_text()
        self.assertIn("n=3", text, "genuine census was overwritten")
        self.assertNotIn("n=1", text, "forged census was accepted")
        self.assertIn("peer-evil | branch:automations", text, "peer's own census must be accepted")

    def test_secret_shaped_jobs_line_never_reaches_the_ledger(self):
        """Critical: `- jobs:` bypassed scrub_text, so a secret token survived verbatim."""
        blk = (
            "### [2026-11-29T02:00:00Z] mac-18gb | branch:b | pr:none | tip:1111111 | state:wip\n"
            "- cod: leaked " + _fake("sk-"+"proj-") + " here\n"
            "- jobs: record=" + _fake("sk-"+"proj-") + " status=active cadence-class=daily purpose-class=infra\n"
            "- jobs: launchd=" + _fake("xo"+"xb-"+"1234567890-") + "\n"
            "- jobs: root-cron=unknown\n"
        )
        out = fed.scrub_entry_block(blk)
        self.assertNotIn(_fake("sk-"+"proj-"), out)
        self.assertNotIn(_fake("xo"+"xb-"+"1234567890-"), out)
        # Valid lines still survive the same scrub.
        self.assertIn("- jobs: root-cron=unknown", out)



if __name__ == "__main__":
    unittest.main()
