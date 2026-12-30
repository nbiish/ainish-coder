#!/usr/bin/env python3
"""Post-quantum FIPS 204 ML-DSA-65 signing and verification for SIM v2.

Implements the operator-adjudicated `separate-operator-sign` boundary:
  - Working agents (`ainish-context sim-append`) NEVER import signing or read
    private key material; appends to a v2 store invalidate any prior detached
    signature so the revision enters an explicit `pending` state.
  - Authorized operators (`ainish-context sim-sign`) sign the exact canonical
    `sim.json` bytes with FIPS 204 ML-DSA-65, emitting `.agents/context-harness/sim.json.sig`
    and pinning `.agents/context-harness/sim-signer.mldsa65.pub`.
  - Read-only verification (`verify_sim_signature`) performs real FIPS 204
    cryptographic verification against the pinned public key anchor (Python
    `cryptography>=47` `mldsa.MLDSA65PublicKey` or Rust `pqc-secrets vault verify`).
    If no real FIPS 204 verifier is available on the host, it fails closed with
    state `unverified` — NEVER downgrading silently to a `sha256`-only check
    (`AGENTS.md` non-negotiable #11).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

SIM_SIG_NAME = "sim.json.sig"
SIM_ANCHOR_NAME = "sim-signer.mldsa65.pub"
SIM_SIG_FORMAT = "ainish-rag/sim-sig/v2"
SIM_ANCHOR_FORMAT = "ainish-rag/sim-signer-anchor/v2"
SIM_SIG_CONTEXT = "ainish-rag/sim/v2"
SIM_SIG_ALG = "ML-DSA-65"
SIM_SIG_STANDARD = "FIPS 204"


def harness_root(repo_root: Path) -> Path:
    return Path(repo_root) / ".agents" / "context-harness"


def sim_sig_path(repo_root: Path) -> Path:
    return harness_root(repo_root) / SIM_SIG_NAME


def sim_anchor_path(repo_root: Path) -> Path:
    return harness_root(repo_root) / SIM_ANCHOR_NAME


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _import_mldsa():
    """Return `cryptography.hazmat.primitives.asymmetric.mldsa` or None if absent."""
    try:
        from cryptography.hazmat.primitives.asymmetric import mldsa  # type: ignore

        if hasattr(mldsa, "MLDSA65PrivateKey") and hasattr(mldsa, "MLDSA65PublicKey"):
            return mldsa
    except Exception:
        return None
    return None


def _resolve_canonical_repo_root(repo_root: Path) -> Path:
    """Resolve the shared main checkout root for worktree key fallback (never for receipts)."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=5,
        )
        if res.returncode == 0 and res.stdout.strip():
            common = Path(res.stdout.strip())
            if not common.is_absolute():
                common = (Path(repo_root) / common).resolve()
            if common.name == ".git":
                return common.parent
    except Exception:
        pass
    return Path(repo_root).resolve()


def resolve_mldsa_seed(repo_root: Path, priv_key_path: Optional[Path] = None) -> Optional[bytes]:
    """Resolve the 32-byte ML-DSA-65 operator seed at runtime in memory.

    Search order: `AINISH_MLDSA65_SEED` env var -> explicit `--priv-key` ->
    repo `.agents/audit/signer.mldsa65.priv` -> canonical checkout fallback.
    Never writes or logs the seed.
    """
    raw = (os.environ.get("AINISH_MLDSA65_SEED") or "").strip()
    candidates = [Path(priv_key_path)] if priv_key_path else []
    candidates.append(Path(repo_root) / ".agents" / "audit" / "signer.mldsa65.priv")
    canonical = _resolve_canonical_repo_root(repo_root)
    if canonical != Path(repo_root).resolve():
        candidates.append(canonical / ".agents" / "audit" / "signer.mldsa65.priv")
    for cand in candidates:
        if raw:
            break
        try:
            if cand and cand.is_file():
                raw = cand.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
    if not raw:
        return None
    try:
        seed = bytes.fromhex(raw)
    except ValueError:
        return None
    return seed if len(seed) == 32 else None


def verify_mldsa_detached(
    data: bytes,
    signature_bytes: bytes,
    public_key_bytes: bytes,
) -> Tuple[str, str]:
    """Cryptographically verify a FIPS 204 ML-DSA-65 signature over `data`.

    Returns `(status, detail)` where `status` is one of:
      - `valid`: cryptographic FIPS 204 verification succeeded
      - `invalid`: cryptographic verification failed or key/signature malformed
      - `unverified`: host lacks `cryptography>=47` ML-DSA support (no silent downgrade)
    """
    mldsa = _import_mldsa()
    if mldsa is None:
        return (
            "unverified",
            "host Python lacks `cryptography>=47` ML-DSA-65 support; refusing hash-only downgrade",
        )
    try:
        pk = mldsa.MLDSA65PublicKey.from_public_bytes(public_key_bytes)
    except Exception as exc:
        return "invalid", f"pinned ML-DSA-65 public key invalid: {str(exc)[:100]}"
    try:
        pk.verify(signature_bytes, data)
    except Exception:
        return "invalid", "FIPS 204 ML-DSA-65 cryptographic signature verification failed"
    return "valid", ""


def load_pinned_public_key(
    repo_root: Path,
    *,
    expected_fingerprint: Optional[str] = None,
) -> Tuple[Optional[bytes], Optional[str], str]:
    """Load the pinned ML-DSA-65 public key bytes from the repository anchor.

    Prefers `.agents/context-harness/sim-signer.mldsa65.pub`; falls back to
    `.agents/audit/signer.mldsa65.pub` only if it matches `expected_fingerprint`
    (or when no SIM-specific anchor exists yet). Never trusts an unpinned key
    embedded inside a `.sig` envelope.
    """
    candidates = [
        sim_anchor_path(repo_root),
        Path(repo_root) / ".agents" / "audit" / "signer.mldsa65.pub",
    ]
    last_err = f"missing pinned public key anchor ({sim_anchor_path(repo_root).as_posix()})"
    for anchor in candidates:
        if not anchor.is_file():
            continue
        try:
            doc = json.loads(anchor.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            last_err = f"unreadable public key anchor {anchor.name}: {exc}"
            continue
        if not isinstance(doc, dict):
            last_err = f"invalid public key anchor {anchor.name}: root is not an object"
            continue
        if doc.get("alg") != SIM_SIG_ALG or doc.get("standard") != SIM_SIG_STANDARD:
            last_err = f"public key anchor {anchor.name} does not declare FIPS 204 ML-DSA-65"
            continue
        pub_b64 = doc.get("public_key")
        if not isinstance(pub_b64, str) or not pub_b64.strip():
            last_err = f"public key anchor {anchor.name} missing public_key"
            continue
        try:
            pub_raw = base64.b64decode(pub_b64.encode("ascii"), validate=True)
        except Exception as exc:
            last_err = f"public key anchor {anchor.name} invalid base64: {exc}"
            continue
        actual_fp = hashlib.sha256(pub_raw).hexdigest()[:32]
        declared_fp = str(doc.get("fingerprint") or "").strip().lower()
        if declared_fp and declared_fp != actual_fp:
            last_err = f"public key anchor {anchor.name} fingerprint mismatch"
            continue
        if expected_fingerprint and actual_fp != expected_fingerprint.lower():
            last_err = (
                f"pinned key fingerprint mismatch (anchor {actual_fp[:12]}, "
                f"sig {expected_fingerprint[:12]})"
            )
            continue
        return pub_raw, actual_fp, ""
    return None, None, last_err


def sign_sim_file(
    repo_root: Path,
    sim_file: Path,
    *,
    priv_key_path: Optional[Path] = None,
    rotate_anchor: bool = False,
) -> Dict[str, Any]:
    """Sign canonical `sim.json` bytes with FIPS 204 ML-DSA-65 (operator-only)."""
    if not sim_file.is_file():
        return {"ok": False, "errors": [f"missing SIM file: {sim_file}"]}
    mldsa = _import_mldsa()
    if mldsa is None:
        return {
            "ok": False,
            "errors": [
                "python `cryptography>=47` with ML-DSA-65 support is required for `sim-sign`"
            ],
        }
    seed = resolve_mldsa_seed(repo_root, priv_key_path=priv_key_path)
    if seed is None:
        return {
            "ok": False,
            "errors": [
                "no 32-byte ML-DSA-65 operator seed available "
                "(set AINISH_MLDSA65_SEED, pass --priv-key, or provide .agents/audit/signer.mldsa65.priv)"
            ],
        }
    try:
        data = sim_file.read_bytes()
    except OSError as exc:
        return {"ok": False, "errors": [f"could not read {sim_file.name}: {exc}"]}

    sk = mldsa.MLDSA65PrivateKey.from_seed_bytes(seed)
    pub_raw = sk.public_key().public_bytes_raw()
    fingerprint = hashlib.sha256(pub_raw).hexdigest()[:32]

    anchor = sim_anchor_path(repo_root)
    if anchor.is_file() and not rotate_anchor:
        existing_pub, existing_fp, err = load_pinned_public_key(repo_root)
        if existing_pub is None:
            return {"ok": False, "errors": [f"existing anchor invalid ({err}); pass --rotate-anchor to replace"]}
        if existing_fp != fingerprint:
            return {
                "ok": False,
                "errors": [
                    f"refusing to overwrite pinned SIM signer anchor {existing_fp[:12]} with "
                    f"different key {fingerprint[:12]} (pass --rotate-anchor explicitly)"
                ],
            }

    signature = sk.sign(data)
    now_iso = datetime.now(timezone.utc).isoformat()
    anchor_doc = {
        "alg": SIM_SIG_ALG,
        "created_at": now_iso,
        "fingerprint": fingerprint,
        "format": SIM_ANCHOR_FORMAT,
        "public_key": base64.b64encode(pub_raw).decode("ascii"),
        "standard": SIM_SIG_STANDARD,
    }
    if not anchor.is_file() or rotate_anchor:
        _atomic_write(anchor, json.dumps(anchor_doc, indent=2, sort_keys=True) + "\n")

    envelope = {
        "alg": SIM_SIG_ALG,
        "context": SIM_SIG_CONTEXT,
        "format": SIM_SIG_FORMAT,
        "public_key_fingerprint": fingerprint,
        "sha256": hashlib.sha256(data).hexdigest(),
        "signature": base64.b64encode(signature).decode("ascii"),
        "signed_at": now_iso,
        "standard": SIM_SIG_STANDARD,
        "target": sim_file.name,
    }
    sig_file = sim_sig_path(repo_root)
    _atomic_write(sig_file, json.dumps(envelope, indent=2, sort_keys=True) + "\n")
    return {
        "ok": True,
        "sig_path": str(sig_file),
        "anchor_path": str(anchor),
        "fingerprint": fingerprint,
        "sha256": envelope["sha256"],
        "errors": [],
    }


def _verify_via_pqc_secrets_vault(sim_file: Path, sig_file: Path) -> Tuple[str, str]:
    """Optional Rust `pqc-secrets vault verify` fast-path for vault-signed envelopes."""
    pqc_bin = os.environ.get("PQC_SECRETS_BIN") or shutil.which("pqc-secrets")
    if not pqc_bin:
        return "unverified", "pqc-secrets binary unavailable for vault signature verification"
    try:
        res = subprocess.run(
            [pqc_bin, "vault", "verify", str(sim_file), str(sig_file)],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=10,
        )
    except Exception as exc:
        return "unverified", f"pqc-secrets vault verify error: {exc}"
    if res.returncode == 0:
        return "ok", ""
    err = (res.stderr or res.stdout or "vault signature invalid").strip().splitlines()[0][:140]
    return "invalid_sig", err


def verify_sim_signature(
    repo_root: Path,
    sim_file: Path,
    sim_bytes: Optional[bytes] = None,
) -> Tuple[str, str]:
    """Verify `.agents/context-harness/sim.json.sig` cryptographically against pinned anchor.

    Returns `(state, detail)` where `state` is one of:
      - `ok`: real FIPS 204 ML-DSA-65 signature verified against pinned public key
      - `pending`: detached signature file is absent (unsigned revision awaiting operator `sim-sign`)
      - `invalid_sig`: signature file present but tampered, mismatched, malformed, or unanchored
      - `unverified`: host lacks a real FIPS 204 verifier (refusing silent hash-only downgrade)
    """
    sig_file = sim_sig_path(repo_root)
    if not sig_file.is_file():
        return (
            "pending",
            "sim/v2 revision is pending operator signature (run `ainish-context sim-sign`)",
        )
    try:
        data = sim_bytes if sim_bytes is not None else sim_file.read_bytes()
    except OSError as exc:
        return "invalid_sig", f"unreadable SIM bytes: {exc}"
    try:
        env = json.loads(sig_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return "invalid_sig", f"unreadable SIM signature envelope: {exc}"
    if not isinstance(env, dict):
        return "invalid_sig", "SIM signature envelope must be a JSON object"

    # Support pqc-secrets vault detached signatures directly via Rust `pqc-secrets vault verify`.
    if "sig_b64" in env and "file_sha3_256" in env and "dsa_pub_sha3_256" in env:
        return _verify_via_pqc_secrets_vault(sim_file, sig_file)

    if env.get("format") != SIM_SIG_FORMAT:
        return "invalid_sig", f"unexpected SIM signature format {env.get('format')!r}"
    if env.get("alg") != SIM_SIG_ALG or env.get("standard") != SIM_SIG_STANDARD:
        return "invalid_sig", "SIM signature envelope must specify FIPS 204 ML-DSA-65"
    if env.get("target") != sim_file.name:
        return "invalid_sig", f"SIM signature target mismatch ({env.get('target')!r})"

    actual_sha = hashlib.sha256(data).hexdigest().lower()
    recorded_sha = str(env.get("sha256") or "").strip().lower()
    if not recorded_sha or actual_sha != recorded_sha:
        return (
            "invalid_sig",
            f"SIM bytes digest mismatch (signed {recorded_sha[:12]}, now {actual_sha[:12]})",
        )

    sig_b64 = env.get("signature")
    if not isinstance(sig_b64, str) or not sig_b64.strip():
        return "invalid_sig", "SIM signature envelope missing signature field"
    try:
        sig_bytes = base64.b64decode(sig_b64.encode("ascii"), validate=True)
    except Exception as exc:
        return "invalid_sig", f"SIM signature invalid base64: {exc}"

    fp = str(env.get("public_key_fingerprint") or "").strip().lower()
    if not fp:
        return "invalid_sig", "SIM signature envelope missing public_key_fingerprint"

    pub_raw, _, anchor_err = load_pinned_public_key(repo_root, expected_fingerprint=fp)
    if pub_raw is None:
        return "invalid_sig", anchor_err

    status, detail = verify_mldsa_detached(data, sig_bytes, pub_raw)
    if status == "valid":
        return "ok", ""
    if status == "unverified":
        return "unverified", detail
    return "invalid_sig", detail
