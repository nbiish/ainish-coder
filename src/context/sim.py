#!/usr/bin/env python3
"""Self-Improvement Memory (SIM) for the context harness.

Adapted from arXiv:2611.18856 Appendix D.3. This module stores why a harness edit
was made, what it was predicted to fix, what was observed, and the evaluation
context. It does not propose or select edits.

Reading is split from writing. `--context` (RPA ContextPrime) surfaces matched
past harness edits as advisory evidence through `render_matches`; it never calls
the write path. Writes happen only through `append_attempt`
(`ainish-context sim-append`), off the compiler.

Decisions live here: schema checks, identical-name merges, matching caps, and
refusals are deterministic. A missing or invalid record is an error, never an
empty success.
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

# Read-path caps (RPA SimMatch). The paper reads all entries untruncated; this
# compiler has a token budget, so it surfaces only the best-matching problems.
MATCH_MAX_HITS = 3
# With one vote per distinct token, the strongest single-token match is a name
# token (3). A threshold of 4 requires at least two distinct shared substance
# tokens, so one generic word (`context`, `engine`, `sim`) cannot surface a hit.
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

# Gate-internal measurement names refused in SIM records (adapted from Harness²
# `assert_tree_has_no_grader_verdicts`). Ordinary engineering nouns like
# `coverage` and `freshness` are intentionally omitted here: working agents
# legitimately document test coverage and `verify.py`'s `dox_freshness` check,
# whereas Phase-0 scorer/gate internals remain blocked.
ACCEPTANCE_MARKERS = (
    "concentration", "redundancy",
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


def read_state(repo_root: Path) -> Dict[str, Any]:
    """Classify the SIM a `--context` run sees: `absent`, `invalid`, or `ok`.

    The hot path must not turn a broken record into an empty success, so the
    caller branches on `state` instead of on a missing payload. Absent is not
    an error: a fresh repo has no harness-edit history yet.
    """
    if not sim_path(repo_root).is_file():
        return {"state": "absent", "data": None, "errors": []}
    data, errors = load_sim(repo_root)
    if data is None:
        return {"state": "invalid", "data": None, "errors": errors}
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


def show_problem(
    data: Dict[str, Any],
    problem_id: Optional[str] = None,
    *,
    scrub=None,
) -> Dict[str, Any]:
    """Read-only drill-down for `ainish-context sim-show [P<id>]`.

    Replaces the broken compact-hit pointer to `sim-status` (which only prints
    counts/IDs). Resolves aliases, retains failed/replaced attempts and
    unresolved predictions, and passes prose through `scrub` when provided.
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
        selected = list(problems)

    lines: List[str] = []
    if not selected:
        lines.append("SIM contains no recorded problems yet.")
    for problem in selected:
        pid = str(problem.get("id") or "P?")
        attempts = problem.get("attempts") or []
        unresolved = _unresolved_all_missed(problem)
        lines.append(f"## {pid}: {clean(str(problem.get('name') or ''))}")
        lines.append(
            f"- opened_round: {problem.get('opened_round')} | attempts: {len(attempts)} | "
            f"unresolved_missed: {_join(unresolved)}"
        )
        for idx, attempt in enumerate(attempts, 1):
            lines.append(
                f"### Attempt {idx} (round {attempt.get('round')}, "
                f"accepted={str(bool(attempt.get('accepted'))).lower()}, "
                f"passed={attempt.get('passed')}/{attempt.get('total')})"
            )
            lines.append(f"- what: {clean(str(attempt.get('what') or ''))}")
            lines.append(f"- rationale: {clean(str(attempt.get('rationale') or ''))}")
            lines.append(f"- files: {_join(attempt.get('files'))}")
            lines.append(f"- predicted: {clean(_join(attempt.get('predicted')))}")
            lines.append(
                f"- observed fixed: {clean(_join(attempt.get('fixed')))} | "
                f"missed: {clean(_join(attempt.get('missed')))}"
            )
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
    """Weighted, de-duplicated token overlap between the task and a problem.

    Each distinct token counts once per problem, at the highest weight it
    earned across fields:
      - exact repo-relative file path match against any attempt's `files`: +4 once
      - root-cause `name`: 3
      - latest attempt `what` and `rationale`: 2 (arXiv:2611.18856 F.6: rationale transfers)
      - union of `files` tokens across all attempts: 1 (F.4 P3: earlier touched files stay matchable)

    De-duplication prevents one generic token (`context`, `engine`, `sim`) from
    clearing MATCH_MIN_SCORE=4 by repeating across fields, while exact path
    matches ensure touching a SIM-tracked file surfaces its history reliably.
    """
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


def match_problems(
    data: Dict[str, Any], task: str, *, limit: int = MATCH_MAX_HITS
) -> List[Dict[str, Any]]:
    """Rank problems by deterministic token overlap with `task`; best first.

    Ties keep store order, so the same task over the same SIM always yields the
    same hits. No embeddings, no model call.
    """
    task_tokens = set(_tokens(task))
    task_paths = _path_tokens(task)
    if not task_tokens and not task_paths:
        return []
    scored = []
    for problem in data.get("problems") or []:
        score = _match_score(task_tokens, problem, task_paths=task_paths)
        if score >= MATCH_MIN_SCORE:
            scored.append((score, problem))
    scored.sort(key=lambda pair: -pair[0])
    return [problem for _, problem in scored[: max(0, limit)]]


def _clip(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def _join(value: Any) -> str:
    return ", ".join(str(v) for v in (value or [])) or "(none)"


def _format_hit(problem: Dict[str, Any]) -> str:
    """One matched problem as a compact, evidence-shaped block.

    Root-cause-only memory is insufficient (paper E.4.1): the latest attempt's
    rationale, predicted-vs-observed outcome, any unresolved prior missed
    predictions (F.2/F.4), and provenance travel with the name.
    """
    attempts = problem.get("attempts") or []
    latest = attempts[-1] if attempts else {}
    pid = str(problem.get("id") or "P?")
    name = _clip(str(problem.get("name") or ""), 160)
    count = len(attempts)
    history = f"{count} attempt" + ("s" if count != 1 else "")
    outcome = "accepted" if bool(latest.get("accepted")) else "rejected"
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
    lines.append(
        "  provenance: "
        f"domain={latest.get('domain')}; benchmark={latest.get('benchmark')}; "
        f"policy={latest.get('policy')}; "
        f"harness_generation={latest.get('harness_generation')}"
    )
    return "\n".join(lines)


def _format_hit_compact(problem: Dict[str, Any]) -> str:
    """One-line E.4.1 micro-evidence `[sim]` hit for default/compact invariants budgets.

    Paper E.4.1 proves root-cause-only memory underperforms Full SIM; even at
    tight budgets (135/180 tok or 50% non-starving sub-budgets), this line
    retains outcome (`ok|rej`, passed/total, unresolved missed), clipped
    rationale (`why:`), provenance (`gen`/`domain`), and a working drill-down
    command (`ainish-context sim-show P<id>`).
    """
    attempts = problem.get("attempts") or []
    latest = attempts[-1] if attempts else {}
    pid = str(problem.get("id") or "P?")
    name = _clip(str(problem.get("name") or ""), 76)
    why = _clip(str(latest.get("rationale") or latest.get("what") or ""), 84)
    outcome = "ok" if bool(latest.get("accepted")) else "rej"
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
) -> str:
    """Budgeted `[sim]` lines for the `invariants_and_gotchas` section.

    Returns "" when nothing matches, even the minimal form exceeds the cap, or
    there are no problems. Never emits `SIM.md` or the full record. Packs
    adaptively across three tiers (full -> E.4.1 micro-evidence -> minimal) and
    continues past oversized hits so smaller matches are not suppressed.
    """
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
    for problem in match_problems(data, task):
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
