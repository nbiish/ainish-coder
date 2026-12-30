#!/usr/bin/env python3
"""Self-Improvement Memory (SIM) for the context harness (v1 strict read + signed v2).

Adapted from arXiv:2611.18856 Appendix D.3, Table 8, E.4.1, and F.2-F.6. This
module stores why a harness edit was made, what it was predicted to fix, what
was observed, and the evaluation provenance. It does not propose or select edits.

Reading is split from writing, and writing is split from signing:
  - `--context` (RPA ContextPrime) surfaces matched past harness edits as
    advisory evidence through `render_matches`; it never calls the write path.
    For `ainish-rag/sim/v2`, `--context` requires a verified FIPS 204 ML-DSA-65
    detached signature before surfacing any hit (zero silent downgrade).
  - Working agents append off the compiler via `ainish-context sim-append`
    under an `O_EXCL` atomic lock; on v2 this produces a `pending` revision.
  - Authorized operators sign canonical bytes via `ainish-context sim-sign`
    (`sim_crypto.py`) and migrate v1 -> v2 explicitly via `ainish-context sim-migrate`
    preserving a backup of the v1 source file.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_crypto  # noqa: E402

SIM_FORMAT_V1 = "ainish-rag/sim/v1"
SIM_FORMAT_V2 = "ainish-rag/sim/v2"
SIM_FORMAT = SIM_FORMAT_V1
SUPPORTED_SIM_FORMATS = (SIM_FORMAT_V1, SIM_FORMAT_V2)

SIM_NAME = "sim.json"
SIM_MD_NAME = "SIM.md"
SIM_LOCK_NAME = "sim.json.lock"
SIM_V1_BACKUP_NAME = "sim.v1.backup.json"
SIM_LOCK_STALE_SECONDS = 30.0
SIM_LOCK_TIMEOUT_SECONDS = 5.0

PROBLEM_ID_RE = re.compile(r"^P[1-9][0-9]*$")
MAX_NAME = 240
MAX_TEXT = 2000
MAX_LIST = 64
MAX_ITEM = 240
MAX_PROBLEMS = 256
MAX_ATTEMPTS = 128

# Wave 2 research semantics (validated enums for v2, optional where noted).
PROBLEM_STATUSES = ("active", "resolved", "superseded", "stale")
TRANSFER_CLASSES = (
    "reused_directly",
    "reused_with_adaptation",
    "inherited_and_extended",
    "setting_dependent",
)
MODULES = (
    "orientation_context",
    "retrieval_index",
    "scaffold_gts",
    "invariants_sim",
    "verify_completion",
    "evergreen_memory",
    "rules_distribution",
    "federation_pqc",
    "airpa_canvas",
)
OUTCOME_STATES = ("unevaluated", "evaluated")

# Read-path caps (RPA SimMatch). The paper reads all entries untruncated; this
# compiler has a token budget, so it surfaces only the best-matching problems.
MATCH_MAX_HITS = 3
MATCH_MIN_SCORE = 4
MATCH_MIN_TOKEN_LEN = 3
MATCH_STOPWORDS = frozenset(
    (
        "a an and are as at be but by for from has have how in into is it its of on "
        "or that the their this to using was were what when where which with within "
        "without you your update updates updated add adds adding change changes changed "
        "fix fixes fixing implement implements implementation plan plans review reviews "
        "task tasks work works working file files repo repository agent agents make makes "
        "need needs should must will can not no"
    ).split()
)

# Gate-internal measurement names refused in SIM records (adapted from Harness^2
# `assert_tree_has_no_grader_verdicts`). Ordinary engineering nouns like
# `coverage` and `freshness` are intentionally omitted here so working agents
# can document test coverage and `verify.py`'s `dox_freshness` check.
ACCEPTANCE_MARKERS = (
    "concentration", "redundancy",
    "win_rate", "winrate", "noul", "decision_score",
)
SECRET_PATTERNS = (
    re.compile(r"\b[A-Z][A-Z0-9_]*_(KEY|TOKEN|SECRET|PASSWORD|PASSWD)\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b(sk|pk|ghp|gho|xox[baprs])[-_][A-Za-z0-9]{12,}\b"),
)
_BIDI_OR_CTL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:")

ATTEMPT_LIST_FIELDS = ("files", "predicted", "fixed", "missed")
ATTEMPT_STR_FIELDS = (
    "what", "rationale", "domain", "benchmark", "policy", "recorded_at",
)
ATTEMPT_INT_FIELDS = ("round", "passed", "total", "harness_generation")


def harness_root(repo_root: Path) -> Path:
    return Path(repo_root) / ".agents" / "context-harness"


def sim_path(repo_root: Path) -> Path:
    return harness_root(repo_root) / SIM_NAME


def sim_md_path(repo_root: Path) -> Path:
    return harness_root(repo_root) / SIM_MD_NAME


def sim_lock_path(repo_root: Path) -> Path:
    return harness_root(repo_root) / SIM_LOCK_NAME


def sim_v1_backup_path(repo_root: Path) -> Path:
    return harness_root(repo_root) / SIM_V1_BACKUP_NAME


def empty_sim(*, fmt: str = SIM_FORMAT_V1) -> Dict[str, Any]:
    return {
        "format": fmt if fmt in SUPPORTED_SIM_FORMATS else SIM_FORMAT_V1,
        "next_id": 1,
        "carried_from": {},
        "aliases": {},
        "problems": [],
    }


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _contains_marker(text: str) -> Optional[str]:
    lowered = text.lower()
    for marker in ACCEPTANCE_MARKERS:
        if re.search(r"\b" + re.escape(marker) + r"\b", lowered):
            return marker
    return None


def _secret_hit(text: str) -> bool:
    return any(p.search(text) for p in SECRET_PATTERNS)


def _has_bidi_or_ctl(text: str) -> bool:
    return bool(_BIDI_OR_CTL_RE.search(text))


def _check_text(label: str, value: Any, *, max_len: int, required: bool) -> List[str]:
    errors: List[str] = []
    if not isinstance(value, str):
        return [f"{label} must be a string"]
    if required and not value.strip():
        errors.append(f"{label} is required")
    if len(value) > max_len:
        errors.append(f"{label} exceeds {max_len} characters")
    if _has_bidi_or_ctl(value):
        errors.append(f"{label} contains forbidden control or bidi characters")
    marker = _contains_marker(value)
    if marker:
        errors.append(f"{label} names acceptance-gate internal {marker!r}")
    if _secret_hit(value):
        errors.append(f"{label} looks like a secret")
    return errors


def _check_iso8601(label: str, value: Any) -> List[str]:
    if not isinstance(value, str) or not value.strip():
        return [f"{label} must be an ISO-8601 string"]
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return [f"{label} must be ISO-8601"]
    return []


def _check_safe_rel_path(label: str, value: Any) -> List[str]:
    errors = _check_text(label, value, max_len=MAX_ITEM, required=True)
    if errors or not isinstance(value, str):
        return errors
    p = value.strip()
    if p.startswith(("/", "\\")) or _WIN_DRIVE_RE.match(p):
        errors.append(f"{label} must be repo-relative (no absolute path): {p!r}")
    if "\\" in p:
        errors.append(f"{label} must use POSIX `/` separators: {p!r}")
    if any(seg == ".." for seg in p.split("/")):
        errors.append(f"{label} cannot traverse parent directories (`..`): {p!r}")
    if "\n" in p or "\r" in p:
        errors.append(f"{label} cannot contain newlines")
    return errors


def _check_str_list(label: str, value: Any, *, safe_paths: bool = False) -> List[str]:
    errors: List[str] = []
    if not isinstance(value, list):
        return [f"{label} must be a list"]
    if len(value) > MAX_LIST:
        errors.append(f"{label} exceeds {MAX_LIST} items")
    for i, item in enumerate(value):
        if safe_paths:
            errors.extend(_check_safe_rel_path(f"{label}[{i}]", item))
        else:
            errors.extend(_check_text(f"{label}[{i}]", item, max_len=MAX_ITEM, required=True))
    return errors


def validate_attempt(
    attempt: Any,
    *,
    prefix: str = "attempt",
    sim_format: str = SIM_FORMAT_V1,
) -> List[str]:
    errors: List[str] = []
    if not isinstance(attempt, dict):
        return [f"{prefix} must be an object"]
    for field in ATTEMPT_STR_FIELDS:
        required = field in ("what", "rationale", "domain", "benchmark", "policy", "recorded_at")
        errors.extend(_check_text(f"{prefix}.{field}", attempt.get(field), max_len=MAX_TEXT, required=required))
    if "accepted" not in attempt or not isinstance(attempt.get("accepted"), bool):
        errors.append(f"{prefix}.accepted must be a boolean")
    for field in ATTEMPT_INT_FIELDS:
        value = attempt.get(field)
        if not _is_int(value):
            errors.append(f"{prefix}.{field} must be an integer")
        elif field in ("round", "passed", "total", "harness_generation") and value < 0:
            errors.append(f"{prefix}.{field} must be >= 0")
    passed = attempt.get("passed")
    total = attempt.get("total")
    if _is_int(passed) and _is_int(total) and passed > total:
        errors.append(f"{prefix}.passed cannot exceed total")
    for field in ATTEMPT_LIST_FIELDS:
        errors.extend(
            _check_str_list(f"{prefix}.{field}", attempt.get(field), safe_paths=(field == "files"))
        )
    recorded = attempt.get("recorded_at")
    if isinstance(recorded, str) and recorded.strip():
        errors.extend(_check_iso8601(f"{prefix}.recorded_at", recorded))

    # Optional Wave 2 research semantics (validated whenever present; disjoint fixed/missed enforced in v2).
    if "transfer_class" in attempt and attempt["transfer_class"] is not None:
        if attempt["transfer_class"] not in TRANSFER_CLASSES:
            errors.append(f"{prefix}.transfer_class must be one of {', '.join(TRANSFER_CLASSES)}")
    if "module" in attempt and attempt["module"] is not None:
        if attempt["module"] not in MODULES:
            errors.append(f"{prefix}.module must be one of {', '.join(MODULES)}")
    if "outcome_state" in attempt and attempt["outcome_state"] is not None:
        if attempt["outcome_state"] not in OUTCOME_STATES:
            errors.append(f"{prefix}.outcome_state must be one of {', '.join(OUTCOME_STATES)}")
    if "predicted_at" in attempt and attempt["predicted_at"] is not None:
        errors.extend(_check_iso8601(f"{prefix}.predicted_at", attempt["predicted_at"]))
    if "evaluated_at" in attempt and attempt["evaluated_at"] is not None:
        errors.extend(_check_iso8601(f"{prefix}.evaluated_at", attempt["evaluated_at"]))
    if "cost_delta" in attempt and attempt["cost_delta"] is not None:
        cd = attempt["cost_delta"]
        if not isinstance(cd, dict):
            errors.append(f"{prefix}.cost_delta must be an object")
        else:
            for k in ("tokens_delta", "latency_ms_delta"):
                if k in cd and cd[k] is not None and not _is_num(cd[k]):
                    errors.append(f"{prefix}.cost_delta.{k} must be numeric")
    if sim_format == SIM_FORMAT_V2:
        fixed_set = {str(x) for x in (attempt.get("fixed") or []) if isinstance(x, str)}
        missed_set = {str(x) for x in (attempt.get("missed") or []) if isinstance(x, str)}
        overlap = sorted(fixed_set & missed_set)
        if overlap:
            errors.append(f"{prefix}.fixed and missed overlap on {', '.join(overlap[:4])}")
    return errors


def _sanitize_single_line(value: Any) -> str:
    return " ".join(str(value or "").replace("`", "'").split())


def validate_sim(data: Any) -> List[str]:
    errors: List[str] = []
    if not isinstance(data, dict):
        return ["SIM root must be an object"]
    fmt = data.get("format")
    if fmt not in SUPPORTED_SIM_FORMATS:
        errors.append(f"format must be one of {', '.join(SUPPORTED_SIM_FORMATS)}")
        fmt = SIM_FORMAT_V1
    next_id = data.get("next_id")
    if not _is_int(next_id) or int(next_id or 0) < 1:
        errors.append("next_id must be an integer >= 1")
    carried = data.get("carried_from")
    if not isinstance(carried, dict):
        errors.append("carried_from must be an object")
    else:
        for ck, cv in carried.items():
            if not isinstance(ck, str) or not isinstance(cv, str):
                errors.append("carried_from keys and values must be strings")
                break
            errors.extend(_check_text(f"carried_from[{ck!r}]", ck, max_len=MAX_ITEM, required=True))
            errors.extend(_check_text(f"carried_from.{ck}", cv, max_len=MAX_ITEM, required=True))
            if "\n" in ck or "\r" in ck or "\n" in cv or "\r" in cv:
                errors.append(f"carried_from.{ck} cannot contain newlines")
    aliases = data.get("aliases")
    if not isinstance(aliases, dict):
        errors.append("aliases must be an object")
    else:
        for src, dst in aliases.items():
            if not isinstance(src, str) or not isinstance(dst, str):
                errors.append("aliases keys and values must be strings")
                break
            if not PROBLEM_ID_RE.match(src) or not PROBLEM_ID_RE.match(dst):
                errors.append(f"alias {src!r}->{dst!r} must use problem ids like P1")
    problems = data.get("problems")
    if not isinstance(problems, list):
        errors.append("problems must be a list")
        return errors
    if len(problems) > MAX_PROBLEMS:
        errors.append(f"problems exceeds {MAX_PROBLEMS} entries")
    seen_ids = set()
    seen_names = set()
    max_numeric_id = 0
    for i, problem in enumerate(problems):
        prefix = f"problems[{i}]"
        if not isinstance(problem, dict):
            errors.append(f"{prefix} must be an object")
            continue
        pid = problem.get("id")
        name = problem.get("name")
        if not isinstance(pid, str) or not PROBLEM_ID_RE.match(pid):
            errors.append(f"{prefix}.id must match P<n>")
        elif pid in seen_ids:
            errors.append(f"duplicate problem id {pid}")
        else:
            seen_ids.add(pid)
            max_numeric_id = max(max_numeric_id, int(pid[1:]))
        errors.extend(_check_text(f"{prefix}.name", name, max_len=MAX_NAME, required=True))
        if isinstance(name, str):
            key = name.strip()
            if key in seen_names:
                errors.append(f"duplicate root-cause name {key!r}; identical names must already be merged")
            else:
                seen_names.add(key)
        opened_round = problem.get("opened_round")
        if not _is_int(opened_round) or opened_round < 0:
            errors.append(f"{prefix}.opened_round must be an integer >= 0")
        if "status" in problem and problem["status"] is not None:
            if problem["status"] not in PROBLEM_STATUSES:
                errors.append(f"{prefix}.status must be one of {', '.join(PROBLEM_STATUSES)}")
        if problem.get("status") == "superseded":
            sup = problem.get("superseded_by")
            if not isinstance(sup, str) or not PROBLEM_ID_RE.match(sup):
                errors.append(f"{prefix}.superseded_by must match P<n> when status is superseded")
        elif "superseded_by" in problem and problem["superseded_by"] is not None:
            sup = problem.get("superseded_by")
            if not isinstance(sup, str) or not PROBLEM_ID_RE.match(sup):
                errors.append(f"{prefix}.superseded_by must match P<n>")
        attempts = problem.get("attempts")
        if not isinstance(attempts, list):
            errors.append(f"{prefix}.attempts must be a list")
            continue
        if len(attempts) > MAX_ATTEMPTS:
            errors.append(f"{prefix}.attempts exceeds {MAX_ATTEMPTS}")
        for j, attempt in enumerate(attempts):
            errors.extend(validate_attempt(attempt, prefix=f"{prefix}.attempts[{j}]", sim_format=fmt))
    if _is_int(next_id) and max_numeric_id >= int(next_id):
        errors.append(f"next_id ({next_id}) must exceed highest problem id (P{max_numeric_id})")
    return errors


def load_sim(repo_root: Path, *, missing_ok: bool = False) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    path = sim_path(repo_root)
    if not path.is_file():
        if missing_ok:
            return empty_sim(), []
        return None, [f"missing {path.as_posix()}"]
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, ValueError) as exc:
        return None, [f"unreadable SIM: {exc}"]
    errors = validate_sim(data)
    if errors:
        return None, errors
    return data, []


def render_markdown(data: Dict[str, Any]) -> str:
    lines = [
        "# Self-Improvement Memory",
        "",
        f"- format: `{data.get('format')}`",
        f"- next_id: {data.get('next_id')}",
        f"- problems: {len(data.get('problems') or [])}",
        "",
        "This file is generated from `sim.json`. Do not edit it by hand.",
        "Memory belongs to the harness optimizer, not the task-solving policy.",
        "",
    ]
    carried = data.get("carried_from") or {}
    if carried:
        lines.append("## Carried from")
        lines.append("")
        for key in sorted(carried):
            lines.append(f"- {_sanitize_single_line(key)}: `{_sanitize_single_line(carried[key])}`")
        lines.append("")
    aliases = data.get("aliases") or {}
    if aliases:
        lines.append("## Aliases")
        lines.append("")
        for src in sorted(aliases):
            lines.append(f"- `{src}` → `{aliases[src]}`")
        lines.append("")
    problems = data.get("problems") or []
    if not problems:
        lines.append("No problem entries yet.")
        lines.append("")
        return "\n".join(lines)
    for problem in problems:
        lines.append(f"## {problem.get('id')}: {problem.get('name')}")
        lines.append("")
        lines.append(f"- opened_round: {problem.get('opened_round')}")
        if problem.get("status"):
            status_str = str(problem.get("status"))
            if problem.get("superseded_by"):
                status_str += f" (superseded_by: {problem.get('superseded_by')})"
            lines.append(f"- status: {status_str}")
        lines.append(f"- attempts: {len(problem.get('attempts') or [])}")
        lines.append("")
        for idx, attempt in enumerate(problem.get("attempts") or [], 1):
            lines.append(f"### Attempt {idx} (round {attempt.get('round')})")
            lines.append("")
            lines.append(f"- accepted: {str(bool(attempt.get('accepted'))).lower()}")
            lines.append(f"- what: {attempt.get('what')}")
            lines.append(f"- rationale: {attempt.get('rationale')}")
            lines.append(f"- files: {', '.join(attempt.get('files') or []) or '(none)'}")
            lines.append(f"- predicted: {', '.join(attempt.get('predicted') or []) or '(none)'}")
            lines.append(f"- fixed: {', '.join(attempt.get('fixed') or []) or '(none)'}")
            lines.append(f"- missed: {', '.join(attempt.get('missed') or []) or '(none)'}")
            lines.append(f"- passed/total: {attempt.get('passed')}/{attempt.get('total')}")
            meta_bits = []
            if attempt.get("transfer_class"):
                meta_bits.append(f"transfer_class={attempt['transfer_class']}")
            if attempt.get("module"):
                meta_bits.append(f"module={attempt['module']}")
            if attempt.get("outcome_state"):
                meta_bits.append(f"outcome_state={attempt['outcome_state']}")
            if attempt.get("cost_delta"):
                cd = attempt["cost_delta"]
                cd_parts = [f"{k}={cd[k]}" for k in ("tokens_delta", "latency_ms_delta") if k in cd and cd[k] is not None]
                if cd_parts:
                    meta_bits.append("cost_delta={" + ", ".join(cd_parts) + "}")
            if meta_bits:
                lines.append("- metadata: " + "; ".join(meta_bits))
            lines.append(
                "- provenance: "
                f"domain={attempt.get('domain')}; "
                f"benchmark={attempt.get('benchmark')}; "
                f"policy={attempt.get('policy')}; "
                f"harness_generation={attempt.get('harness_generation')}; "
                f"recorded_at={attempt.get('recorded_at')}"
            )
            lines.append("")
    return "\n".join(lines)


@contextlib.contextmanager
def _sim_lock(repo_root: Path, timeout: float = SIM_LOCK_TIMEOUT_SECONDS) -> Iterator[None]:
    """Exclusive `O_EXCL` file lock around read-modify-write SIM mutations."""
    lock = sim_lock_path(repo_root)
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + max(0.2, timeout)
    fd: Optional[int] = None
    while True:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.write(fd, f"pid={os.getpid()} ts={time.time():.3f}\n".encode("ascii"))
            os.close(fd)
            fd = None
            break
        except OSError as exc:
            if exc.errno != errno.EEXIST:
                raise
            try:
                age = time.time() - lock.stat().st_mtime
                if age > SIM_LOCK_STALE_SECONDS:
                    lock.unlink(missing_ok=True)
                    continue
            except OSError:
                continue
            if time.monotonic() >= deadline:
                raise TimeoutError(f"timed out acquiring SIM lock {lock.as_posix()}")
            time.sleep(0.05)
    try:
        yield
    finally:
        try:
            lock.unlink(missing_ok=True)
        except OSError:
            pass


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_sim(repo_root: Path, data: Dict[str, Any]) -> List[str]:
    errors = validate_sim(data)
    if errors:
        return errors
    root = harness_root(repo_root).resolve()
    json_path = sim_path(repo_root).resolve()
    md_path = sim_md_path(repo_root).resolve()
    if root not in json_path.parents or root not in md_path.parents:
        return ["SIM path escaped the harness root"]
    _atomic_write(json_path, json.dumps(data, indent=2, sort_keys=True) + "\n")
    _atomic_write(md_path, render_markdown(data))
    return []


def check_sim_md_drift(repo_root: Path, data: Dict[str, Any]) -> List[str]:
    """Fail closed when `SIM.md` is missing or out of sync with canonical `sim.json`."""
    md_path = sim_md_path(repo_root)
    if not md_path.is_file():
        return [f"{SIM_MD_NAME} is missing; regenerate it from `sim.json`"]
    if md_path.read_text(encoding="utf-8") != render_markdown(data):
        return [f"{SIM_MD_NAME} is stale (differs from render_markdown(sim.json)); regenerate it"]
    return []


def seed_sim(repo_root: Path) -> Dict[str, Any]:
    path = sim_path(repo_root)
    if path.is_file():
        data, errors = load_sim(repo_root)
        return {"ok": not errors, "seeded": False, "errors": errors, "path": str(path)}
    with _sim_lock(repo_root):
        if path.is_file():
            data, errors = load_sim(repo_root)
            return {"ok": not errors, "seeded": False, "errors": errors, "path": str(path)}
        errors = write_sim(repo_root, empty_sim())
    return {"ok": not errors, "seeded": not errors, "errors": errors, "path": str(path)}


def migrate_sim(repo_root: Path, *, force_backup: bool = False) -> Dict[str, Any]:
    """Explicitly migrate a v1 `sim.json` to `ainish-rag/sim/v2`, preserving a v1 backup.

    Per operator ruling `v2-explicit-migration`: context reads never mutate v1
    records. Migration writes `.agents/context-harness/sim.v1.backup.json` first,
    upgrades the schema cleanly to v2, invalidates any prior detached signature
    so the migrated record enters `pending` state, and directs the operator to
    run `ainish-context sim-sign`.
    """
    src = sim_path(repo_root)
    if not src.is_file():
        return {"ok": False, "errors": [f"missing {src.as_posix()}; nothing to migrate"]}
    backup = sim_v1_backup_path(repo_root)
    with _sim_lock(repo_root):
        raw_text = src.read_text(encoding="utf-8")
        data, errors = load_sim(repo_root, missing_ok=False)
        if data is None or errors:
            return {"ok": False, "errors": errors or ["invalid source SIM"]}
        if data.get("format") == SIM_FORMAT_V2:
            return {
                "ok": True,
                "migrated": False,
                "format": SIM_FORMAT_V2,
                "path": str(src),
                "backup_path": str(backup) if backup.is_file() else None,
                "pending_signature": not sim_crypto.sim_sig_path(repo_root).is_file(),
                "errors": [],
            }
        if backup.is_file() and not force_backup:
            return {
                "ok": False,
                "errors": [
                    f"v1 backup already exists at {backup.as_posix()}; "
                    "pass --force-backup to overwrite it"
                ],
            }
        upgraded = json.loads(json.dumps(data))
        upgraded["format"] = SIM_FORMAT_V2
        for problem in upgraded.get("problems") or []:
            problem.setdefault("status", "active")
            for attempt in problem.get("attempts") or []:
                attempt.setdefault("outcome_state", "evaluated")
        up_errors = validate_sim(upgraded)
        if up_errors:
            return {"ok": False, "errors": up_errors}
        _atomic_write(backup, raw_text)
        w_errors = write_sim(repo_root, upgraded)
        if w_errors:
            return {"ok": False, "errors": w_errors}
        # Invalidate any stale detached signature so the upgraded v2 store enters clean pending state.
        sim_crypto.sim_sig_path(repo_root).unlink(missing_ok=True)
    return {
        "ok": True,
        "migrated": True,
        "format": SIM_FORMAT_V2,
        "path": str(src),
        "backup_path": str(backup),
        "pending_signature": True,
        "errors": [],
    }


def sign_sim(
    repo_root: Path,
    *,
    priv_key_path: Optional[Path] = None,
    rotate_anchor: bool = False,
) -> Dict[str, Any]:
    """Operator-only FIPS 204 ML-DSA-65 signing of validated canonical `sim.json`."""
    data, errors = load_sim(repo_root, missing_ok=False)
    if data is None or errors:
        return {"ok": False, "errors": errors or ["invalid SIM; refusing to sign"]}
    drift = check_sim_md_drift(repo_root, data)
    if drift:
        return {"ok": False, "errors": drift}
    res = sim_crypto.sign_sim_file(
        repo_root,
        sim_path(repo_root),
        priv_key_path=priv_key_path,
        rotate_anchor=rotate_anchor,
    )
    res["format"] = data.get("format")
    return res


def _resolve_problem(data: Dict[str, Any], name: str) -> Optional[Dict[str, Any]]:
    key = name.strip()
    for problem in data.get("problems") or []:
        if str(problem.get("name") or "").strip() == key:
            return problem
    return None


def append_attempt(
    repo_root: Path,
    *,
    name: str,
    attempt: Dict[str, Any],
    problem_status: Optional[str] = None,
    superseded_by: Optional[str] = None,
) -> Dict[str, Any]:
    """Append one validated SIM attempt under an `O_EXCL` atomic lock.

    Working-agent write path: NEVER reads private keys or signs. On a `v2` store,
    removes any stale detached signature so the new revision enters an explicit
    `pending` state awaiting operator `ainish-context sim-sign`.
    """
    name_errors = _check_text("name", name, max_len=MAX_NAME, required=True)
    if name_errors:
        return {"ok": False, "errors": name_errors}
    try:
        with _sim_lock(repo_root):
            data, errors = load_sim(repo_root, missing_ok=True)
            if data is None:
                return {"ok": False, "errors": errors}
            fmt = str(data.get("format") or SIM_FORMAT_V1)
            attempt_errors = validate_attempt(attempt, sim_format=fmt)
            if attempt_errors:
                return {"ok": False, "errors": attempt_errors}
            problem = _resolve_problem(data, name)
            merged = False
            if problem is None:
                if len(data.get("problems") or []) >= MAX_PROBLEMS:
                    return {"ok": False, "errors": [f"problems exceeds {MAX_PROBLEMS} entries"]}
                pid = f"P{data['next_id']}"
                problem = {
                    "id": pid,
                    "name": name.strip(),
                    "opened_round": int(attempt["round"]),
                    "attempts": [],
                }
                if fmt == SIM_FORMAT_V2:
                    problem["status"] = problem_status or "active"
                elif problem_status:
                    problem["status"] = problem_status
                if superseded_by:
                    problem["superseded_by"] = superseded_by
                data["problems"].append(problem)
                data["next_id"] = int(data["next_id"]) + 1
            else:
                if len(problem.get("attempts") or []) >= MAX_ATTEMPTS:
                    return {"ok": False, "errors": [f"attempts for {problem['id']} exceeds {MAX_ATTEMPTS}"]}
                if problem_status:
                    problem["status"] = problem_status
                if superseded_by:
                    problem["superseded_by"] = superseded_by
                merged = True
            problem["attempts"].append(dict(attempt))
            write_errors = write_sim(repo_root, data)
            if write_errors:
                return {"ok": False, "errors": write_errors}
            pending_sig = False
            if fmt == SIM_FORMAT_V2:
                # Invalidate prior detached signature cleanly; operator must run `sim-sign`.
                sim_crypto.sim_sig_path(repo_root).unlink(missing_ok=True)
                pending_sig = True
            return {
                "ok": True,
                "format": fmt,
                "merged": merged,
                "problem_id": problem["id"],
                "attempts": len(problem["attempts"]),
                "pending_signature": pending_sig,
                "path": str(sim_path(repo_root)),
            }
    except TimeoutError as exc:
        return {"ok": False, "errors": [str(exc)]}


def status(repo_root: Path) -> Dict[str, Any]:
    path = sim_path(repo_root)
    if not path.is_file():
        return {
            "format": "ainish-rag/sim-status/v1",
            "ok": True,
            "present": False,
            "path": str(path),
            "problems": 0,
            "attempts": 0,
            "signature_status": "absent",
        }
    data, errors = load_sim(repo_root)
    if data is None:
        return {
            "format": "ainish-rag/sim-status/v1",
            "ok": False,
            "present": True,
            "path": str(path),
            "errors": errors,
            "signature_status": "invalid",
        }
    fmt = str(data.get("format") or SIM_FORMAT_V1)
    if fmt == SIM_FORMAT_V2:
        sig_state, sig_detail = sim_crypto.verify_sim_signature(repo_root, path)
    else:
        sig_state, sig_detail = "unsigned-v1", ""
    attempts = sum(len(p.get("attempts") or []) for p in data.get("problems") or [])
    return {
        "format": "ainish-rag/sim-status/v1",
        "sim_format": fmt,
        "ok": True,
        "present": True,
        "path": str(path),
        "problems": len(data.get("problems") or []),
        "attempts": attempts,
        "next_id": data.get("next_id"),
        "problem_ids": [p.get("id") for p in data.get("problems") or []],
        "signature_status": sig_state,
        "signature_detail": sig_detail,
    }


def read_state(repo_root: Path) -> Dict[str, Any]:
    """Classify the SIM a `--context` run sees.

    States:
      - `absent`: no `sim.json` (not an error on a fresh repo)
      - `invalid`: present but fails JSON/schema validation
      - `pending`: valid `v2` store awaiting operator `sim-sign` (0 hits; degrades)
      - `invalid_sig`: valid `v2` store with tampered/mismatched `.sig` or anchor (0 hits; degrades)
      - `unverified`: valid `v2` store on a host lacking FIPS 204 verifier (0 hits; degrades)
      - `ok`: valid `v1` store (strict backward-compatible read) or cryptographically verified `v2`
    """
    path = sim_path(repo_root)
    if not path.is_file():
        return {"state": "absent", "data": None, "errors": []}
    try:
        raw_bytes = path.read_bytes()
        data = json.loads(raw_bytes.decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        return {"state": "invalid", "data": None, "errors": [f"unreadable SIM: {exc}"]}
    errors = validate_sim(data)
    if errors:
        return {"state": "invalid", "data": None, "errors": errors}
    if data.get("format") == SIM_FORMAT_V2:
        sig_state, sig_detail = sim_crypto.verify_sim_signature(repo_root, path, raw_bytes)
        if sig_state != "ok":
            return {"state": sig_state, "data": None, "errors": [sig_detail]}
    return {"state": "ok", "data": data, "errors": []}


def _tokens(text: str) -> List[str]:
    """Lowercased word tokens. Path and identifier tokens are split on their
    separators, so `src/context/scaffold.py` matches a task that says `scaffold`."""
    tokens: List[str] = []
    for raw in re.findall(r"[A-Za-z0-9_./-]+", text or ""):
        for part in re.split(r"[._/-]+", raw.lower()):
            if len(part) >= MATCH_MIN_TOKEN_LEN and part not in MATCH_STOPWORDS:
                tokens.append(part)
    return tokens


def resolve_alias(data: Dict[str, Any], problem_id: str) -> str:
    """Follow `data["aliases"]` chains deterministically with cycle protection."""
    aliases = data.get("aliases") or {}
    cur = str(problem_id or "").strip().upper()
    seen = set()
    while cur in aliases and cur not in seen:
        seen.add(cur)
        nxt = str(aliases.get(cur) or "").strip().upper()
        if not nxt:
            break
        cur = nxt
    return cur


def _unresolved_all_missed(problem: Dict[str, Any]) -> List[str]:
    """Return predicted targets missed in any attempt and never fixed in a later attempt.

    Realizes arXiv:2611.18856 Appendix F.2 (P8) and F.4 (P3): unresolved
    predictions stay visible even when newer attempts change focus.
    """
    unresolved: List[str] = []
    for attempt in problem.get("attempts") or []:
        for fixed_item in attempt.get("fixed") or []:
            key = str(fixed_item)
            if key in unresolved:
                unresolved.remove(key)
        for missed_item in attempt.get("missed") or []:
            key = str(missed_item)
            if key and key not in unresolved:
                unresolved.append(key)
    return unresolved


def _prediction_hit_rate(problem: Dict[str, Any]) -> Optional[float]:
    """AHE pre-eval accounting: fraction of predicted targets observed fixed."""
    total_pred = 0
    total_hit = 0
    for attempt in problem.get("attempts") or []:
        if attempt.get("outcome_state") == "unevaluated":
            continue
        preds = [str(x) for x in (attempt.get("predicted") or []) if str(x)]
        fixed = {str(x) for x in (attempt.get("fixed") or []) if str(x)}
        if preds:
            total_pred += len(preds)
            total_hit += sum(1 for p in preds if p in fixed)
    if total_pred == 0:
        return None
    return round(total_hit / total_pred, 3)


def show_problem(
    data: Dict[str, Any],
    problem_id: Optional[str] = None,
    *,
    scrub=None,
    include_history: bool = True,
) -> Dict[str, Any]:
    """Read-only drill-down for `ainish-context sim-show [P<id>]`.

    Resolves aliases, retains failed/replaced attempts and unresolved
    predictions, computes AHE prediction hit-rate, flags rejected attempts with
    a D.2 revisit notice, and passes prose through `scrub` when provided.
    """
    flags: List[str] = []

    def clean(text: str) -> str:
        if scrub is None:
            return text
        cleaned, found = scrub(text)
        if found:
            flags.extend(found)
        return cleaned

    problems = data.get("problems") or []
    if problem_id:
        requested = str(problem_id).strip().upper()
        resolved = resolve_alias(data, requested)
        match = next((p for p in problems if str(p.get("id") or "").upper() == resolved), None)
        if match is None:
            return {
                "format": "ainish-rag/sim-show/v1",
                "ok": False,
                "problem_id": requested,
                "resolved_id": resolved,
                "problems": [],
                "text": "",
                "flags": [],
                "errors": [f"problem {requested!r} (resolved {resolved!r}) not found in SIM"],
            }
        selected = [match]
    else:
        requested = None
        resolved = None
        selected = [
            p for p in problems
            if include_history or str(p.get("status") or "active") not in ("resolved", "superseded")
        ]

    lines: List[str] = []
    if not selected:
        lines.append("SIM contains no recorded problems yet.")
    for problem in selected:
        pid = str(problem.get("id") or "P?")
        attempts = problem.get("attempts") or []
        unresolved = _unresolved_all_missed(problem)
        hit_rate = _prediction_hit_rate(problem)
        status_bit = f" | status: {problem.get('status')}" if problem.get("status") else ""
        if problem.get("superseded_by"):
            status_bit += f"->{problem.get('superseded_by')}"
        rate_bit = f" | pred_hit_rate: {hit_rate:.3f}" if hit_rate is not None else ""
        lines.append(f"## {pid}: {clean(str(problem.get('name') or ''))}")
        lines.append(
            f"- opened_round: {problem.get('opened_round')}{status_bit} | "
            f"attempts: {len(attempts)} | unresolved_missed: {_join(unresolved)}{rate_bit}"
        )
        for idx, attempt in enumerate(attempts, 1):
            accepted = bool(attempt.get("accepted"))
            revisit = "" if accepted else " [revisit only with new evidence]"
            lines.append(
                f"### Attempt {idx} (round {attempt.get('round')}, "
                f"accepted={str(accepted).lower()}, "
                f"passed={attempt.get('passed')}/{attempt.get('total')}){revisit}"
            )
            lines.append(f"- what: {clean(str(attempt.get('what') or ''))}")
            lines.append(f"- rationale: {clean(str(attempt.get('rationale') or ''))}")
            lines.append(f"- files: {_join(attempt.get('files'))}")
            lines.append(f"- predicted: {clean(_join(attempt.get('predicted')))}")
            lines.append(
                f"- observed fixed: {clean(_join(attempt.get('fixed')))} | "
                f"missed: {clean(_join(attempt.get('missed')))}"
            )
            meta_bits = []
            for mk in ("transfer_class", "module", "outcome_state"):
                if attempt.get(mk):
                    meta_bits.append(f"{mk}={attempt[mk]}")
            if attempt.get("cost_delta"):
                cd = attempt["cost_delta"]
                cd_str = ", ".join(f"{k}={cd[k]}" for k in ("tokens_delta", "latency_ms_delta") if k in cd and cd[k] is not None)
                if cd_str:
                    meta_bits.append(f"cost_delta=({cd_str})")
            if meta_bits:
                lines.append(f"- metadata: {'; '.join(meta_bits)}")
            lines.append(
                "- provenance: "
                f"domain={clean(str(attempt.get('domain') or ''))}; "
                f"benchmark={clean(str(attempt.get('benchmark') or ''))}; "
                f"policy={clean(str(attempt.get('policy') or ''))}; "
                f"harness_generation={attempt.get('harness_generation')}; "
                f"recorded_at={attempt.get('recorded_at')}"
            )
        lines.append("")

    return {
        "format": "ainish-rag/sim-show/v1",
        "ok": True,
        "problem_id": requested,
        "resolved_id": resolved,
        "problems": selected,
        "unresolved_by_problem": {
            str(p.get("id") or ""): _unresolved_all_missed(p) for p in selected
        },
        "prediction_hit_rate_by_problem": {
            str(p.get("id") or ""): _prediction_hit_rate(p) for p in selected
        },
        "text": "\n".join(lines).strip(),
        "flags": list(dict.fromkeys(flags)),
        "errors": [],
    }


_PATH_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_.:/-])([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+)")


def _path_tokens(text: str) -> set:
    """Extract normalized repo-relative slash paths mentioned in `text`."""
    out = set()
    for m in _PATH_TOKEN_RE.finditer(text or ""):
        tok = m.group(1).rstrip(".,:;)`'\"").replace("\\", "/").lstrip("./")
        if tok and ".." not in tok and not tok.startswith(("http:", "https:")):
            out.add(tok.lower())
    return out


def _match_score(
    task_tokens: set,
    problem: Dict[str, Any],
    *,
    task_paths: Optional[set] = None,
) -> int:
    """Weighted, de-duplicated token overlap between the task and a problem."""
    attempts = problem.get("attempts") or []
    latest = attempts[-1] if attempts else {}
    weights: Dict[str, int] = {}
    for text, weight in (
        (str(problem.get("name") or ""), 3),
        (str(latest.get("what") or ""), 2),
        (str(latest.get("rationale") or ""), 2),
    ):
        for tok in _tokens(text):
            if tok in task_tokens and weights.get(tok, 0) < weight:
                weights[tok] = weight
    exact_file_bonus = 0
    norm_task_paths = task_paths or set()
    for attempt in attempts:
        for path in attempt.get("files") or []:
            norm_p = str(path).replace("\\", "/").lstrip("./").lower()
            if norm_p and norm_p in norm_task_paths:
                exact_file_bonus = MATCH_MIN_SCORE
            for tok in _tokens(str(path)):
                if tok in task_tokens and weights.get(tok, 0) < 1:
                    weights[tok] = 1
    return sum(weights.values()) + exact_file_bonus


def _recorded_epoch(value: Any) -> float:
    if not isinstance(value, str) or not value.strip():
        return 0.0
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return 0.0


def _provenance_bonus(
    task_tokens: set,
    problem: Dict[str, Any],
    *,
    current_generation: Optional[int] = None,
) -> int:
    """Deterministic provenance tie-breaker (arXiv:2611.18856 D.2 rules 2/8, F.5).

    Applied ONLY after a problem clears `MATCH_MIN_SCORE` so provenance never
    manufactures false-positive hits on unrelated tasks.
    """
    attempts = problem.get("attempts") or []
    latest = attempts[-1] if attempts else {}
    bonus = 0
    mod = str(latest.get("module") or "")
    if mod and any(tok in task_tokens for tok in _tokens(mod)):
        bonus += 1
    dom = str(latest.get("domain") or "")
    if dom and any(tok in task_tokens for tok in _tokens(dom)):
        bonus += 1
    if current_generation is not None and latest.get("harness_generation") == current_generation:
        bonus += 1
    if latest.get("transfer_class") in ("reused_directly", "reused_with_adaptation"):
        bonus += 1
    return bonus


def match_problems(
    data: Dict[str, Any],
    task: str,
    *,
    limit: int = MATCH_MAX_HITS,
    include_history: bool = False,
    current_generation: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Rank problems by deterministic token overlap with `task`, refined by provenance & recency.

    Problems marked `resolved` or `superseded` are filtered out by default so
    retired failure modes do not crowd active guidance unless `include_history=True`.
    Token overlap (`>= MATCH_MIN_SCORE`) is the primary key; provenance match
    (`module`/`domain`/`harness_generation`/`transfer_class`) and `recorded_at`
    recency break ties deterministically. No embeddings, no model call.
    """
    task_tokens = set(_tokens(task))
    task_paths = _path_tokens(task)
    if not task_tokens and not task_paths:
        return []
    scored = []
    for problem in data.get("problems") or []:
        pstatus = str(problem.get("status") or "active")
        if not include_history and pstatus in ("resolved", "superseded"):
            continue
        score = _match_score(task_tokens, problem, task_paths=task_paths)
        if score >= MATCH_MIN_SCORE:
            attempts = problem.get("attempts") or []
            latest = attempts[-1] if attempts else {}
            prov = _provenance_bonus(task_tokens, problem, current_generation=current_generation)
            rec = _recorded_epoch(latest.get("recorded_at"))
            scored.append((score, prov, rec, problem))
    scored.sort(key=lambda tup: (-tup[0], -tup[1], -tup[2]))
    return [problem for _, _, _, problem in scored[: max(0, limit)]]


def _clip(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def _join(value: Any) -> str:
    return ", ".join(str(v) for v in (value or [])) or "(none)"


def _format_hit(problem: Dict[str, Any]) -> str:
    """One matched problem as a compact, evidence-shaped block."""
    attempts = problem.get("attempts") or []
    latest = attempts[-1] if attempts else {}
    pid = str(problem.get("id") or "P?")
    name = _clip(str(problem.get("name") or ""), 160)
    count = len(attempts)
    history = f"{count} attempt" + ("s" if count != 1 else "")
    accepted = bool(latest.get("accepted"))
    outcome = "accepted" if accepted else "rejected; revisit only with new evidence"
    latest_missed = set(str(x) for x in (latest.get("missed") or []))
    prior_unresolved = [m for m in _unresolved_all_missed(problem) if m not in latest_missed]
    lines = [
        f"[sim] {pid} {name} ({history}, latest round {latest.get('round')} {outcome} "
        f"{latest.get('passed', 0)}/{latest.get('total', 0)})",
        f"  what: {_clip(str(latest.get('what') or ''), 160)}",
        f"  rationale: {_clip(str(latest.get('rationale') or ''), 200)}",
        f"  predicted: {_clip(_join(latest.get('predicted')), 160)}",
        f"  observed fixed: {_clip(_join(latest.get('fixed')), 120)}"
        f" | missed: {_clip(_join(latest.get('missed')), 120)}",
    ]
    if prior_unresolved:
        lines.append(f"  unresolved prior missed: {_clip(_join(prior_unresolved), 140)}")
    meta_extra = []
    if latest.get("transfer_class"):
        meta_extra.append(f"transfer={latest['transfer_class']}")
    if latest.get("module"):
        meta_extra.append(f"module={latest['module']}")
    extra_str = ("; " + "; ".join(meta_extra)) if meta_extra else ""
    lines.append(
        "  provenance: "
        f"domain={latest.get('domain')}; benchmark={latest.get('benchmark')}; "
        f"policy={latest.get('policy')}; "
        f"harness_generation={latest.get('harness_generation')}{extra_str}"
    )
    return "\n".join(lines)


def _format_hit_compact(problem: Dict[str, Any]) -> str:
    """One-line E.4.1 micro-evidence `[sim]` hit for default/compact invariants budgets."""
    attempts = problem.get("attempts") or []
    latest = attempts[-1] if attempts else {}
    pid = str(problem.get("id") or "P?")
    name = _clip(str(problem.get("name") or ""), 76)
    why = _clip(str(latest.get("rationale") or latest.get("what") or ""), 84)
    accepted = bool(latest.get("accepted"))
    outcome = "ok" if accepted else "rej(revisit-needs-new-evidence)"
    passed = latest.get("passed", 0)
    total = latest.get("total", 0)
    unresolved = _unresolved_all_missed(problem)
    miss_bit = (
        f"missed:{len(unresolved)}({_clip(', '.join(unresolved), 24)})"
        if unresolved
        else "missed:0"
    )
    gen = latest.get("harness_generation", 0)
    domain = _clip(str(latest.get("domain") or "unknown"), 22)
    return (
        f"[sim] {pid} {name} (r{latest.get('round')} {outcome} {passed}/{total}, "
        f"{miss_bit}, gen{gen}/{domain}; why: {why}; show: `ainish-context sim-show {pid}`)"
    )


def _format_hit_minimal(problem: Dict[str, Any]) -> str:
    """Ultra-compact floor when remaining invariants budget cannot fit micro-evidence."""
    attempts = problem.get("attempts") or []
    latest = attempts[-1] if attempts else {}
    pid = str(problem.get("id") or "P?")
    name = _clip(str(problem.get("name") or ""), 60)
    outcome = "ok" if bool(latest.get("accepted")) else "rej"
    return (
        f"[sim] {pid} {name} (r{latest.get('round')} {outcome} "
        f"{latest.get('passed', 0)}/{latest.get('total', 0)}; show: `ainish-context sim-show {pid}`)"
    )


def render_matches(
    data: Dict[str, Any],
    task: str,
    token_cap: int,
    *,
    estimate=None,
    scrub=None,
    flag_sink: Optional[List[str]] = None,
    include_history: bool = False,
) -> str:
    """Budgeted `[sim]` lines for the `invariants_and_gotchas` section."""
    if token_cap <= 0 or not (data.get("problems") or []):
        return ""
    cost_of = estimate or (lambda text: max(1, len(text) // 4))

    def clean(text: str) -> str:
        if scrub is None:
            return text
        cleaned, flags = scrub(text)
        if flag_sink is not None and flags:
            flag_sink.extend(flags)
        return cleaned

    lines: List[str] = []
    used = 0
    for problem in match_problems(data, task, include_history=include_history):
        chosen_block = None
        chosen_cost = 0
        for formatter in (_format_hit, _format_hit_compact, _format_hit_minimal):
            candidate = clean(formatter(problem))
            cost = cost_of(candidate)
            if used + cost <= token_cap:
                chosen_block = candidate
                chosen_cost = cost
                break
        if chosen_block is None:
            continue
        lines.append(chosen_block)
        used += chosen_cost
    return "\n\n".join(lines)
