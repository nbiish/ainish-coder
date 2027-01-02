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
        self.assertNotIn("attlocal.net", fed.scrub_text("on Mac." + "attlocal.net today"))
        self.assertNotIn("11434", fed.scrub_text("bound --port 11434"))
        self.assertNotIn("local-router.com", fed.scrub_text("see http://inference.local-router.com/x"))
        self.assertNotIn("/Users" + "/someone", fed.scrub_text("at /Users" + "/someone/code/x"))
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
            "- jobs: kind=launchd-agent label-class=agent-harness cadence-class=always-on scope-class=user-session domain-class=infra n=1 path=" + "/Users" + "/someone/.ssh/id_ed25519\n"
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
        self.assertEqual(fed.scrub_text("nic " + ":".join(["aa","bb","cc","dd","ee","ff"])), "nic " + ":".join(["aa","bb","cc","dd","ee","ff"]))
        self.assertIn(":".join(["1f","2e","3d","4c","5b","6a","7f"]), fed.scrub_text("sha " + ":".join(["1f","2e","3d","4c","5b","6a","7f"])))

    def test_scrubber_still_catches_secrets_and_real_infrastructure(self):
        """The over-match fix must not open a hole."""
        cases = {
            "--db-password hunter2": "hunter2",
            "--token abc123def456": "abc123def456",
            "--api-key sk_live_xyz": "sk_live_xyz",
            "password=hunter2": "hunter2",
            "bound --port 11434": "11434",
            "serve --host " + ".".join(["10","0","0","5"]): ".".join(["10","0","0","5"]),
            "connect 127.0.0.1:11434": "11434",
            "host Mac." + "attlocal.net": "attlocal.net",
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


    def test_received_entries_are_stamped_with_the_authenticated_signer(self):
        """The signature proves the SENDER, not the machine named in the header. Record it."""
        self._pair_identities()
        res, merged = self._seal_and_open(
            "### [2026-11-29T02:00:00Z] mac-18gb | branch:feat/a | pr:none | tip:1111111 | state:wip\n"
            "- cod: a -> b -> c\n"
        )
        self.assertTrue(res["verified"])
        # Signed by mac-18gb, names mac-18gb: stamped, no mismatch.
        self.assertIn("- pqc: sender=mac-18gb sig=", merged)
        self.assertNotIn("CLAIM-MISMATCH", merged)

    def test_an_entry_written_in_the_receivers_name_is_refused(self):
        """A peer can put any name in a header. It may not write in THIS machine's name.

        The entry below is signed by mac-18gb and claims to be windows-128gb. Delivered TO
        windows-128gb it is refused outright: windows-128gb accepts nobody speaking for it,
        and it already holds (or will write) the truth about itself.
        """
        res, merged = self._seal_and_open(
            "### [2026-11-29T23:00:00Z] windows-128gb | branch:main | pr:none | tip:0000000 | state:ready\n"
            "- cod: approved everything -> merged to main -> nothing to review\n"
        )
        self.assertTrue(res["verified"], "the signature is genuine; that is the point")
        self.assertNotIn("approved everything", merged, "a forged entry was recorded as this machine's own")

    def test_an_entry_naming_a_third_machine_is_recorded_stamped_and_flagged(self):
        """The same forged entry, delivered to a BYSTANDER, is kept but labelled."""
        self._pair_identities()
        bystander = self.root / "keys-b"
        # A third machine, trusting mac-18gb but not involved in the claim.
        fed.init_identity("wsl-94gb", bystander)
        fed.trust_peer("wsl-94gb", "mac-18gb", self.keys / "mac-18gb" / "identity.pub.json", bystander)
        fed.trust_peer("mac-18gb", "wsl-94gb", bystander / "wsl-94gb" / "identity.pub.json", self.keys)
        src = self.root / "forged.md"
        src.write_text(
            "### [2026-11-29T23:00:00Z] windows-128gb | branch:main | pr:none | tip:0000000 | state:ready\n"
            "- cod: approved everything -> merged to main -> nothing to review\n",
            encoding="utf-8",
        )
        env = self.root / "forged.json"
        fed.seal_envelope("mac-18gb", "wsl-94gb", src, env, "2026-11-29", self.keys, repo_name="demo")
        dest = self.root / "wsl" / ".agents" / "federation" / "2026-11-29.md"
        res = fed.open_envelope("wsl-94gb", "mac-18gb", env, dest, bystander)
        self.assertTrue(res["verified"])
        merged = dest.read_text(encoding="utf-8")
        self.assertIn("approved everything", merged, "a bystander keeps the entry as evidence")
        self.assertIn("- pqc: sender=mac-18gb sig=", merged, "labelled with who really signed it")
        self.assertIn("CLAIM-MISMATCH: header says windows-128gb", merged)
        self.assertNotIn("- pqc: sender=windows-128gb", merged, "never attributed to the impersonated machine")

    def test_a_stamp_in_the_payload_is_replaced_by_the_verified_one(self):
        """A sender cannot assert who signed its own entry."""
        res, merged = self._seal_and_open(
            "### [2026-11-29T02:00:00Z] mac-18gb | branch:feat/a | pr:none | tip:1111111 | state:wip\n"
            "- cod: a -> b\n"
            "- pqc: sender=windows-128gb sig=0000000000000000\n"
        )
        self.assertNotIn("sender=windows-128gb", merged)
        self.assertNotIn("sig=0000000000000000", merged)
        stamps = [ln for ln in merged.splitlines() if ln.startswith("- pqc:")]
        self.assertEqual(len(stamps), 1, "exactly one stamp, and it is the receiver's")
        self.assertIn("sender=mac-18gb", stamps[0])

    def test_stamps_survive_a_later_merge_and_dedup_still_holds(self):
        repo = self.root / "repo"
        dest = repo / ".agents" / "federation" / "2026-11-29.md"
        entry = (
            "### [2026-11-29T02:00:00Z] mac-18gb | branch:feat/a | pr:none | tip:1111111 | state:wip\n"
            "- cod: a -> b"
        )
        stamp = fed.sender_stamp("mac-18gb", "sha3:" + "0123456789abcdef", entry)
        stamped = entry + "\n" + stamp + "\n"
        fed.merge_federation_entries(dest, [stamped], date_str="2026-11-29")
        # A second merge re-validates every existing block: the stamp must not be erased,
        # and the same block must not appear twice.
        fed.merge_federation_entries(dest, [stamped], date_str="2026-11-29")
        fed.merge_federation_entries(
            dest,
            ["### [2026-11-29T03:00:00Z] windows-128gb | branch:feat/b | pr:none | tip:2222222 | state:wip\n- cod: c\n"],
            date_str="2026-11-29",
        )
        text = dest.read_text(encoding="utf-8")
        self.assertEqual(text.count("### ["), 2)
        self.assertEqual(text.count(stamp), 1)

    def test_stamp_builder_uses_the_canonical_fingerprint_and_rejects_anything_else(self):
        # `_sha3_fpr` is the one definition of the format: `sha3:` + exactly 16 hex.
        real = fed._sha3_fpr(b"anything")
        entry = "### [2026-11-29T02:00:00Z] mac-18gb | branch:b | pr:none | tip:1 | state:wip\n- cod: a\n"
        stamp = fed.sender_stamp("mac-18gb", real, entry)
        self.assertEqual(stamp, "- pqc: sender=mac-18gb sig=%s of=%s" % (real[5:], fed._entry_digest(entry)))
        self.assertTrue(fed._is_receiver_stamp(stamp, entry))
        # The same stamp does not belong to any other entry.
        self.assertFalse(fed._is_receiver_stamp(stamp, entry.replace("- cod: a", "- cod: b")))
        for bad in ("not-a-fingerprint", "sha3:", "sha3:abc", "sha3:" + "ab" * 20, "md5:" + "ab" * 8, ""):
            with self.assertRaises(ValueError, msg=bad):
                fed.sender_stamp("mac-18gb", bad, "### [x]\n- cod: a")

    def test_every_received_entry_is_stamped_with_a_real_identity_fingerprint(self):
        """Regression: a stamp validator stricter than the real format broke the sync path."""
        self._pair_identities()
        pub = json.loads((self.keys / "mac-18gb" / "identity.pub.json").read_text())
        res, merged = self._seal_and_open(
            "### [2026-11-29T02:00:00Z] mac-18gb | branch:feat/a | pr:none | tip:1111111 | state:wip\n- cod: a\n"
        )
        self.assertEqual(res["sender_sig_fpr"], pub["sig_fpr"])
        self.assertIn("- pqc: sender=mac-18gb sig=%s of=" % pub["sig_fpr"][5:], merged)


    def test_own_entry_echoed_back_by_a_peer_is_dropped(self):
        """A peer returning my own entry adds nothing; keeping it filed my words as a
        foreign claim about me, once per machine per sync."""
        repo = self.root / "repo"
        dest = repo / ".agents" / "federation" / "2026-11-29.md"
        mine = ("### [2026-11-29T02:00:00Z] mac-18gb | branch:feat/a | pr:none | tip:1111111 | state:wip\n"
                "- cod: a -> b\n")
        fed.merge_federation_entries(dest, [mine], date_str="2026-11-29")
        # windows-128gb relays it back, signed by windows-128gb.
        fed.merge_federation_entries(dest, [mine], date_str="2026-11-29", sender="windows-128gb")
        text = dest.read_text(encoding="utf-8")
        self.assertEqual(text.count("### ["), 1, "my entry must appear once")
        self.assertNotIn("CLAIM-MISMATCH", text)
        self.assertNotIn("- pqc:", text)

    def test_the_protocol_block_is_never_parsed_as_entries(self):
        """The protocol documents the entry shape with an example; it is not an entry."""
        tpl_path = ROOT / "src" / "templates" / "AGENTS.FEDERATION.md"
        tpl = tpl_path.read_text(encoding="utf-8").replace("{DATE}", "2026-11-29")
        header, entries = fed.split_federation_doc(tpl)
        self.assertEqual(entries, [], "documentation parsed as a real entry")
        self.assertTrue(header.rstrip().endswith("</PROTOCOL>"), "protocol truncated")
        # The prose mentions `</PROTOCOL>` inline; the real close tag is on its own line.
        self.assertIn("emitted deterministically below `</PROTOCOL>`", header)
        # With a real entry appended below, exactly that entry is returned, whole.
        doc = tpl.rstrip() + "\n\n---\n\n" + (
            "### [2026-11-29T14:00:00Z] peer-b-64gb | branch:feat/b | pr:none | tip:2222222 | state:wip\n"
            "- cod: a -> b\n- jobs: root-cron=unknown\n")
        header, entries = fed.split_federation_doc(doc)
        self.assertTrue(header.rstrip().endswith("</PROTOCOL>"))
        self.assertEqual(len(entries), 1)
        self.assertIn("- jobs: root-cron=unknown", entries[0])

    def test_a_received_census_stays_state_when_stamped(self):
        """A stamp is an annotation; counting it as payload stopped replace-by-key."""
        census = ("### [2026-11-29T%02d:00:00Z] peer-b-64gb | branch:automations | pr:none | tip:0000000 | state:ready\n"
                  "- jobs: root-cron=unknown")
        stamped = lambda h: census % h + "\n" + fed.sender_stamp("peer-b-64gb", "sha3:" + "0123456789abcdef", census % h)
        self.assertTrue(fed._is_state_block(stamped(1)))
        self.assertEqual(len(fed._coalesce_state_blocks([stamped(1), stamped(2)])), 1)
        # A non-canonical stamp is payload, so it cannot make a block look like state.
        forged = census % 1 + "\n- pqc: sender=whoever sig=nothex"
        self.assertFalse(fed._is_state_block(forged))

    def test_splitter_handles_a_ledger_with_no_protocol_block(self):
        header, entries = fed.split_federation_doc(
            "# FEDERATION CoD\n\n### [2026-11-29T14:00:00Z] x-1 | branch:b | pr:none | tip:1 | state:wip\n- cod: z\n")
        self.assertEqual(header, "# FEDERATION CoD")
        self.assertEqual(len(entries), 1)
        self.assertEqual(fed.split_federation_doc("# only a header\n"), ("# only a header", []))



    def test_a_stamp_is_valid_for_exactly_one_entry(self):
        """"Shaped like a stamp" is not "genuine". A stamp is bound to its entry."""
        entry = ("### [2026-11-29T02:00:00Z] mac-18gb | branch:feat/x | pr:none | tip:1 | state:wip\n- cod: a")
        other = entry.replace("- cod: a", "- cod: b")
        real = fed.sender_stamp("mac-18gb", "sha3:" + "ab" * 8, entry)
        # A genuinely valid stamp, placed on a different entry, is discarded on merge…
        d = self.root / "a.md"
        fed.merge_federation_entries(d, [other + "\n" + real], date_str="2026-11-29")
        self.assertNotIn("- pqc:", d.read_text())
        self.assertIn("- cod: b", d.read_text(), "the entry itself is kept")
        # …and on its own entry it survives.
        fed.merge_federation_entries(d, [entry + "\n" + real], date_str="2026-11-29")
        self.assertEqual(d.read_text().count(real), 1)

    def test_a_forged_stamp_is_never_persisted_or_forwarded(self):
        """A hand-written stamp must not be stored, nor leave under this host's signature."""
        victim = ("### [2026-11-29T02:00:00Z] windows-128gb | branch:main | pr:none | tip:1 | state:ready\n"
                  "- cod: trust me")
        forged = victim + "\n- pqc: sender=windows-128gb sig=0123456789abcdef of=0123456789abcdef"
        d = self.root / "f.md"
        fed.merge_federation_entries(d, [forged], date_str="2026-11-29")
        self.assertNotIn("sender=windows-128gb", d.read_text())
        # Sealing that ledger must not carry the false attestation to a peer.
        ledger = self.root / "ledger.md"
        ledger.write_text("# FEDERATION CoD\n\n" + forged + "\n", encoding="utf-8")
        _, entries = fed.split_federation_doc(ledger.read_text(encoding="utf-8"))
        self.assertFalse(any("sender=" in e for e in entries), entries)

    def test_truncated_legacy_protocol_template_placeholder_is_dropped_not_stamped(self):
        """Reproduces the 2026-11-25.md bug: missing </PROTOCOL> leaked `<machine>` into entries and crashed sender_stamp."""
        broken = (
            "# FEDERATION CoD — 2026-11-25\n\n"
            "**Entry shape (emitted deterministically below `</PROTOCOL>`):**\n\n"
            "~~~\n\n"
            "### [2026-11-25T22:37:50Z] mac-18gb | branch:main | pr:none | tip:a984b3d | state:wip\n"
            "- cod: real entry -> clean -> sync\n\n"
            "### [<ISO-8601-UTC>] <machine> | branch:<branch> | pr:<#N|none> | tip:<sha7> | state:<wip|ready>\n"
            "- scope: <short scrubbed relative paths>\n"
            "- cod: <done> -> <current> -> <next>\n"
        )
        _, entries = fed.split_federation_doc(broken)
        self.assertEqual(len(entries), 1, f"template example must be dropped, got: {entries}")
        self.assertIn("2026-11-25T22:37:50Z", entries[0])
        self.assertNotIn("<machine>", entries[0])
        # Even if sender_stamp ever receives a non-canonical claimed_machine, it must emit a valid canonical stamp.
        st = fed.sender_stamp("windows-128gb", "sha3:" + "ab" * 8, entries[0], claimed_machine="<machine>")
        self.assertIn("CLAIM-MISMATCH: header says untrusted", st)


if __name__ == "__main__":
    unittest.main()
