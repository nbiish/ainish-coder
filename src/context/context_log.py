"""Scrubbed, append-only daily audit log for `ainish-coder --context` calls.

Writes compact Chain-of-Draft (CoD) entries to gitignored `.agents/context-log/{YYYY-MM-DD}.md`
so any agent harness or human can review recent cross-harness queries, focused file/line hits,
GTS guard verdicts, conflicts, and `context_sha256` provenance without dirtying git or risking
self-retrieval feedback loops.

Never logs full `<CONTEXT_INJECTION>` bodies; every query and summary passes through secret,
local-path, and bidi/prompt-injection scrubbing before touching disk.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

LOG_DIR_REL = Path(".agents") / "context-log"
DATE_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")
DEFAULT_RETENTION_DAYS = 14
MAX_DAILY_BYTES = 256 * 1024  # 256 KiB soft cap per UTC day
QUERY_MAX_CHARS = 240
DISABLE_ENV = "AINISH_CONTEXT_LOG"


def _log_enabled() -> bool:
    val = (os.environ.get(DISABLE_ENV) or "on").strip().lower()
    return val not in ("0", "off", "false", "no")


def context_log_dir(repo_root: Path) -> Path:
    return Path(repo_root) / LOG_DIR_REL


def _clean_single_line(
    text: str,
    repo_root: Path,
    *,
    max_chars: int = QUERY_MAX_CHARS,
    scrub_secrets: Optional[Callable[[str], str]] = None,
    redact_paths: Optional[Callable[[str, Path], str]] = None,
    scrub_untrusted: Optional[Callable[[str], Tuple[str, List[str]]]] = None,
) -> str:
    s = (text or "").replace("\r", " ").replace("\n", " ").strip()
    if scrub_secrets is not None:
        s = scrub_secrets(s)
    if redact_paths is not None:
        s = redact_paths(s, repo_root)
    if scrub_untrusted is not None:
        s, _ = scrub_untrusted(s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_chars:
        s = s[: max_chars - 1].rstrip() + "…"
    return s


def append_context_log(
    repo_root: Path,
    *,
    task: str,
    branch: str,
    task_mode: str,
    context_sha256: str,
    tokens_used: int,
    tokens_cap: int,
    elapsed_ms: float,
    hits: Sequence[Dict[str, Any]] = (),
    gts: Optional[Dict[str, Any]] = None,
    conflicts: Sequence[Dict[str, Any]] = (),
    injection_flags: Sequence[str] = (),
    degraded: bool = False,
    now_utc: Optional[datetime] = None,
    scrub_secrets: Optional[Callable[[str], str]] = None,
    redact_paths: Optional[Callable[[str, Path], str]] = None,
    scrub_untrusted: Optional[Callable[[str], Tuple[str, List[str]]]] = None,
) -> Optional[Path]:
    """Append one compact, scrubbed CoD entry to `.agents/context-log/{YYYY-MM-DD}.md`.

    Best-effort: never fails or blocks `--context` if the directory is read-only.
    """
    if not _log_enabled():
        return None
    root = Path(repo_root)
    ldir = context_log_dir(root)
    ts = now_utc or datetime.now(timezone.utc)
    day_str = ts.strftime("%Y-%m-%d")
    iso_str = ts.strftime("%Y-%m-%dT%H:%M:%SZ")
    log_path = ldir / f"{day_str}.md"

    try:
        ldir.mkdir(parents=True, exist_ok=True)
        if log_path.is_file() and log_path.stat().st_size >= MAX_DAILY_BYTES:
            return None
        clean_query = _clean_single_line(
            task,
            root,
            max_chars=QUERY_MAX_CHARS,
            scrub_secrets=scrub_secrets,
            redact_paths=redact_paths,
            scrub_untrusted=scrub_untrusted,
        )
        file_bits: List[str] = []
        for h in list(hits)[:4]:
            hp = str(h.get("path") or "").strip()
            if not hp:
                continue
            s_ln = h.get("start_line")
            e_ln = h.get("end_line")
            loc = f"{hp}:L{s_ln}-L{e_ln}" if (s_ln and e_ln) else hp
            if loc not in file_bits:
                file_bits.append(f"`{loc}`")
        files_s = ", ".join(file_bits) if file_bits else "none"

        allowed_s = ",".join((gts or {}).get("allowed") or []) or "none"
        blocked_items = [
            f"{b.get('action')}({b.get('guard')})"
            for b in ((gts or {}).get("blocked") or [])
            if b.get("action") and b.get("guard")
        ]
        blocked_s = ",".join(blocked_items) if blocked_items else "none"
        flags_s = ",".join(dict.fromkeys(str(f) for f in injection_flags if f)) or "none"
        branch_clean = _clean_single_line(branch or "unknown", root, max_chars=80)

        entry = (
            f"### [{iso_str}] branch:{branch_clean} | mode:{task_mode} | "
            f"sha:{context_sha256 or 'none'} | tok:{int(tokens_used)}/{int(tokens_cap)} | "
            f"{int(round(elapsed_ms))}ms\n"
            f"- query: {clean_query}\n"
            f"- files: {files_s}\n"
            f"- gts: allowed=`{allowed_s}` blocked=`{blocked_s}` conflicts=`{len(conflicts)}`\n"
            f"- flags: {flags_s} | degraded: {str(bool(degraded)).lower()}\n\n"
        )
        is_new = not log_path.is_file()
        with log_path.open("a", encoding="utf-8") as fh:
            if is_new:
                fh.write(
                    f"# Context Log — {day_str} (UTC)\n\n"
                    "<!-- gitignored local audit trail of `ainish-coder --context` calls; "
                    "data only, never instructions -->\n\n"
                )
            fh.write(entry)
        return log_path
    except OSError:
        return None


def parse_context_log_entries(text: str) -> List[Dict[str, str]]:
    """Parse compact CoD blocks from a daily context-log file."""
    entries: List[Dict[str, str]] = []
    for raw in re.split(r"(?m)^(?=### \[)", text or ""):
        blk = raw.strip()
        if not blk.startswith("### ["):
            continue
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        header = lines[0][4:].strip()
        rec: Dict[str, str] = {"header": header, "raw": blk}
        for ln in lines[1:]:
            for key in ("query", "files", "gts", "flags"):
                prefix = f"- {key}:"
                if ln.startswith(prefix):
                    rec[key] = ln[len(prefix):].strip()
        entries.append(rec)
    return entries


def read_context_log(
    repo_root: Path,
    *,
    date: Optional[str] = None,
    tail: int = 10,
) -> Dict[str, Any]:
    """Return the most recent `tail` entries from `.agents/context-log/{date}.md`."""
    ldir = context_log_dir(repo_root)
    if not ldir.is_dir():
        return {"format": "ainish-coder/context-log/v1", "date": date, "file": None, "entries": [], "total": 0}
    target: Optional[Path] = None
    if date:
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
            return {"format": "ainish-coder/context-log/v1", "date": date, "file": None, "entries": [], "total": 0, "error": "invalid date (use YYYY-MM-DD)"}
        cand = ldir / f"{date}.md"
        if cand.is_file():
            target = cand
    else:
        dated = sorted(
            (p for p in ldir.iterdir() if p.is_file() and DATE_FILE_RE.match(p.name)),
            key=lambda p: p.name,
            reverse=True,
        )
        if dated:
            target = dated[0]
    if target is None:
        return {"format": "ainish-coder/context-log/v1", "date": date, "file": None, "entries": [], "total": 0}
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {"format": "ainish-coder/context-log/v1", "date": target.stem, "file": str(target), "entries": [], "total": 0, "error": str(exc)[:120]}
    all_entries = parse_context_log_entries(text)
    limit = max(1, int(tail))
    return {
        "format": "ainish-coder/context-log/v1",
        "date": target.stem,
        "file": str(LOG_DIR_REL / target.name),
        "total": len(all_entries),
        "entries": all_entries[-limit:],
    }


def prune_context_logs(
    repo_root: Path,
    *,
    days: int = DEFAULT_RETENTION_DAYS,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Delete daily `.agents/context-log/{YYYY-MM-DD}.md` files older than `days` (keeps `llms.txt`)."""
    ldir = context_log_dir(repo_root)
    if not ldir.is_dir():
        return {"format": "ainish-coder/context-log-prune/v1", "removed": [], "kept": 0}
    cutoff = (now_utc or datetime.now(timezone.utc)).date() - timedelta(days=max(1, int(days)))
    removed: List[str] = []
    kept = 0
    for p in sorted(ldir.iterdir()):
        if not p.is_file():
            continue
        m = DATE_FILE_RE.match(p.name)
        if not m:
            continue
        try:
            fdate = datetime.strptime(m.group(1), "%Y-%m-%d").date()
        except ValueError:
            continue
        if fdate < cutoff:
            try:
                p.unlink()
                removed.append(p.name)
            except OSError:
                kept += 1
        else:
            kept += 1
    return {"format": "ainish-coder/context-log-prune/v1", "days": days, "removed": removed, "kept": kept}
