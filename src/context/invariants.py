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

import hashlib
import json
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_DONE_STATUSES = frozenset({"done", "completed", "merged", "closed", "abandoned", "superseded", "retired"})
CANONICAL_LOCKED_FILES = ("AGENTS.md", "AGENTS.md.sha256", "AGENTS.sig", "AGENTS.threshold.sig")


def _run_git_ro(repo_root: Path, *args: str, timeout: float = 4.0) -> Tuple[int, str]:
    try:
        res = subprocess.run(
            ["git", *args],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=timeout,
        )
        return res.returncode, res.stdout.strip()
    except Exception:
        return 1, ""


def resolve_canonical_repo_root(repo_root: Path) -> Path:
    """Resolve the shared main repository root even when called inside a linked worktree."""
    root = Path(repo_root).resolve()
    rc, common = _run_git_ro(root, "rev-parse", "--git-common-dir")
    if rc == 0 and common:
        cpath = Path(common)
        if not cpath.is_absolute():
            cpath = (root / cpath).resolve()
        else:
            cpath = cpath.resolve()
        if cpath.name == ".git":
            return cpath.parent
    return root


def managed_worktree_base(repo_root: Path) -> Path:
    """Canonical external worktree container (Option A — zero parent-dir sprawl, zero nested discovery)."""
    canonical = resolve_canonical_repo_root(repo_root)
    h8 = hashlib.sha256(str(canonical).encode("utf-8")).hexdigest()[:8]
    if os.name == "nt":
        state_root = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    else:
        state_root = Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state"))
    return state_root / "ainish-coder" / "worktrees" / f"{canonical.name}-{h8}"


def managed_worktree_recovery_cmd(repo_root: Path, slug: str = "<slug>") -> str:
    """Portable shell recovery command targeting the managed external state directory (never `../` or nested)."""
    canonical = resolve_canonical_repo_root(repo_root)
    h8 = hashlib.sha256(str(canonical).encode("utf-8")).hexdigest()[:8]
    repo_bucket = f"{canonical.name}-{h8}"
    if os.name == "nt":
        return (
            f'git fetch origin main && git worktree add -b feat/{slug} '
            f'"%LOCALAPPDATA%\\ainish-coder\\worktrees\\{repo_bucket}\\{slug}" origin/main'
        )
    return (
        f'git fetch origin main && git worktree add -b feat/{slug} '
        f'"${{XDG_STATE_HOME:-$HOME/.local/state}}/ainish-coder/worktrees/{repo_bucket}/{slug}" origin/main'
    )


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


def _extract_frontmatter_parallel(text: str) -> Tuple[bool, str]:
    """Return `(parallel_enabled, reason)` from plan frontmatter."""
    enabled = False
    reason = ""
    for raw in text.splitlines()[:45]:
        s = raw.strip()
        low = s.lower()
        if low.startswith(("parallel:", "- parallel:")):
            val = s.split(":", 1)[1].strip().strip("`'\"").lower()
            enabled = val in ("true", "yes", "1")
        elif low.startswith(("parallel_reason:", "- parallel_reason:")):
            reason = s.split(":", 1)[1].strip().strip("`'\"")
    return enabled, reason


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


def _plan_has_parallel_opt_in(repo_root: Path, branch: str) -> Tuple[bool, str]:
    plans_dir = repo_root / ".agents" / "plans"
    if not plans_dir.is_dir() or not branch or branch in ("main", "master", "(detached)"):
        return False, ""
    for p in sorted(plans_dir.glob("*.md"), reverse=True):
        if p.name == "llms.txt" or p.name.startswith(("consolidates.", "DIGEST-")):
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        status, p_branch, _ = _extract_frontmatter_status_branch(text)
        if p_branch == branch and status not in _DONE_STATUSES:
            return _extract_frontmatter_parallel(text)
    return False, ""


def _resolve_base_sha(repo_root: Path, base_ref: str = "origin/main") -> Tuple[str, str]:
    for cand in (base_ref, "origin/main", "main", "origin/master", "master"):
        if not cand:
            continue
        rc, sha = _run_git_ro(repo_root, "rev-parse", "--verify", cand)
        if rc == 0 and sha:
            return cand, sha
    return "", ""


def find_stale_merged_records(
    repo_root: Path,
    *,
    current_branch: str = "",
    base_ref: str = "origin/main",
) -> List[Dict[str, str]]:
    """Find `.agents/{tasks,plans}/*.md` still marked open/implementing after their branch merged into main.

    Deliberately excludes `current_branch` so pre-merge work never triggers premature `status: done` lies.
    """
    root = Path(repo_root).resolve()
    base_name, base_sha = _resolve_base_sha(root, base_ref)
    if not base_sha:
        return []

    stale: List[Dict[str, str]] = []
    for folder in ("plans", "tasks"):
        d = root / ".agents" / folder
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.md"), reverse=True):
            if p.name == "llms.txt" or p.name.startswith(("consolidates.", "DIGEST-")):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            status, p_branch, _ = _extract_frontmatter_status_branch(text)
            if not status or status in _DONE_STATUSES:
                continue
            if not p_branch or p_branch in ("main", "master", "(detached)", current_branch):
                continue

            merged_sha = ""
            rc_ref, branch_sha = _run_git_ro(root, "rev-parse", "--verify", f"refs/heads/{p_branch}")
            if rc_ref == 0 and branch_sha:
                if branch_sha != base_sha:
                    rc_anc, _ = _run_git_ro(root, "merge-base", "--is-ancestor", branch_sha, base_sha)
                    if rc_anc == 0:
                        merged_sha = branch_sha[:9]
            else:
                # Branch already deleted locally; check merge commit subject on base_name.
                rc_log, hit = _run_git_ro(
                    root,
                    "log",
                    "-n",
                    "1",
                    "--format=%h",
                    f"--grep=/{p_branch}",
                    "--fixed-strings",
                    base_name,
                )
                if rc_log == 0 and hit:
                    merged_sha = hit.splitlines()[0].strip()

            if merged_sha:
                stale.append({
                    "source": f".agents/{folder}/{p.name}",
                    "branch": p_branch,
                    "status": status,
                    "merge_commit": merged_sha,
                })
    return stale


def inspect_worktree_hygiene(
    repo_root: Path,
    *,
    current_worktree: Optional[Path] = None,
    current_branch: str = "",
    base_ref: str = "origin/main",
) -> Dict[str, Any]:
    """Deterministically inspect sibling worktrees, merged branches, containment, and stale merged records."""
    root = Path(repo_root).resolve()
    cur_res = Path(current_worktree).resolve() if current_worktree else root
    canonical = resolve_canonical_repo_root(root)
    managed_base = managed_worktree_base(canonical).resolve()

    out: Dict[str, Any] = {
        "is_git": False,
        "canonical_root": str(canonical),
        "managed_base": str(managed_base),
        "current_contained": True,
        "current_location_note": "",
        "merged_worktrees": [],
        "prunable_worktrees": [],
        "other_active_worktrees": [],
        "merged_branches": [],
        "stale_merged_records": [],
        "has_parallel_opt_in": False,
        "parallel_reason": "",
    }

    rc_wt, porcelain = _run_git_ro(root, "worktree", "list", "--porcelain")
    if rc_wt != 0 or not porcelain:
        return out
    out["is_git"] = True

    base_name, base_sha = _resolve_base_sha(root, base_ref)
    merged_set: set = set()
    if base_name:
        rc_m, raw_m = _run_git_ro(root, "branch", "--merged", base_name)
        if rc_m == 0:
            for ln in raw_m.splitlines():
                b = ln.lstrip("*+ ").strip()
                if b:
                    merged_set.add(b)

    # Check whether the current linked worktree sits in the managed external state dir.
    if cur_res != canonical:
        try:
            cur_res.relative_to(managed_base)
            out["current_contained"] = True
        except ValueError:
            out["current_contained"] = False
            if ".worktrees" in cur_res.parts:
                out["current_location_note"] = (
                    f"nested worktree `{cur_res}` inside repo risks third-party `**/.agents/skills` auto-discovery; "
                    f"use `{managed_base}/<slug>`"
                )
            else:
                out["current_location_note"] = (
                    f"worktree `{cur_res}` sits outside managed container `{managed_base}`"
                )

    wt_path = ""
    wt_branch = ""
    wt_sha = ""
    wt_bare = False
    wt_prunable = False
    checked_out_branches: set = set()

    def _flush() -> None:
        if not wt_path or wt_bare:
            return
        if wt_branch:
            checked_out_branches.add(wt_branch)
        try:
            p_res = Path(wt_path).resolve()
        except OSError:
            p_res = Path(wt_path)
        if p_res == canonical or p_res == cur_res:
            return
        if wt_branch in ("main", "master"):
            return
        label = wt_branch or p_res.name
        if wt_prunable or not p_res.exists():
            out["prunable_worktrees"].append({"path": str(p_res), "branch": label})
            return
        rc_st, st_out = _run_git_ro(p_res, "status", "--porcelain")
        clean = (rc_st == 0 and not st_out)
        is_merged = bool(
            wt_branch
            and wt_branch in merged_set
            and base_sha
            and wt_sha
            and wt_sha != base_sha
            and clean
        )
        if is_merged:
            out["merged_worktrees"].append({"path": str(p_res), "branch": wt_branch, "sha": wt_sha[:9]})
        else:
            out["other_active_worktrees"].append({
                "path": str(p_res),
                "branch": label,
                "dirty": not clean,
            })

    for ln in porcelain.splitlines() + [""]:
        s = ln.strip()
        if not s:
            _flush()
            wt_path, wt_branch, wt_sha, wt_bare, wt_prunable = "", "", "", False, False
        elif s.startswith("worktree "):
            wt_path = s[len("worktree "):].strip()
        elif s.startswith("HEAD "):
            wt_sha = s[len("HEAD "):].strip()
        elif s.startswith("branch refs/heads/"):
            wt_branch = s[len("branch refs/heads/"):].strip()
        elif s == "bare":
            wt_bare = True
        elif s.startswith("prunable"):
            wt_prunable = True

    out["merged_branches"] = sorted(
        b for b in merged_set
        if b not in ("main", "master", current_branch) and b not in checked_out_branches
    )
    out["stale_merged_records"] = find_stale_merged_records(
        root, current_branch=current_branch, base_ref=base_ref
    )
    par_ok, par_reason = _plan_has_parallel_opt_in(root, current_branch)
    out["has_parallel_opt_in"] = par_ok
    out["parallel_reason"] = par_reason
    return out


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
    worktree_hygiene: Optional[Dict[str, Any]] = None,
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

    hyg = worktree_hygiene or {}
    merged_wts = hyg.get("merged_worktrees") or []
    prunable_wts = hyg.get("prunable_worktrees") or []
    other_active_wts = hyg.get("other_active_worktrees") or []
    stale_merged_recs = hyg.get("stale_merged_records") or []
    has_parallel_opt_in = bool(hyg.get("has_parallel_opt_in"))

    hygiene_problems: List[str] = []
    if merged_wts:
        hygiene_problems.append(f"{len(merged_wts)} merged worktree(s) unswept")
    if prunable_wts:
        hygiene_problems.append(f"{len(prunable_wts)} prunable worktree(s)")
    if other_active_wts and not has_parallel_opt_in:
        hygiene_problems.append(
            f"{len(other_active_wts)} other active worktree(s) without `parallel: true` opt-in"
        )
    hygiene_ok = len(hygiene_problems) == 0
    stale_records_ok = len(stale_merged_recs) == 0

    guards: Dict[str, Dict[str, Any]] = {
        "NON_PROTECTED_BRANCH": {
            "ok": not on_protected,
            "detail": f"on `{branch}`" if on_protected else f"branch `{branch}` isolated",
            "recovery": managed_worktree_recovery_cmd(repo_root),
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
        "WORKTREE_HYGIENE": {
            "ok": hygiene_ok,
            "detail": "single-lane worktree hygiene clean" if hygiene_ok else "; ".join(hygiene_problems),
            "recovery": (
                "ainish-context cleanup --sweep"
                if (merged_wts or prunable_wts)
                else "finish/merge active worktree before opening a parallel lane, or add `parallel: true` + `parallel_reason:` to plan frontmatter"
            ),
        },
        "NO_STALE_MERGED_RECORDS": {
            "ok": stale_records_ok,
            "detail": (
                "no unclosed merged-branch records"
                if stale_records_ok
                else f"{len(stale_merged_recs)} merged-branch record(s) still open: {stale_merged_recs[0]['source']} (`{stale_merged_recs[0]['branch']}`)"
            ),
            "recovery": (
                f"mark `{stale_merged_recs[0]['source']}` `status: done` (merged `{stale_merged_recs[0]['merge_commit']}`) before starting Step N+1"
                if stale_merged_recs
                else ""
            ),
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
        ("pr_merge", ("NON_PROTECTED_BRANCH", "PLAN_EXISTS", "WORKTREE_HYGIENE", "NO_STALE_MERGED_RECORDS", "GATE_FRESH")),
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
