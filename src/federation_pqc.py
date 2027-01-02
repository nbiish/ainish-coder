#!/usr/bin/env python3
"""Post-Quantum Cryptographic (PQC) Agent-Read-Only Cross-Machine Federation CoD Engine.

Provides end-to-end post-quantum confidential and authenticated exchange of
`.agents/federation/{YYYY-MM-DD}.md` Chain of Draft (CoD) ledgers between connected machines:

  - Key Encapsulation:  FIPS 203 ML-KEM-768 (64-byte seed form)
  - Digital Signatures: FIPS 204 ML-DSA-65  (32-byte seed form)
  - Symmetric AEAD:     SP 800-38D AES-256-GCM with AAD-pinned headers
  - KDF / Fingerprints: HKDF-SHA3-256 / SHA3-256
  - Agent Read-Only:    OS-level read-only lock (chmod 444 + macOS uchg / Windows +R)
  - Zero-Secret Guard:  Deterministic git-metadata CoD generation + fail-closed secret/PII/bidi scrubber
  - No Silent Downgrade: Refuses to operate if FIPS 203/204 primitives are unavailable
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# The `- jobs:` grammar lives in automation_enum.py. If it cannot be loaded, `- jobs:`
# lines are DROPPED entirely rather than accepted unvalidated: the allowlist is the only
# content policy behind an ML-DSA-65 signature, and a signature proves origin, not truth.
_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))
try:
    import automation_enum as _enum
except Exception:  # pragma: no cover - fail closed on any import problem
    _enum = None

ENVELOPE_FORMAT = "ainish-coder/federation-envelope/v1"
PUBKEY_FORMAT = "ainish-coder/federation-pubkey/v1"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ENTRY_SPLIT_RE = re.compile(r"(?m)^(?=### \[)")
ENTRY_TS_RE = re.compile(r"^### \[([^\]]+)\]")
MACHINE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# The two hostname rules, defined once. A validated machine token in an entry header is
# exempted from these (MACHINE_RE permits dots, so `web.home` is a legal machine name);
# referencing the named constants keeps that exemption from coupling to list position.
_HOSTNAME_RULE = re.compile(
    r"(?i)(?<![\w/.-])(?:[a-z0-9-]+\.)+(?:local|lan|home|internal|localdomain)(?![\w/.-])"
)
_ATTLOCAL_RULE = re.compile(r"(?i)\battlocal\.net\b")
HOSTNAME_SCRUB_PATTERNS: Tuple[re.Pattern[str], ...] = (_HOSTNAME_RULE, _ATTLOCAL_RULE)

# Fail-closed secret/token/PII patterns: scrubbed before signing AND after decryption.
_SECRET_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"-----BEGIN [A-Z0-9 ]+PRIVATE KEY-----.*?-----END [A-Z0-9 ]+PRIVATE KEY-----", re.S), "[REDACTED-KEY]"),
    (re.compile(r"\b(?:sk-[A-Za-z0-9_-]{12,}|ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"), "[REDACTED-TOKEN]"),
    (re.compile(r"\b(?:AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})\b"), "[REDACTED-TOKEN]"),
    (re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{16,}"), r"\1[REDACTED]"),
    (re.compile(r"(?i)\b([A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|PASSPHRASE|PRIVATE_KEY)[A-Z0-9_]*)\s*[:=]\s*\S+"), r"\1=[REDACTED]"),
    (re.compile(r"(?i)(/Users/|/home/|C:\\Users\\|C:/Users/)[A-Za-z0-9._-]+"), r"\1<user>"),
    (re.compile(r"\b(?:localhost|127\.0\.0\.1|0\.0\.0\.0):\d{2,5}\b"), "<host>:<port>"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "<ip>"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "<email>"),
    # Secret-bearing CLI flags. The flag name must END in a secret field (`--token`,
    # `--api-key`, `--db-password`); --keychain/--tokenizer/--keyword/--port are flag names
    # in commit subjects, not secrets, and must survive.
    (re.compile(r"(?i)(--[a-z0-9-]*(?::|-)(?:token|secret|key|password|passphrase|credential|api-key))(?=\s|$|[:=])(\s*[:=]\s*)\S+"), r"\1\2[REDACTED]"),
    # A bare secret flag followed by a value that is not itself a flag and not a plain
    # English word ("--token and ...", "--key usage"): redact the value.
    (re.compile(r"(?i)(--(?:token|secret|password|passphrase|api-key|private-key|access-key|secret-key|client-secret|db-password))\s+((?!--)(?![a-z]{2,8}\b\s*(?:\.|$|,|and|or|usage|flag)\s)\S+)"), r"\1 [REDACTED]"),
    (re.compile(r"(?i)(--(?:port|bind|host|listen))\s*[:= ]\s*(?!flag\b)\S+"), r"\1=<redacted>"),
    # Internal/link-local hostnames: require the pattern to be preceded by a host-ish
    # delimiter and NOT be part of a branch or path (feat/my.home, src/x/lan.md survive).
    # HOSTNAME_SCRUB_PATTERNS: the two host rules, exported so the entry-header scrubber
    # can EXEMPT a validated machine token from them without matching on source text.
    (_HOSTNAME_RULE, "<host>"),
    (_ATTLOCAL_RULE, "<host>"),
    # IPv6: a compressed or full address (>=2 colons) with a hex-ish tail, but NOT a MAC
    # (six 2-hex groups, which has no empty group and no ::) and NOT an ISO timestamp.
    # IPv6 only: a compressed form (one `::`) OR exactly 8 full groups. A MAC is 6 groups
    # with no `::`, so it survives; ISO timestamps (2 colons) and time ranges never match.
    (re.compile(r"(?i)(?<![0-9a-f:])(?:(?:[0-9a-f]{1,4}(?::[0-9a-f]{1,4}){0,6})?::(?:[0-9a-f]{1,4}(?::[0-9a-f]{1,4}){0,6})?(?![0-9a-f:])|(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}(?![0-9a-f:]))"), "<ip>"),
    (re.compile(r"(?i)\bhttps?://\S+"), "<url>"),
)

# Sensitive filenames/paths that must never appear in federation content.
# Matches the name ANYWHERE in text (word-boundary terminated, not end-anchored) so the
# same pattern works on generate-side bare relative paths and on receive-side entry lines.
# Gaps closed 2026-11-29: lr-inference.token, tunnel.cred, token.txt, tunnel.json, *.ovpn.
_SENSITIVE_PATH_RE = re.compile(
    r"(?i)(?:^|/)\.env\b"
    r"|\.priv\b|\.sk\b|\.pem\b|\.key\b|\.p12\b|\.pfx\b|\.ovpn\b"
    r"|\.token\b|\.cred\b"
    r"|vault\.pqc|machine\.kek|secrets\.bundle\.json"
    r"|credentials|id_rsa|id_ed25519"
    r"|tunnel\.json|tunnel\.cred|token\.txt"
)

# ANSI escapes, control chars (except \n/\t), and Trojan Source Unicode bidi overrides.
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_BIDI_AND_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069\u200e\u200f]")


def _require_pqc():
    """Import native FIPS 203 (ML-KEM-768), FIPS 204 (ML-DSA-65), AES-256-GCM, and HKDF-SHA3-256."""
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import mldsa, mlkem
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    except Exception as exc:
        raise RuntimeError(
            f"PQC federation requires cryptography with FIPS 203 ML-KEM-768 and FIPS 204 ML-DSA-65 "
            f"(no plaintext downgrade permitted): {exc}"
        ) from exc
    if not hasattr(mlkem, "MLKEM768PrivateKey") or not hasattr(mldsa, "MLDSA65PrivateKey"):
        raise RuntimeError(
            "Installed cryptography package lacks MLKEM768PrivateKey / MLDSA65PrivateKey "
            "(no plaintext downgrade permitted)."
        )
    return mlkem, mldsa, AESGCM, HKDF, hashes


def _sha3_fpr(raw: bytes) -> str:
    return "sha3:" + hashlib.sha3_256(raw).hexdigest()[:16]


def _b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"), validate=True)


def _validate_machine(name: str) -> str:
    if not MACHINE_RE.match(name):
        raise ValueError(f"invalid machine name: {name!r}")
    return name


def _validate_date(date_str: str) -> str:
    if not DATE_RE.match(date_str):
        raise ValueError(f"invalid UTC date (expected YYYY-MM-DD): {date_str!r}")
    return date_str


def default_keys_root(override: Optional[str] = None) -> Path:
    base = override or os.environ.get("AINISH_FEDERATION_KEYS_DIR")
    if base:
        return Path(base).expanduser()
    return Path.home() / ".config" / "ainish-coder" / "federation-keys"


def _mkdir_private(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass


def _write_private_bytes(path: Path, data: bytes) -> None:
    _mkdir_private(path.parent)
    fd, tmp = tempfile.mkstemp(prefix=".pqc-", dir=str(path.parent))
    try:
        if os.name != "nt":
            try:
                os.fchmod(fd, 0o600)
            except OSError:
                pass
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def unlock_readonly(path: Path) -> None:
    """Clear OS-level read-only lock so authorized PQC tooling may update the file atomically."""
    if not path.exists() or path.is_symlink():
        return
    if hasattr(os, "chflags"):
        try:
            st = os.stat(path)
            if st.st_flags & 0x0002:  # UF_IMMUTABLE (uchg)
                os.chflags(path, st.st_flags & ~0x0002)
        except OSError:
            pass
    if os.name == "nt":
        try:
            subprocess.run(["attrib", "-R", str(path)], capture_output=True, check=False)
        except OSError:
            pass
    try:
        os.chmod(path, 0o644)
    except OSError:
        pass


def lock_readonly(path: Path) -> None:
    """Apply OS-level read-only lock (agent read-only space): chmod 444 + uchg (macOS) / +R (Windows)."""
    if not path.exists() or path.is_symlink():
        return
    try:
        os.chmod(path, 0o444)
    except OSError:
        pass
    if os.environ.get("AINISH_FEDERATION_NO_IMMUTABLE") == "1":
        return
    if hasattr(os, "chflags"):
        try:
            st = os.stat(path)
            os.chflags(path, st.st_flags | 0x0002)  # UF_IMMUTABLE (uchg)
        except OSError:
            pass
    elif os.name == "nt":
        try:
            subprocess.run(["attrib", "+R", str(path)], capture_output=True, check=False)
        except OSError:
            pass


def scrub_text(text: str, max_len: int = 200) -> str:
    """Strip ANSI/bidi/control chars and redact secrets, tokens, emails, IPs, and home paths."""
    cleaned = _ANSI_RE.sub("", text)
    cleaned = _BIDI_AND_CTRL_RE.sub("", cleaned)
    for pat, repl in _SECRET_PATTERNS:
        cleaned = pat.sub(repl, cleaned)
    # Sensitive filenames are filtered here as well as at the generate-side call sites, so
    # RECEIVED peer entries get the same filter. Without this, a peer could name
    # `vault.pqc` / `*.key` / `tunnel.cred` inside a cod: line and it would pass verbatim.
    cleaned = _SENSITIVE_PATH_RE.sub("[redacted-path]", cleaned)
    cleaned = " ".join(cleaned.splitlines()).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def _scrub_entry_header(line: str) -> str:
    """Scrub an entry header while preserving the validated machine token.

    MACHINE_RE permits dots (`web.home`, `dev.box.lan`), so the hostname scrubber would
    otherwise rewrite a legitimate machine name to `<host>` and collapse every dotted
    machine onto one replace-by-key slot. The token after `] ` is validated by
    `_validate_machine` at emission, so it is a known identifier, not untrusted text;
    it is scrubbed for every other pattern and re-attached verbatim.
    """
    m = ENTRY_TS_RE.match(line)
    if not m:
        return scrub_text(line, max_len=200)
    rest = line[m.end():]
    if "|" not in rest:
        return scrub_text(line, max_len=200)
    machine_raw, _, tail = rest.partition("|")
    machine = machine_raw.strip()
    if not MACHINE_RE.match(machine):
        return scrub_text(line, max_len=200)
    scrubbed_tail = scrub_text("|" + tail, max_len=200)
    # Apply every secret pattern to the machine token EXCEPT the hostname/IP rewrites: a
    # machine name is never a secret, and it was already validated against MACHINE_RE.
    # Identity rewrites (host/ip) must not touch a validated machine token: MACHINE_RE
    # permits `192.0.2.5` and `web.home`, and rewriting them to `<ip>`/`<host>` destroys
    # identity and collides every such machine onto one replace-by-key slot. Secret
    # patterns still apply, so a token-shaped name is still redacted.
    _IDENTITY_REPLS = ("<host>", "<ip>", "<host>:<port>")
    safe_machine = machine
    for pat, repl in _SECRET_PATTERNS:
        if repl in _IDENTITY_REPLS:
            continue
        safe_machine = pat.sub(repl, safe_machine)
    if not MACHINE_RE.match(safe_machine):
        return scrub_text(line, max_len=200)
    return ("%s %s %s" % (scrub_text(line[: m.end()], max_len=40), safe_machine, scrubbed_tail)).strip()


# The receiver's own stamp, exactly as open_envelope writes it. Anything else on a
# `- pqc:` line came from the payload and is not trusted.
# `- pqc: sender=<machine> sig=<16 hex> of=<16 hex> [CLAIM-MISMATCH: header says <machine>]`
# `of` is a digest of the entry the stamp annotates. A stamp is therefore valid for ONE
# entry only: copied onto another entry, or written into a ledger by hand, it does not
# verify and is discarded. Without this, "shaped like a stamp" was treated as "genuine".
_RECEIVER_STAMP_RE = re.compile(
    r"^- pqc: sender=[A-Za-z0-9][A-Za-z0-9._-]{0,63} sig=[0-9a-f]{16} of=[0-9a-f]{16}"
    r"(?: CLAIM-MISMATCH: header says [A-Za-z0-9][A-Za-z0-9._-]{0,63})?$"
)


def _entry_digest(block_without_stamp: str) -> str:
    """16 hex chars identifying an entry's content (header + payload, no stamp)."""
    lines = [ln.rstrip() for ln in block_without_stamp.replace("\r\n", "\n").splitlines() if ln.strip()]
    return hashlib.sha3_256("\n".join(lines).encode("utf-8")).hexdigest()[:16]


# A fingerprint IS `sha3:` + exactly 16 lowercase hex (`_sha3_fpr`). Accept nothing else:
# an earlier version demanded 17+ hex and so rejected every REAL identity while passing
# unit tests, which raised on the sync path and was reported as a verification failure.
_FPR_RE = re.compile(r"^sha3:([0-9a-f]{16})$")


def _stamp_fpr(fingerprint: str) -> str:
    """The 16 hex chars of a fingerprint, or "" if it is not in canonical form."""
    m = _FPR_RE.match(fingerprint or "")
    return m.group(1) if m else ""


def sender_stamp(sender: str, fingerprint: str, entry: str, claimed_machine: str = "") -> str:
    """The one canonical `- pqc:` line for `entry`. Built only here; self-validated."""
    sig = _stamp_fpr(fingerprint)
    if not sig:
        raise ValueError("cannot derive a stamp from fingerprint %r" % fingerprint)
    stamp = "- pqc: sender=%s sig=%s of=%s" % (sender, sig, _entry_digest(entry))
    if claimed_machine and claimed_machine != sender:
        safe_claimed = claimed_machine if MACHINE_RE.match(claimed_machine) else "untrusted"
        stamp += " CLAIM-MISMATCH: header says %s" % safe_claimed
    if not _RECEIVER_STAMP_RE.match(stamp):
        raise ValueError("stamp is not canonical: %r" % stamp)
    return stamp


def _is_receiver_stamp(line: str, block: Optional[str] = None) -> bool:
    """True for a canonical stamp. With `block`, it must also belong to THAT entry."""
    s = line.strip()
    if not _RECEIVER_STAMP_RE.match(s):
        return False
    if block is None:
        return True
    body = "\n".join(ln for ln in block.replace("\r\n", "\n").splitlines() if not ln.strip().startswith("- pqc:"))
    return (" of=%s" % _entry_digest(body)) in s


def scrub_entry_block(block: str, strip_stamps: bool = False) -> Optional[str]:
    """Validate and scrub a single CoD entry block. Returns None if malformed.

    A `- pqc:` sender stamp already in canonical form is kept, so re-validating a block
    that this host already stamped does not erase the stamp. Use `strip_stamps=True`
    on text that is crossing the trust boundary (a freshly opened envelope).
    """
    lines = [ln.rstrip() for ln in block.replace("\r\n", "\n").splitlines() if ln.strip()]
    if not lines or not lines[0].startswith("### ["):
        return None
    if lines[0].startswith("### [<"):
        # Uninstantiated protocol template example (`### [<ISO-8601-UTC>] <machine>`): drop cleanly.
        return None
    header = _scrub_entry_header(lines[0])
    if not _entry_has_valid_ts(header):
        return None
    out = [header]
    allowed_prefixes = ("- scope:", "- cod:", "- integrate:", "- pqc:")
    for ln in lines[1:]:
        s = ln.strip()
        if s.startswith("- pqc:"):
            # A stamp in a block that has NOT yet crossed the trust boundary is untrusted
            # text. It is dropped; open_envelope adds the one proven by the signature.
            # Never trust a stamp from incoming text, even one in canonical form: a peer
            # can write any `sender=` it likes. Only the stamp this host derives from the
            # verified signature is kept, and open_envelope adds it.
            # (continued) It must also belong to THIS entry (`of=`): one copied from
            # another entry, or written in by hand, is discarded on every path.
            if strip_stamps or not _is_receiver_stamp(s, block):
                continue
        if s.startswith("- jobs:"):
            # Fail closed: no grammar module, no jobs lines. Never truncate to fit.
            # Then scrub like every other line: the grammar closes the vocabulary, the
            # scrubber catches anything secret-shaped that is still charset-valid.
            if _enum is None or not _enum.validate_jobs_line(s):
                continue
            scrubbed_jobs = scrub_text(s, max_len=220)
            # Scrubbing a grammar-valid line must leave it grammar-valid. If a redaction
            # marker landed in the value of a closed field, the line is corrupt: drop it.
            if not _enum.validate_jobs_line(scrubbed_jobs):
                continue
            out.append(scrubbed_jobs)
            continue
        if not s.startswith(allowed_prefixes):
            continue
        out.append(scrub_text(s, max_len=220))
    if len(out) == 1:
        # Header with no payload: no information, and it would escape coalescing and
        # grow the sealed ledger once per sync. Drop it.
        return None
    return "\n".join(out)


# `</PROTOCOL>` standing alone on a line (optional trailing whitespace), the real close tag.
PROTOCOL_CLOSE_RE = re.compile(r"(?m)^</PROTOCOL>[ \t]*$")


def split_federation_doc(text: str) -> Tuple[str, List[str]]:
    """Split a ledger into (header, entries).

    Only text BELOW the `<PROTOCOL>` block can contain entries. The protocol documents
    the entry shape with an example (`### [<ISO-8601-UTC>] <machine> | ...`) and the
    `- jobs:` grammar; splitting on `### [` alone parsed that documentation as a real
    entry — a garbage block in every ledger, and one that truncated the protocol header.
    """
    norm = text.replace("\r\n", "\n")
    # The CLOSE tag on its own line. The protocol's prose mentions `</PROTOCOL>` inline
    # ("emitted deterministically below `</PROTOCOL>`"), so a plain substring search cut
    # the header in the middle of the block.
    close = PROTOCOL_CLOSE_RE.search(norm)
    if close:
        header, body = norm[: close.end()].rstrip(), norm[close.end():]
    else:
        # No protocol block: text before the first `### [` is the header, the rest is body.
        cut = ENTRY_SPLIT_RE.search(norm)
        if cut:
            header, body = norm[: cut.start()].rstrip(), norm[cut.start():]
        else:
            header, body = norm.rstrip(), ""
    entries: List[str] = []
    for raw in ENTRY_SPLIT_RE.split(body):
        cleaned = scrub_entry_block(raw) if raw.lstrip().startswith("### [") else None
        if cleaned:
            entries.append(cleaned)
    return header, entries


def _entry_machine(block: str) -> str:
    """Machine token from `### [ts] <machine> | ...`. Empty when unparsable."""
    m = ENTRY_TS_RE.match(block)
    if not m:
        return ""
    rest = block[m.end():].strip()
    return (rest.split("|")[0].strip() if rest else "")[:64]


_ISO_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def _entry_has_valid_ts(block: str) -> bool:
    m = ENTRY_TS_RE.match(block)
    return bool(m and _ISO_TS_RE.match(m.group(1)))


def _is_state_block(block: str) -> bool:
    """True when every payload line is a `- jobs:` line (automation snapshot state)."""
    lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
    # The receiver's `- pqc:` stamp is an annotation ABOUT the entry, not part of what the
    # sender asserted. Counting it as payload made a stamped census stop being state, so
    # it no longer replaced by key and accumulated once per delivery.
    payload = [ln for ln in lines[1:] if not (ln.startswith("- pqc:") and _is_receiver_stamp(ln, block))]
    return bool(payload) and _entry_has_valid_ts(block) and all(ln.startswith("- jobs:") for ln in payload)


def _coalesce_state_blocks(blocks: List[str]) -> List[str]:
    """Replace-by-key for automation state; union-append for CoD event blocks.

    Without this the ledger grows without bound: a census re-emitted hourly would
    union-append a near-identical block every time (the 2026-11-28 file is already
    218 KB of near-identical lines). State blocks key on machine + UTC date and the
    newest wins; event blocks are never rewritten.
    """
    events: List[str] = []
    state: Dict[Tuple[str, str], str] = {}
    for blk in blocks:
        if not _is_state_block(blk):
            events.append(blk)
            continue
        m = ENTRY_TS_RE.match(blk)
        ts = m.group(1) if m else ""
        key = (_entry_machine(blk), ts[:10])
        prev = state.get(key)
        if prev is None or _sort_ts(prev) <= _sort_ts(blk):
            state[key] = blk
    return events + list(state.values())


def _sort_ts(block: str) -> str:
    m = ENTRY_TS_RE.match(block)
    return m.group(1) if m else ""


def merge_federation_entries(
    dest_path: Path,
    incoming_entries: List[str],
    fallback_header: str = "",
    date_str: Optional[str] = None,
    sender: Optional[str] = None,
) -> bool:
    """Deterministically union-merge CoD entries into `dest_path` and lock read-only. Returns True if changed."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    existing_text = ""
    dst_hdr = ""
    dst_entries: List[str] = []
    if dest_path.is_file() and not dest_path.is_symlink():
        existing_text = dest_path.read_text(encoding="utf-8", errors="replace")
        dst_hdr, dst_entries = split_federation_doc(existing_text)

    header = dst_hdr if ("<PROTOCOL>" in dst_hdr and "</PROTOCOL>" in dst_hdr) else (fallback_header or dst_hdr)
    if date_str and "{DATE}" in header:
        header = header.replace("{DATE}", date_str)

    # State blocks replace by (machine, date). Without this, any peer could seal a
    # grammar-valid census claiming ANOTHER machine's name and a later timestamp and
    # replace that machine's real census in every ledger it reaches. The signature
    # authenticates the SENDER, so an INCOMING state block claiming a different machine is
    # a forgery: dropped. Existing blocks are never filtered -- that would delete the very
    # census this protects.
    incoming = incoming_entries
    if sender:
        authed = _validate_machine(sender)
        incoming = [b for b in incoming_entries if not (_is_state_block(b) and _entry_machine(b) != authed)]

    seen = set()
    merged: List[str] = []
    for raw in dst_entries + incoming:
        cleaned = scrub_entry_block(raw)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            merged.append(cleaned)

    def _sort_key(blk: str) -> Tuple[str, str]:
        m = ENTRY_TS_RE.match(blk)
        return (m.group(1) if m else "", blk)

    merged = _coalesce_state_blocks(merged)
    merged.sort(key=_sort_key)

    chunks = []
    if header:
        chunks.append(header.rstrip())
    if merged:
        chunks.append("\n\n".join(merged))
    rendered = ("\n\n".join(chunks).rstrip() + "\n") if chunks else ""

    if dest_path.is_file() and existing_text.replace("\r\n", "\n") == rendered:
        lock_readonly(dest_path)
        return False

    unlock_readonly(dest_path)
    fd, tmp_path = tempfile.mkstemp(prefix=".fed-pqc-", dir=str(dest_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(rendered)
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, dest_path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    lock_readonly(dest_path)
    return True


def init_identity(machine: str, keys_root: Path) -> Dict[str, Any]:
    """Create or load this machine's FIPS 203 ML-KEM-768 + FIPS 204 ML-DSA-65 federation identity."""
    mlkem, mldsa, _, _, _ = _require_pqc()
    machine = _validate_machine(machine)
    mdir = keys_root / machine
    _mkdir_private(mdir)
    kem_seed_p = mdir / "kem.mlkem768.seed"
    sig_seed_p = mdir / "sig.mldsa65.seed"
    pub_p = mdir / "identity.pub.json"

    if kem_seed_p.is_file() and sig_seed_p.is_file():
        kem_seed = kem_seed_p.read_bytes()
        sig_seed = sig_seed_p.read_bytes()
        kem_sk = mlkem.MLKEM768PrivateKey.from_seed_bytes(kem_seed)
        sig_sk = mldsa.MLDSA65PrivateKey.from_seed_bytes(sig_seed)
    else:
        kem_seed = os.urandom(64)
        sig_seed = os.urandom(32)
        kem_sk = mlkem.MLKEM768PrivateKey.from_seed_bytes(kem_seed)
        sig_sk = mldsa.MLDSA65PrivateKey.from_seed_bytes(sig_seed)
        _write_private_bytes(kem_seed_p, kem_seed)
        _write_private_bytes(sig_seed_p, sig_seed)

    kem_pub = kem_sk.public_key().public_bytes_raw()
    sig_pub = sig_sk.public_key().public_bytes_raw()
    pub_doc: Dict[str, Any] = {
        "format": PUBKEY_FORMAT,
        "machine": machine,
        "kem_alg": "ML-KEM-768",
        "sig_alg": "ML-DSA-65",
        "mlkem768_pub_b64": _b64e(kem_pub),
        "mldsa65_pub_b64": _b64e(sig_pub),
        "kem_fpr": _sha3_fpr(kem_pub),
        "sig_fpr": _sha3_fpr(sig_pub),
    }
    pub_bytes = (json.dumps(pub_doc, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if not pub_p.is_file() or pub_p.read_bytes() != pub_bytes:
        fd, tmp = tempfile.mkstemp(prefix=".pub-", dir=str(mdir))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(pub_bytes)
            os.chmod(tmp, 0o644)
            os.replace(tmp, pub_p)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    return pub_doc


def _load_private_keys(machine: str, keys_root: Path):
    mlkem, mldsa, _, _, _ = _require_pqc()
    machine = _validate_machine(machine)
    mdir = keys_root / machine
    kem_seed_p = mdir / "kem.mlkem768.seed"
    sig_seed_p = mdir / "sig.mldsa65.seed"
    if not kem_seed_p.is_file() or not sig_seed_p.is_file():
        init_identity(machine, keys_root)
    kem_sk = mlkem.MLKEM768PrivateKey.from_seed_bytes(kem_seed_p.read_bytes())
    sig_sk = mldsa.MLDSA65PrivateKey.from_seed_bytes(sig_seed_p.read_bytes())
    return kem_sk, sig_sk


def _parse_pubkey_doc(raw: Dict[str, Any], expected_peer: str) -> Tuple[bytes, bytes, str, str]:
    if raw.get("format") != PUBKEY_FORMAT:
        raise ValueError(f"unexpected peer pubkey format: {raw.get('format')!r}")
    if raw.get("machine") != expected_peer:
        raise ValueError(f"peer pubkey machine mismatch: got {raw.get('machine')!r}, expected {expected_peer!r}")
    if raw.get("kem_alg") != "ML-KEM-768" or raw.get("sig_alg") != "ML-DSA-65":
        raise ValueError("peer pubkey must declare ML-KEM-768 and ML-DSA-65")
    kem_pub = _b64d(str(raw["mlkem768_pub_b64"]))
    sig_pub = _b64d(str(raw["mldsa65_pub_b64"]))
    kem_fpr = _sha3_fpr(kem_pub)
    sig_fpr = _sha3_fpr(sig_pub)
    if raw.get("kem_fpr") != kem_fpr or raw.get("sig_fpr") != sig_fpr:
        raise ValueError("peer pubkey fingerprint does not match raw public key bytes")
    return kem_pub, sig_pub, kem_fpr, sig_fpr


def trust_peer(machine: str, peer: str, pub_file: Path, keys_root: Path, rotate: bool = False) -> Dict[str, str]:
    """Pin peer's PQC public keys on first exchange; fail closed on unexpected key change."""
    _require_pqc()
    machine = _validate_machine(machine)
    peer = _validate_machine(peer)
    incoming = json.loads(pub_file.read_text(encoding="utf-8"))
    _, _, kem_fpr, sig_fpr = _parse_pubkey_doc(incoming, peer)

    peers_dir = keys_root / machine / "peers"
    _mkdir_private(peers_dir)
    pinned_p = peers_dir / f"{peer}.pub.json"
    if pinned_p.is_file() and not rotate:
        existing = json.loads(pinned_p.read_text(encoding="utf-8"))
        _, _, old_kem, old_sig = _parse_pubkey_doc(existing, peer)
        if old_kem != kem_fpr or old_sig != sig_fpr:
            raise PermissionError(
                f"FAIL CLOSED: PQC identity fingerprint changed for peer '{peer}' "
                f"(pinned kem={old_kem} sig={old_sig}, received kem={kem_fpr} sig={sig_fpr}). "
                f"Refusing transfer; re-pin explicitly with --rotate-peer if intentional."
            )
        return {"status": "pinned-match", "kem_fpr": kem_fpr, "sig_fpr": sig_fpr}

    out = (json.dumps(incoming, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, tmp = tempfile.mkstemp(prefix=".peer-", dir=str(peers_dir))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(out)
        os.chmod(tmp, 0o644)
        os.replace(tmp, pinned_p)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return {"status": "pinned-new" if not rotate else "rotated", "kem_fpr": kem_fpr, "sig_fpr": sig_fpr}


def _load_trusted_peer(machine: str, peer: str, keys_root: Path) -> Tuple[bytes, bytes, str, str]:
    pinned_p = keys_root / _validate_machine(machine) / "peers" / f"{_validate_machine(peer)}.pub.json"
    if not pinned_p.is_file():
        raise PermissionError(f"peer '{peer}' is not pinned in {pinned_p}; exchange & trust public keys first")
    return _parse_pubkey_doc(json.loads(pinned_p.read_text(encoding="utf-8")), peer)


def seal_envelope(
    machine: str,
    peer: str,
    in_file: Path,
    out_file: Path,
    date_str: str,
    keys_root: Path,
    repo_name: str = "",
) -> Dict[str, Any]:
    """Scrub, ML-DSA-65 sign, and ML-KEM-768 + AES-256-GCM seal a federation CoD ledger for `peer`."""
    mlkem, _, AESGCM, HKDF, hashes = _require_pqc()
    machine = _validate_machine(machine)
    peer = _validate_machine(peer)
    date_str = _validate_date(date_str)

    _, sig_sk = _load_private_keys(machine, keys_root)
    sender_sig_fpr = _sha3_fpr(sig_sk.public_key().public_bytes_raw())
    peer_kem_raw, _, peer_kem_fpr, _ = _load_trusted_peer(machine, peer, keys_root)
    peer_kem_pk = mlkem.MLKEM768PublicKey.from_public_bytes(peer_kem_raw)

    raw_text = in_file.read_text(encoding="utf-8", errors="replace")
    _, entries = split_federation_doc(raw_text)

    payload_obj = {
        "date": date_str,
        "sender": machine,
        "recipient": peer,
        "repo": scrub_text(repo_name, max_len=80),
        "sent_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "entries": entries,
    }
    payload_bytes = json.dumps(payload_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig_input = b"ainish-federation-v1:sig:" + hashlib.sha3_256(payload_bytes).digest()
    signature = sig_sk.sign(sig_input)

    inner_obj = {
        "payload": payload_obj,
        "sig_alg": "ML-DSA-65",
        "sender_sig_fpr": sender_sig_fpr,
        "signature_b64": _b64e(signature),
    }
    inner_bytes = json.dumps(inner_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")

    shared_secret, kem_ct = peer_kem_pk.encapsulate()
    info = f"ainish-federation-v1:aead:{machine}->{peer}:{date_str}".encode("utf-8")
    aead_key = HKDF(algorithm=hashes.SHA3_256(), length=32, salt=None, info=info).derive(shared_secret)
    nonce = os.urandom(12)
    aad = f"ainish-federation-v1:{machine}:{peer}:{date_str}:{sender_sig_fpr}:{peer_kem_fpr}".encode("utf-8")
    ciphertext = AESGCM(aead_key).encrypt(nonce, inner_bytes, aad)

    envelope = {
        "format": ENVELOPE_FORMAT,
        "date": date_str,
        "sender": machine,
        "recipient": peer,
        "kem_alg": "ML-KEM-768",
        "sig_alg": "ML-DSA-65",
        "aead_alg": "AES-256-GCM",
        "kdf_alg": "HKDF-SHA3-256",
        "sender_sig_fpr": sender_sig_fpr,
        "recipient_kem_fpr": peer_kem_fpr,
        "kem_ct_b64": _b64e(kem_ct),
        "nonce_b64": _b64e(nonce),
        "ciphertext_b64": _b64e(ciphertext),
    }
    _write_private_bytes(out_file, (json.dumps(envelope, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return {"entries": len(entries), "sender_sig_fpr": sender_sig_fpr, "recipient_kem_fpr": peer_kem_fpr}


def open_envelope(
    machine: str,
    expected_sender: str,
    in_file: Path,
    dest_file: Path,
    keys_root: Path,
    template_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """ML-KEM-768 decapsulate, AES-256-GCM decrypt, ML-DSA-65 verify, scrub, union-merge, and lock read-only."""
    _, mldsa, AESGCM, HKDF, hashes = _require_pqc()
    machine = _validate_machine(machine)
    expected_sender = _validate_machine(expected_sender)

    env = json.loads(in_file.read_text(encoding="utf-8"))
    if env.get("format") != ENVELOPE_FORMAT:
        raise ValueError(f"unsupported envelope format: {env.get('format')!r}")
    if env.get("sender") != expected_sender or env.get("recipient") != machine:
        raise PermissionError(
            f"envelope routing mismatch: got {env.get('sender')}->{env.get('recipient')}, "
            f"expected {expected_sender}->{machine}"
        )
    date_str = _validate_date(str(env.get("date", "")))

    kem_sk, _ = _load_private_keys(machine, keys_root)
    my_kem_fpr = _sha3_fpr(kem_sk.public_key().public_bytes_raw())
    if env.get("recipient_kem_fpr") != my_kem_fpr:
        raise PermissionError(
            f"recipient ML-KEM-768 fingerprint mismatch: envelope={env.get('recipient_kem_fpr')} local={my_kem_fpr}"
        )

    _, sender_sig_raw, _, pinned_sender_sig_fpr = _load_trusted_peer(machine, expected_sender, keys_root)
    if env.get("sender_sig_fpr") != pinned_sender_sig_fpr:
        raise PermissionError(
            f"sender ML-DSA-65 fingerprint mismatch for '{expected_sender}': "
            f"envelope={env.get('sender_sig_fpr')} pinned={pinned_sender_sig_fpr}"
        )

    kem_ct = _b64d(str(env["kem_ct_b64"]))
    nonce = _b64d(str(env["nonce_b64"]))
    ciphertext = _b64d(str(env["ciphertext_b64"]))

    shared_secret = kem_sk.decapsulate(kem_ct)
    info = f"ainish-federation-v1:aead:{expected_sender}->{machine}:{date_str}".encode("utf-8")
    aead_key = HKDF(algorithm=hashes.SHA3_256(), length=32, salt=None, info=info).derive(shared_secret)
    aad = (
        f"ainish-federation-v1:{expected_sender}:{machine}:{date_str}:"
        f"{pinned_sender_sig_fpr}:{my_kem_fpr}"
    ).encode("utf-8")
    inner_bytes = AESGCM(aead_key).decrypt(nonce, ciphertext, aad)
    inner = json.loads(inner_bytes.decode("utf-8"))

    payload_obj = inner.get("payload")
    if not isinstance(payload_obj, dict):
        raise ValueError("malformed inner payload")
    if payload_obj.get("sender") != expected_sender or payload_obj.get("recipient") != machine or payload_obj.get("date") != date_str:
        raise PermissionError("inner payload metadata disagrees with authenticated envelope header")

    payload_bytes = json.dumps(payload_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig_input = b"ainish-federation-v1:sig:" + hashlib.sha3_256(payload_bytes).digest()
    signature = _b64d(str(inner["signature_b64"]))
    sender_sig_pk = mldsa.MLDSA65PublicKey.from_public_bytes(sender_sig_raw)
    sender_sig_pk.verify(signature, sig_input)

    # Defense-in-depth: re-scrub every entry after verification and stamp verified sender fingerprint.
    # The stamp records who SIGNED the entry. A peer can put any machine name it likes in
    # an entry header; the signature authenticates the sender, not the claimed name, so
    # without this a forged entry lands in the ledger attributed to someone else and is
    # later surfaced to agents as that machine's evidence.
    raw_entries = payload_obj.get("entries") or []
    verified_entries: List[str] = []
    for raw_blk in raw_entries:
        if not isinstance(raw_blk, str):
            continue
        cleaned = scrub_entry_block(raw_blk, strip_stamps=True)
        if not cleaned:
            continue
        # An event entry may legitimately describe another machine (a peer reporting what it
        # saw), so a mismatch is not a refusal — but it must be unmistakable in the text.
        claimed = _entry_machine(cleaned)
        # An entry naming THIS machine, arriving from a peer, is this machine's own entry
        # echoed back (it was written here, synced out, and returned). A peer can add
        # nothing to what I authored, and keeping it would file my own words as a foreign
        # claim about me. Drop it. A peer writing a NEW entry in my name is dropped the
        # same way, which is the right outcome: I do not accept others speaking for me.
        if claimed == machine:
            continue
        verified_entries.append(cleaned + "\n" + sender_stamp(expected_sender, pinned_sender_sig_fpr, cleaned, claimed))

    fallback_hdr = ""
    if template_path and template_path.is_file():
        fallback_hdr = template_path.read_text(encoding="utf-8", errors="replace").replace("{DATE}", date_str)
    else:
        fallback_hdr = f"# FEDERATION CoD — {date_str}\n\n---"

    changed = merge_federation_entries(
        dest_file, verified_entries, fallback_header=fallback_hdr, date_str=date_str,
        sender=expected_sender,
    )
    return {
        "verified": True,
        "sender": expected_sender,
        "sender_sig_fpr": pinned_sender_sig_fpr,
        "entries": len(verified_entries),
        "changed": changed,
    }


def _git(repo: Path, *args: str) -> str:
    try:
        res = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=5)
        return res.stdout.strip() if res.returncode == 0 else ""
    except Exception:
        return ""


def deterministic_snapshot(
    repo: Path,
    machine: str,
    date_str: str,
    template_path: Optional[Path] = None,
    pr_ref: str = "none",
) -> Dict[str, Any]:
    """Generate a deterministic, scrubbed CoD entry strictly from git metadata and lock the ledger read-only."""
    machine = _validate_machine(machine)
    date_str = _validate_date(date_str)
    branch = scrub_text(_git(repo, "rev-parse", "--abbrev-ref", "HEAD") or "detached", max_len=60)
    tip = scrub_text(_git(repo, "rev-parse", "--short=7", "HEAD") or "0000000", max_len=12)
    porcelain = _git(repo, "status", "--porcelain")
    dirty_lines = [ln for ln in porcelain.splitlines() if ln.strip()]

    # Collect relative paths only (never file contents, never sensitive/secret filenames).
    paths: List[str] = []
    for ln in dirty_lines:
        rel = ln[3:].strip().split(" -> ")[-1].strip('"')
        if not rel:
            continue
        if _SENSITIVE_PATH_RE.search(rel):
            paths.append("[redacted-path]")
        else:
            paths.append(scrub_text(rel, max_len=60))
    if not paths:
        diff_names = _git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD")
        for rel in diff_names.splitlines()[:5]:
            rel = rel.strip()
            if not rel:
                continue
            paths.append("[redacted-path]" if _SENSITIVE_PATH_RE.search(rel) else scrub_text(rel, max_len=60))
    dedup_paths = list(dict.fromkeys(paths))
    scope = ", ".join(dedup_paths[:5]) if dedup_paths else "clean"
    if len(dedup_paths) > 5:
        scope += f" (+{len(dedup_paths) - 5} more)"

    state = "wip" if dirty_lines else ("ready" if branch not in ("main", "master", "detached") else "clean")
    last_subj = scrub_text(_git(repo, "log", "-1", "--format=%s") or "no commits", max_len=55)
    dirty_note = f"{len(dirty_lines)} dirty path(s)" if dirty_lines else "tree clean"
    cod_line = f"{last_subj} -> {dirty_note} -> sync peer refs"

    # Check if other non-main branches exist to inform integration signal.
    other_branches: List[str] = []
    for ref in _git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes").splitlines():
        r = ref.strip()
        if not r or r in (branch, "main", "master", "origin/main", "origin/master", "origin/HEAD") or r.endswith(("/HEAD", "/main", "/master")):
            continue
        other_branches.append(r)
    integrate = "new-pr" if branch not in ("main", "master", "detached") else "standalone"
    if other_branches and integrate == "new-pr":
        integrate = f"new-pr | check:{scrub_text(other_branches[0], max_len=40)}"

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pr_clean = scrub_text(pr_ref, max_len=24) or "none"
    entry = "\n".join([
        f"### [{ts}] {machine} | branch:{branch} | pr:{pr_clean} | tip:{tip} | state:{state}",
        f"- scope: {scope}",
        f"- cod: {cod_line}",
        f"- integrate: {integrate}",
    ])

    dest_file = repo / ".agents" / "federation" / f"{date_str}.md"
    fallback_hdr = ""
    if template_path and template_path.is_file():
        fallback_hdr = template_path.read_text(encoding="utf-8", errors="replace").replace("{DATE}", date_str)
    else:
        fallback_hdr = f"# FEDERATION CoD — {date_str}\n\n---"

    # Skip writing a duplicate checkpoint if the latest entry for this machine already matches tip/branch/state/scope.
    if dest_file.is_file() and not dest_file.is_symlink():
        _, existing = split_federation_doc(dest_file.read_text(encoding="utf-8", errors="replace"))
        for blk in reversed(existing):
            if f"] {machine} | branch:{branch} | " in blk and f"| tip:{tip} | state:{state}" in blk and f"- scope: {scope}" in blk:
                lock_readonly(dest_file)
                return {"dest": str(dest_file), "changed": False, "branch": branch, "tip": tip, "state": state}

    changed = merge_federation_entries(dest_file, [entry], fallback_header=fallback_hdr, date_str=date_str)
    return {"dest": str(dest_file), "changed": changed, "branch": branch, "tip": tip, "state": state}


def snapshot_automations(
    repo: Path,
    machine: str,
    date_str: str,
    template_path: Optional[Path] = None,
    plist_dirs: Optional[List[Path]] = None,
    hermes_jobs: Optional[Path] = None,
    include_repo_jobs: bool = True,
) -> Dict[str, Any]:
    """Write a deterministic, enum-only automation census into the CoD ledger.

    Deliberately NOT merged into `deterministic_snapshot`: that function's provenance
    claim is "generated from git metadata" and a machine census is not git metadata.
    Keeping them separate keeps that claim true.

    Emits class tokens only. `automation_enum.snapshot_automations` raises rather than
    emit a line that fails `validate_jobs_line`, so nothing unvalidated reaches here.
    """
    if _enum is None:
        raise RuntimeError("automation_enum unavailable; refusing to emit unvalidated state")
    machine = _validate_machine(machine)
    date_str = _validate_date(date_str)
    repo = Path(repo)

    lines = _enum.snapshot_automations(
        repo=repo,
        plist_dirs=[Path(x) for x in plist_dirs] if plist_dirs else None,
        hermes_jobs=Path(hermes_jobs) if hermes_jobs else None,
        include_repo_jobs=include_repo_jobs,
    )
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry = "\n".join(
        ["### [%s] %s | branch:automations | pr:none | tip:0000000 | state:ready" % (ts, machine)] + lines
    )

    dest_file = repo / ".agents" / "federation" / ("%s.md" % date_str)
    fallback_hdr = ""
    if template_path and template_path.is_file():
        fallback_hdr = template_path.read_text(encoding="utf-8", errors="replace").replace("{DATE}", date_str)
    else:
        fallback_hdr = "# FEDERATION CoD — %s\n\n---" % date_str

    changed = merge_federation_entries(dest_file, [entry], fallback_header=fallback_hdr, date_str=date_str)
    return {"dest": str(dest_file), "changed": changed, "machine": machine, "lines": len(lines)}



def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="PQC Agent-Read-Only Cross-Machine Federation CoD Engine")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init-identity", help="Initialize or load ML-KEM-768 + ML-DSA-65 machine identity")
    p_init.add_argument("--machine", required=True)
    p_init.add_argument("--keys-dir", default=None)
    p_init.add_argument("--print-pub", action="store_true")

    p_trust = sub.add_parser("trust-peer", help="Pin or verify a peer's PQC public keys (fail-closed on change)")
    p_trust.add_argument("--machine", required=True)
    p_trust.add_argument("--peer", required=True)
    p_trust.add_argument("--pub-file", required=True)
    p_trust.add_argument("--keys-dir", default=None)
    p_trust.add_argument("--rotate-peer", action="store_true")

    p_snap = sub.add_parser("snapshot", help="Write deterministic scrubbed CoD checkpoint from git metadata and lock read-only")
    p_snap.add_argument("--repo", required=True)
    p_snap.add_argument("--machine", required=True)
    p_snap.add_argument("--date", default=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    p_snap.add_argument("--template", default=None)
    p_snap.add_argument("--pr", default="none")

    p_seal = sub.add_parser("seal", help="Scrub, ML-DSA-65 sign, and ML-KEM-768 + AES-256-GCM seal a CoD file")
    p_seal.add_argument("--machine", required=True)
    p_seal.add_argument("--peer", required=True)
    p_seal.add_argument("--in", dest="in_file", required=True)
    p_seal.add_argument("--out", dest="out_file", required=True)
    p_seal.add_argument("--date", required=True)
    p_seal.add_argument("--repo-name", default="")
    p_seal.add_argument("--keys-dir", default=None)

    p_open = sub.add_parser("open", help="Decrypt, verify ML-DSA-65, scrub, union-merge, and lock read-only")
    p_open.add_argument("--machine", required=True)
    p_open.add_argument("--peer", required=True)
    p_open.add_argument("--in", dest="in_file", required=True)
    p_open.add_argument("--dest", required=True)
    p_open.add_argument("--template", default=None)
    p_open.add_argument("--keys-dir", default=None)

    p_auto = sub.add_parser("automations", help="Write enum-only machine-automation census into the CoD ledger (class tokens, never raw labels/paths)")
    p_auto.add_argument("--repo", required=True)
    p_auto.add_argument("--machine", required=True)
    p_auto.add_argument("--date", default=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    p_auto.add_argument("--template", default=None)
    p_auto.add_argument("--no-repo-jobs", action="store_true")
    p_auto.add_argument("--print-only", action="store_true", help="Print the enum block; write nothing")

    p_lock = sub.add_parser("lock", help="Apply OS read-only lock to a federation file")
    p_lock.add_argument("path")

    p_unlock = sub.add_parser("unlock", help="Clear OS read-only lock on a federation file")
    p_unlock.add_argument("path")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "init-identity":
            doc = init_identity(args.machine, default_keys_root(args.keys_dir))
            if args.print_pub:
                print(json.dumps(doc, indent=2, sort_keys=True))
            else:
                print(json.dumps({"ok": True, "machine": doc["machine"], "kem_fpr": doc["kem_fpr"], "sig_fpr": doc["sig_fpr"]}))
            return 0
        if args.cmd == "automations":
            if _enum is None:
                print(json.dumps({"ok": False, "error": "automation_enum unavailable"}))
                return 1
            if args.print_only:
                for ln in _enum.snapshot_automations(
                    repo=Path(args.repo), include_repo_jobs=not args.no_repo_jobs
                ):
                    print(ln)
                return 0
            res = snapshot_automations(
                Path(args.repo), args.machine, args.date,
                template_path=Path(args.template) if args.template else None,
                include_repo_jobs=not args.no_repo_jobs,
            )
            print(json.dumps({"ok": True, **res}, sort_keys=True))
            return 0
        if args.cmd == "trust-peer":
            res = trust_peer(args.machine, args.peer, Path(args.pub_file), default_keys_root(args.keys_dir), rotate=args.rotate_peer)
            print(json.dumps({"ok": True, **res}))
            return 0
        if args.cmd == "snapshot":
            res = deterministic_snapshot(
                Path(args.repo),
                args.machine,
                args.date,
                template_path=Path(args.template) if args.template else None,
                pr_ref=args.pr,
            )
            print(json.dumps({"ok": True, **res}))
            return 0
        if args.cmd == "seal":
            res = seal_envelope(
                args.machine,
                args.peer,
                Path(args.in_file),
                Path(args.out_file),
                args.date,
                default_keys_root(args.keys_dir),
                repo_name=args.repo_name,
            )
            print(json.dumps({"ok": True, **res}))
            return 0
        if args.cmd == "open":
            res = open_envelope(
                args.machine,
                args.peer,
                Path(args.in_file),
                Path(args.dest),
                default_keys_root(args.keys_dir),
                template_path=Path(args.template) if args.template else None,
            )
            print(json.dumps({"ok": True, **res}))
            return 0
        if args.cmd == "lock":
            lock_readonly(Path(args.path))
            return 0
        if args.cmd == "unlock":
            unlock_readonly(Path(args.path))
            return 0
    except PermissionError as exc:
        print(f"federation-pqc: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"federation-pqc: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
