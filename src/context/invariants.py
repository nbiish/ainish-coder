"""Deterministic Guarded Transition System (GTS) and commitment-conflict monitor.

Grounded in two Nov 2026 research papers:
  - SOTERIA (He, Desai, Malik, Gupta — Princeton University & Snowflake): represent agent workflows
    as guarded transitions with explicit recovery paths when a guard blocks an action. Crucially,
    compliance with tested guards does NOT guarantee task completion/utility (Table 2: 100%
    compliance vs 18.6% success on hard multi-step tasks).
  - OutfitterBench (Huang, Hong, Chen, Jiao, Liu, Ye — HIT, PKU, USTC): fixed deterministic rules
    outperformed Opus 5.5 by +76% in economic value. Reading an existing commitment is NOT the same
    as enforcing non-overlap before accepting a new one (the "double-booked lantern" failure), and
    binary pass/fail monitors miss cost/value variance.

This module implements both deterministic controls in pure stdlib Python (zero LLM, zero network):
  1. `evaluate_gts_state()`: computes ALLOWED vs BLOCKED transitions + executable recovery commands.
  2. `check_commitment_conflicts()`: detects overlapping active tasks, COMMS claims, and peer
     federation WIP touching the same branch or file paths BEFORE an agent edits.
  3. `check_action_consistency()`: unified pre-edit / pre-commit Spec Monitor returning exit-ready
     structured verdicts (`allow` | `block`).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_DONE_STATUSES = frozenset({"done", "completed", "merged", "closed", "abandoned", "superseded", "retired"})


def _strip_protocol(text: str) -> str:
    if "</PROTOCOL>" in text:
        return text.split("</PROTOCOL>", 1)[1]
    return text


def _extract_frontmatter_status_branch(text: str) -> Tuple[str, str, List[str]]:
    """Extract `(status, branch, scope_tokens)` from task/plan markdown without YAML deps."""
    status = ""
    branch = ""
    scope_tokens: List[str] = []
    for raw in text.splitlines()[:45]:
        s = raw.strip()
        low = s.lower()
        if low.startswith(("- status:", "status:")):
            if not status:
                status = s.split(":", 1)[1].strip().strip("`'\"").lower()
                # Normalize annotations like `done — PR #40 open`
                status = re.split(r"[\s—–|]", status, maxsplit=1)[0]
        elif low.startswith(("- branch:", "branch:")):
            if not branch:
                branch = s.split(":", 1)[1].strip().strip("`'\"")
        elif low.startswith(("- scope:", "scope:")):
            val = s.split(":", 1)[1].strip()
            for tok in re.split(r"[,\s;]+", val):
                cleaned = tok.strip("`'\"()").rstrip("/")
                if cleaned and ("/" in cleaned or "." in cleaned):
                    scope_tokens.append(cleaned)
    return status, branch, scope_tokens


def _path_overlaps(target: str, claimed: str) -> bool:
    t = target.replace("\\", "/").lstrip("./").rstrip("/")
    c = claimed.replace("\\", "/").lstrip("./").rstrip("/")
    if not t or not c:
        return False
    if t == c:
        return True
    # Directory scope claim covers files inside it (`src/context` covers `src/context/engine.py`).
    if t.startswith(c + "/") or c.startswith(t + "/"):
        return True
    return False


def _has_active_plan_for_branch(repo_root: Path, branch: str) -> Tuple[bool, Optional[str]]:
    plans_dir = repo_root / ".agents" / "plans"
    if not plans_dir.is_dir() or not branch or branch in ("main", "master", "(detached)"):
        return False, None
    for p in sorted(plans_dir.glob("*.md"), reverse=True):
        if p.name == "llms.txt" or p.name.startswith(("consolidates.", "DIGEST-")):
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        status, p_branch, _ = _extract_frontmatter_status_branch(text)
        if p_branch == branch and status in ("ready", "implementing", "designing", "done"):
            return True, p.name
    return False, None


def _gate_matches_head(repo_root: Path, head_commit: str) -> Tuple[bool, str]:
    gate_path = repo_root / ".agents" / "rag" / "gate-status.json"
    if not gate_path.is_file():
        return False, "absent"
    try:
        gs = json.loads(gate_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return False, "unreadable"
    g_commit = str(gs.get("commit") or "").strip()
    g_status = str(gs.get("status") or "").strip().upper()
    if not g_commit or not head_commit:
        return False, "stale"
    if head_commit.startswith(g_commit) or g_commit.startswith(head_commit):
        return (g_status in ("GREEN", "PASS", "OK"), g_status or "unknown")
    return False, f"stale ({g_commit} != {head_commit[:7]})"


def check_commitment_conflicts(
    repo_root: Path,
    branch: str,
    target_paths: Sequence[str],
    *,
    now_utc: Optional[datetime] = None,
) -> List[Dict[str, str]]:
    """Detect active overlapping commitments across tasks, COMMS, and peer federation feeds.

    Directly targets OutfitterBench's "double-booked lantern" failure mode: merely showing an
    agent another lane's record in orientation is insufficient; deterministic code must flag the
    concrete path/branch collision and supply a recovery path.
    """
    conflicts: List[Dict[str, str]] = []
    targets = [t.replace("\\", "/").lstrip("./") for t in target_paths if t]
    if not targets:
        return conflicts

    # 1. Active (non-done) `.agents/tasks/*.md` belonging to a DIFFERENT branch.
    tasks_dir = repo_root / ".agents" / "tasks"
    if tasks_dir.is_dir():
        for p in sorted(tasks_dir.glob("*.md"), reverse=True):
            if p.name == "llms.txt" or p.name.startswith(("consolidates.", "DIGEST-")):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            status, t_branch, scope_tokens = _extract_frontmatter_status_branch(text)
            if status in _DONE_STATUSES:
                continue
            if t_branch and branch and t_branch == branch:
                continue  # Our own lane's task record.
            for tgt in targets:
                hit = next((sc for sc in scope_tokens if _path_overlaps(tgt, sc)), None)
                if hit:
                    conflicts.append({
                        "kind": "active_task",
                        "source": f".agents/tasks/{p.name}",
                        "branch": t_branch or "unknown",
                        "path": tgt,
                        "claimed": hit,
                        "recovery": f"coordinate/integrate with branch `{t_branch or p.name}` or confirm it is closed before editing `{tgt}`",
                    })
                    break

    # 2. Today's COMMS ledger entries after `</PROTOCOL>`.
    ref_now = now_utc or datetime.now(timezone.utc)
    today_str = ref_now.strftime("%Y-%m-%d")
    comms_file = repo_root / ".agents" / "comms" / f"{today_str}-team.md"
    if comms_file.is_file():
        try:
            body = _strip_protocol(comms_file.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            body = ""
        for blk in re.split(r"(?m)^(?=### \[)", body):
            s = blk.strip()
            if not s.startswith("### ["):
                continue
            low = s.lower()
            if any(w in low for w in ("status: done", "status: merged", "status: closed", "checkout |")):
                continue
            header = s.splitlines()[0][4:].strip()[:100]
            if branch and branch not in ("main", "master") and branch in s:
                continue
            for tgt in targets:
                if tgt in s or Path(tgt).name in s:
                    conflicts.append({
                        "kind": "active_comms",
                        "source": f".agents/comms/{comms_file.name}",
                        "branch": header,
                        "path": tgt,
                        "claimed": tgt,
                        "recovery": f"check `{comms_file.name}` entry ({header}) before editing `{tgt}`",
                    })
                    break

    # 3. Federation CoD ledgers (today & yesterday) after `</PROTOCOL>` for peer `state:wip`.
    fed_dir = repo_root / ".agents" / "federation"
    if fed_dir.is_dir():
        for delta in (0, 1):
            day = (ref_now - timedelta(days=delta)).strftime("%Y-%m-%d")
            fed_file = fed_dir / f"{day}.md"
            if not fed_file.is_file():
                continue
            try:
                body = _strip_protocol(fed_file.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            for blk in re.split(r"(?m)^(?=### \[)", body):
                s = blk.strip()
                if not s.startswith("### [") or "state:wip" not in s:
                    continue
                header = s.splitlines()[0][4:].strip()
                if branch and f"branch:{branch}" in header:
                    continue
                for tgt in targets:
                    if tgt in s or Path(tgt).name in s:
                        conflicts.append({
                            "kind": "peer_wip",
                            "source": f".agents/federation/{fed_file.name}",
                            "branch": header[:90],
                            "path": tgt,
                            "claimed": tgt,
                            "recovery": f"run `ainish-coder --machine-sync --latest` and inspect peer WIP ({header[:60]}) before editing `{tgt}`",
                        })
                        break

    return conflicts


def evaluate_gts_state(
    repo_root: Path,
    *,
    branch: str,
    head_commit: str,
    dirty_count: int,
    target_paths: Sequence[str] = (),
    conflicts: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """Evaluate formal workflow guards and return ALLOWED / BLOCKED transitions with recovery paths."""
    active_conflicts = (
        conflicts
        if conflicts is not None
        else check_commitment_conflicts(repo_root, branch, target_paths)
    )
    on_protected = branch in ("main", "master", "(detached)")
    has_plan, plan_name = _has_active_plan_for_branch(repo_root, branch)
    gate_ok, gate_detail = _gate_matches_head(repo_root, head_commit)

    guards: Dict[str, Dict[str, Any]] = {
        "NON_PROTECTED_BRANCH": {
            "ok": not on_protected,
            "detail": f"on `{branch}`" if on_protected else f"branch `{branch}` isolated",
            "recovery": "git fetch origin main && git worktree add -b feat/<slug> ../<wt> origin/main",
        },
        "PLAN_EXISTS": {
            "ok": (not on_protected) and has_plan,
            "detail": f"plan `{plan_name}`" if has_plan else "no active plan for current branch",
            "recovery": "write `.agents/plans/{YYYY-MM-DD}-{HH}-{slug}.md` with frontmatter `branch:` and `status: implementing`",
        },
        "NO_COMMITMENT_CONFLICT": {
            "ok": len(active_conflicts) == 0,
            "detail": (
                "no overlapping active task/COMMS/peer WIP"
                if not active_conflicts
                else f"{len(active_conflicts)} conflict(s): {active_conflicts[0]['source']} ({active_conflicts[0]['path']})"
            ),
            "recovery": active_conflicts[0]["recovery"] if active_conflicts else "",
        },
        "GATE_FRESH": {
            "ok": gate_ok,
            "detail": f"gate={gate_detail}",
            "recovery": "ainish-context gate --summary",
        },
    }

    transitions: List[Tuple[str, Tuple[str, ...]]] = [
        ("read", ()),
        ("plan", ()),
        ("edit", ("NON_PROTECTED_BRANCH", "PLAN_EXISTS", "NO_COMMITMENT_CONFLICT")),
        ("commit", ("NON_PROTECTED_BRANCH", "PLAN_EXISTS")),
        ("pr_merge", ("NON_PROTECTED_BRANCH", "PLAN_EXISTS", "GATE_FRESH")),
    ]

    allowed: List[str] = []
    blocked: List[Dict[str, str]] = []
    for name, reqs in transitions:
        failing = [g for g in reqs if not guards[g]["ok"]]
        if not failing:
            allowed.append(name)
        else:
            first = failing[0]
            blocked.append({
                "action": name,
                "guard": first,
                "reason": str(guards[first]["detail"]),
                "recovery": str(guards[first]["recovery"]),
            })

    return {
        "state": "isolated_ready" if "edit" in allowed else "guarded_pre_edit",
        "guards": guards,
        "allowed": allowed,
        "blocked": blocked,
        "conflicts": active_conflicts,
    }


def check_action_consistency(
    repo_root: Path,
    *,
    action: str,
    branch: str,
    head_commit: str,
    dirty_count: int,
    target_paths: Sequence[str] = (),
) -> Dict[str, Any]:
    """Unified pre-action Spec Monitor (`allow` | `block`) with explicit recovery instruction."""
    gts = evaluate_gts_state(
        repo_root,
        branch=branch,
        head_commit=head_commit,
        dirty_count=dirty_count,
        target_paths=target_paths,
    )
    blocker = next((b for b in gts["blocked"] if b["action"] == action), None)
    return {
        "format": "ainish-coder/context-check/v1",
        "action": action,
        "verdict": "block" if blocker else "allow",
        "blocker": blocker,
        "gts": gts,
        "note": (
            "Guard compliance is necessary for safety, NOT sufficient for task correctness "
            "(verify behavior with owning tests and read-back)."
        ),
    }


def render_invariants_lines(gts: Dict[str, Any]) -> List[str]:
    """Compact GTS + conflict summary lines for inclusion inside `## scaffold`."""
    lines: List[str] = []
    allowed_s = ", ".join(gts.get("allowed") or [])
    blocked_list = gts.get("blocked") or []
    if allowed_s:
        lines.append(f"- gts_allowed: `{allowed_s}`")
    if blocked_list:
        top = blocked_list[0]
        blocked_names = ", ".join(b["action"] for b in blocked_list)
        lines.append(f"- gts_blocked: `{blocked_names}` (guard `{top['guard']}`: {top['reason']})")
        if top.get("recovery"):
            lines.append(f"- gts_recovery: `{top['recovery']}`")
    conflicts = gts.get("conflicts") or []
    if conflicts:
        c = conflicts[0]
        lines.append(
            f"- conflict_alert: `{c['kind']}` on `{c['path']}` via `{c['source']}` -> {c['recovery']}"
        )
    return lines
