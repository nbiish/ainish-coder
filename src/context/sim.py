#!/usr/bin/env python3
"""Self-Improvement Memory (SIM) for the context harness.

Adapted from arXiv:2611.18856 Appendix D.3. This module stores why a harness edit
was made, what it was predicted to fix, what was observed, and the evaluation
context. It does not propose or select edits, and it is not read on the
`--context` hot path.

Decisions live here: schema checks, identical-name merges, and refusals are
deterministic. A missing or invalid record is an error, never an empty success.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SIM_FORMAT = "ainish-rag/sim/v1"
SIM_NAME = "sim.json"
SIM_MD_NAME = "SIM.md"
PROBLEM_ID_RE = re.compile(r"^P[1-9][0-9]*$")
MAX_NAME = 240
MAX_TEXT = 2000
MAX_LIST = 64
MAX_ITEM = 240
MAX_PROBLEMS = 256
MAX_ATTEMPTS = 128

# Same gate-internal names the harness already refuses in learned artefacts.
ACCEPTANCE_MARKERS = (
    "coverage", "concentration", "freshness", "redundancy",
    "win_rate", "winrate", "noul", "decision_score",
)
SECRET_PATTERNS = (
    re.compile(r"\b[A-Z][A-Z0-9_]*_(KEY|TOKEN|SECRET|PASSWORD|PASSWD)\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b(sk|pk|ghp|gho|xox[baprs])[-_][A-Za-z0-9]{12,}\b"),
)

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


def empty_sim() -> Dict[str, Any]:
    return {
        "format": SIM_FORMAT,
        "next_id": 1,
        "carried_from": {},
        "aliases": {},
        "problems": [],
    }


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _contains_marker(text: str) -> Optional[str]:
    lowered = text.lower()
    for marker in ACCEPTANCE_MARKERS:
        if re.search(r"\b" + re.escape(marker) + r"\b", lowered):
            return marker
    return None


def _secret_hit(text: str) -> bool:
    return any(p.search(text) for p in SECRET_PATTERNS)


def _check_text(label: str, value: Any, *, max_len: int, required: bool) -> List[str]:
    errors: List[str] = []
    if not isinstance(value, str):
        return [f"{label} must be a string"]
    if required and not value.strip():
        errors.append(f"{label} is required")
    if len(value) > max_len:
        errors.append(f"{label} exceeds {max_len} characters")
    marker = _contains_marker(value)
    if marker:
        errors.append(f"{label} names acceptance-gate internal {marker!r}")
    if _secret_hit(value):
        errors.append(f"{label} looks like a secret")
    return errors


def _check_str_list(label: str, value: Any) -> List[str]:
    errors: List[str] = []
    if not isinstance(value, list):
        return [f"{label} must be a list"]
    if len(value) > MAX_LIST:
        errors.append(f"{label} exceeds {MAX_LIST} items")
    for i, item in enumerate(value):
        errors.extend(_check_text(f"{label}[{i}]", item, max_len=MAX_ITEM, required=True))
    return errors


def validate_attempt(attempt: Any, *, prefix: str = "attempt") -> List[str]:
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
        errors.extend(_check_str_list(f"{prefix}.{field}", attempt.get(field)))
    recorded = attempt.get("recorded_at")
    if isinstance(recorded, str) and recorded.strip():
        try:
            datetime.fromisoformat(recorded.replace("Z", "+00:00"))
        except ValueError:
            errors.append(f"{prefix}.recorded_at must be ISO-8601")
    return errors


def validate_sim(data: Any) -> List[str]:
    errors: List[str] = []
    if not isinstance(data, dict):
        return ["SIM root must be an object"]
    if data.get("format") != SIM_FORMAT:
        errors.append(f"format must be {SIM_FORMAT}")
    if not _is_int(data.get("next_id")) or int(data.get("next_id") or 0) < 1:
        errors.append("next_id must be an integer >= 1")
    if not isinstance(data.get("carried_from"), dict):
        errors.append("carried_from must be an object")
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
        attempts = problem.get("attempts")
        if not isinstance(attempts, list):
            errors.append(f"{prefix}.attempts must be a list")
            continue
        if len(attempts) > MAX_ATTEMPTS:
            errors.append(f"{prefix}.attempts exceeds {MAX_ATTEMPTS}")
        for j, attempt in enumerate(attempts):
            errors.extend(validate_attempt(attempt, prefix=f"{prefix}.attempts[{j}]"))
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
            lines.append(f"- {key}: `{carried[key]}`")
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


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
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


def seed_sim(repo_root: Path) -> Dict[str, Any]:
    path = sim_path(repo_root)
    if path.is_file():
        data, errors = load_sim(repo_root)
        return {"ok": not errors, "seeded": False, "errors": errors, "path": str(path)}
    errors = write_sim(repo_root, empty_sim())
    return {"ok": not errors, "seeded": not errors, "errors": errors, "path": str(path)}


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
) -> Dict[str, Any]:
    name_errors = _check_text("name", name, max_len=MAX_NAME, required=True)
    attempt_errors = validate_attempt(attempt)
    if name_errors or attempt_errors:
        return {"ok": False, "errors": name_errors + attempt_errors}
    data, errors = load_sim(repo_root, missing_ok=True)
    if data is None:
        return {"ok": False, "errors": errors}
    problem = _resolve_problem(data, name)
    merged = False
    if problem is None:
        pid = f"P{data['next_id']}"
        problem = {
            "id": pid,
            "name": name.strip(),
            "opened_round": int(attempt["round"]),
            "attempts": [],
        }
        data["problems"].append(problem)
        data["next_id"] = int(data["next_id"]) + 1
    else:
        merged = True
    problem["attempts"].append(dict(attempt))
    write_errors = write_sim(repo_root, data)
    if write_errors:
        return {"ok": False, "errors": write_errors}
    return {
        "ok": True,
        "merged": merged,
        "problem_id": problem["id"],
        "attempts": len(problem["attempts"]),
        "path": str(sim_path(repo_root)),
    }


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
        }
    data, errors = load_sim(repo_root)
    if data is None:
        return {
            "format": "ainish-rag/sim-status/v1",
            "ok": False,
            "present": True,
            "path": str(path),
            "errors": errors,
        }
    attempts = sum(len(p.get("attempts") or []) for p in data.get("problems") or [])
    return {
        "format": "ainish-rag/sim-status/v1",
        "ok": True,
        "present": True,
        "path": str(path),
        "problems": len(data.get("problems") or []),
        "attempts": attempts,
        "next_id": data.get("next_id"),
        "problem_ids": [p.get("id") for p in data.get("problems") or []],
    }
