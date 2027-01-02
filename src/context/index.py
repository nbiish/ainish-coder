"""Pure-stdlib incremental SQLite FTS5 (BM25) + AST/regex symbol & `.agents/` index.

Designed to keep `ainish-coder --context` fast (< 150ms), deterministic, offline-safe, and
repo-agnostic across arbitrary consumer repositories and multi-year `.agents/` histories.

Key properties:
  - Zero third-party dependencies (stdlib `sqlite3` + `ast` + `re`).
  - Automatic transparent fallback to pure-Python BM25 if FTS5 is absent on a host Python build.
  - Incremental updates keyed on `(mtime_ns, size)` so unchanged files are never re-parsed.
  - Strict read-only mode (`read_only=True`): opens an existing index read-only (`mode=ro`) or
    builds an in-memory index with zero filesystem mutations.
  - Full chunk indexing of `consolidates.*.md` (eliminating the 1,400-char black hole),
    post-`</PROTOCOL>` federation & comms parsing, `*.live.*` & `context-log` exclusion,
    3-tier Hot/Warm/Cold partitioning, and repo-wide symbol + caller + test ownership graphs.
"""
from __future__ import annotations

import ast
import hashlib
import math
import os
import re
import sqlite3
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import evergreen


def _norm_rel(path: str) -> str:
    s = (path or "").replace("\\", "/").strip()
    while s.startswith("./"):
        s = s[2:]
    return s


INDEX_SCHEMA_VERSION = "2"
INDEX_FILENAME = "context-index.db"
HOT_ORIGINALS_PER_FOLDER = 3
HOT_FEDERATION_DAYS = 3
MAX_CODE_FILE_BYTES = 1024 * 1024
MAX_DOC_FILE_BYTES = 1024 * 1024
DIGEST_CHUNK_CHARS = 1100
CODE_CHUNK_CHARS = 1400

COORD_FOLDERS = ("memories", "comms", "tasks", "plans", "suggestions")

_SKIP_PARTS = frozenset({
    ".git",
    ".worktrees",
    "node_modules",
    "target",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    "build",
    ".next",
    ".turbo",
    ".scrolls",
    ".scrolls-ceremony",
    ".scrolls-prayer",
    "seven-fires-prophecy-prompt-research",
})

_BINARY_EXTS = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg",
    ".pdf", ".zip", ".tar", ".gz", ".bz2", ".xz", ".7z",
    ".exe", ".dll", ".so", ".dylib", ".bin", ".wasm", ".lock",
    ".pyc", ".pyo", ".o", ".a", ".class", ".jar", ".db", ".sqlite",
    ".bundle", ".pack", ".idx",
})

_CODE_EXTS = frozenset({
    ".py", ".sh", ".bash", ".zsh",
    ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".rs", ".go", ".rb", ".java", ".kt",
    ".c", ".h", ".cpp", ".hpp", ".cc",
    ".ps1", ".cmd", ".bat",
})

_DOC_EXTS = frozenset({".md", ".txt"})

_DATE_HOUR_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:-(\d{2})(?=-|\.|$))?")
_FED_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})\.md$")
_WIKILINK_RE = re.compile(r"\[\[([^\]\|#]+)(?:#[^\]\|]+)?(?:\|[^\]]+)?\]\]")
_MDLINK_RE = re.compile(r"\(([^)\s]+\.(?:md|txt))\)")
_NAV_HEADINGS = frozenset({"related", "backlinks", "see also", "links", "source index"})

_COLD_SECTIONS = frozenset({
    "accomplished",
    "archived",
    "archived / stale",
    "stale / archived",
    "source index",
    "completed",
})

_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "are", "was", "were", "been",
    "have", "has", "had", "not", "but", "you", "your", "our", "its", "can", "will", "would",
    "should", "could", "all", "any", "how", "what", "when", "which", "who", "why", "use",
    "used", "using", "one", "two", "also", "than", "then", "them", "they", "there", "here",
    "more", "most", "some", "such", "only", "just", "like", "make", "made", "get", "does",
    "did", "done", "doing", "require", "requires", "required", "before", "after", "need",
    "needs", "needed", "want", "wants", "must", "may", "might", "shall", "say", "says",
    "about", "over", "under", "between", "where", "while", "during", "because", "since",
    "each", "other", "another", "same", "different", "new", "old", "first", "last", "next",
    "per", "via", "etc", "way", "ways", "file", "files", "code", "repo", "fix", "add",
    "update", "check", "run", "explain", "verify", "review", "implement", "build", "create",
})

_DEFAULT_KIND_WEIGHTS: Dict[str, float] = {
    "contract": 1.35,
    "wiki": 1.25,
    "code": 1.20,
    "pseudoskill": 1.18,
    "map": 1.10,
    "memories": 1.05,
    "plans": 1.00,
    "suggestions": 0.98,
    "jobs": 0.95,
    "templates": 0.95,
    "federation": 0.92,
    "tasks": 0.92,
    "harness": 0.90,
    "comms": 0.88,
    "test": 0.85,
    "research": 0.42,
}

_FTS5_AVAILABLE: Optional[bool] = None


def has_fts5_support() -> bool:
    """Return True if this Python's `sqlite3` module was compiled with FTS5."""
    global _FTS5_AVAILABLE
    if _FTS5_AVAILABLE is not None:
        return _FTS5_AVAILABLE
    try:
        conn = sqlite3.connect(":memory:")
        try:
            conn.execute("CREATE VIRTUAL TABLE _fts5_probe USING fts5(x)")
            _FTS5_AVAILABLE = True
        finally:
            conn.close()
    except sqlite3.Error:
        _FTS5_AVAILABLE = False
    return _FTS5_AVAILABLE


def _is_skipped_path(rel_parts: Sequence[str], suffix: str, name: str) -> bool:
    if any(part in _SKIP_PARTS for part in rel_parts):
        return True
    if suffix.lower() in _BINARY_EXTS:
        return True
    if name.lower().endswith(".darwin-arm64"):
        return True
    return False


def is_test_path(rel_posix: str) -> bool:
    """Repo-agnostic test file predicate across Python, JS/TS, Shell, Rust, Go, Ruby, Java."""
    low = rel_posix.lower()
    name = Path(low).name
    return (
        "/tests/" in low
        or "/test/" in low
        or "/__tests__/" in low
        or low.startswith(("tests/", "test/", "__tests__/"))
        or name.startswith(("test_", "test-"))
        or ".test." in name
        or ".spec." in name
        or "_test." in name
        or name.endswith(("_test.go", "_test.py", "_test.rs", "_spec.rb"))
    )


def date_sort_key(name: str) -> int:
    """Return integer `YYYYMMDDHH` from filename prefix, or 0 if undated."""
    m = _DATE_HOUR_RE.match(name or "")
    if not m:
        return 0
    y, mo, d, h = m.groups()
    return int(y) * 1_000_000 + int(mo) * 10_000 + int(d) * 100 + (int(h) if h is not None else 0)


def strip_protocol(text: str) -> Tuple[str, int]:
    """Strip `<PROTOCOL>...</PROTOCOL>` header, returning `(remainder, 1-based start_line)`."""
    marker = "</PROTOCOL>"
    idx = (text or "").find(marker)
    if idx < 0:
        return text or "", 1
    after = idx + len(marker)
    prefix = text[:after]
    start_line = prefix.count("\n") + 1
    rest = text[after:]
    while rest.startswith("\n"):
        rest = rest[1:]
        start_line += 1
    return rest, start_line


def strip_frontmatter(text: str) -> Tuple[Dict[str, str], str, int]:
    """Parse leading `---` YAML frontmatter; return `(meta, body, 1-based body_start_line)`."""
    lines = (text or "").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text or "", 1
    meta: Dict[str, str] = {}
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
        ln = lines[i]
        if ":" in ln and not ln.startswith((" ", "\t", "-")):
            k, v = ln.split(":", 1)
            meta[k.strip().lower()] = v.strip().strip("\"'")
    if end_idx is None:
        return {}, text or "", 1
    body_lines = lines[end_idx + 1 :]
    return meta, "\n".join(body_lines), end_idx + 2


def _strip_code_spans(text: str) -> str:
    without_fences = re.sub(r"(?ms)^```.*?^```", "", text or "")
    return re.sub(r"`[^`\n]*`", "", without_fences)


def _extract_doc_links(text: str) -> List[str]:
    targets: List[str] = []
    scannable = _strip_code_spans(text)
    for raw in _WIKILINK_RE.findall(scannable):
        stem = raw.strip().replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        if stem.lower().endswith((".md", ".txt")):
            stem = stem.rsplit(".", 1)[0]
        if stem:
            targets.append(stem)
    for raw in _MDLINK_RE.findall(scannable):
        cleaned = _norm_rel(raw)
        if cleaned and not cleaned.startswith(("http://", "https://")):
            targets.append(cleaned)
    return list(dict.fromkeys(targets))


def query_tokens(text: str) -> List[str]:
    """Extract normalized search tokens (preserving compound identifiers AND sub-parts)."""
    raw = re.findall(r"[A-Za-z_][A-Za-z0-9_.\-]{1,}", (text or "").lower())
    out: List[str] = []
    seen: Set[str] = set()
    for tok in raw:
        clean = tok.strip(".-_")
        if len(clean) >= 2 and clean not in _STOPWORDS and clean not in seen:
            seen.add(clean)
            out.append(clean)
        if any(ch in clean for ch in ("_", "-", ".")):
            for sub in re.split(r"[_\-.]+", clean):
                if len(sub) >= 3 and sub not in _STOPWORDS and sub not in seen:
                    seen.add(sub)
                    out.append(sub)
    return out


def _fts_or_query(tokens: Sequence[str], *, max_terms: int = 16) -> str:
    """Build a safe FTS5 OR query string quoting every token so punctuation never raises."""
    parts: List[str] = []
    for tok in list(tokens)[:max_terms]:
        safe = tok.replace('"', "").strip()
        if len(safe) >= 2:
            parts.append(f'"{safe}"')
    return " OR ".join(parts)


def _is_digest_name(name: str) -> bool:
    return name.startswith(("consolidates.", "DIGEST-"))


def _has_shebang_script(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            head = fh.read(96)
        return head.startswith(b"#!") and b"\x00" not in head
    except OSError:
        return False


def list_repo_files(repo_root: Path) -> List[str]:
    """Return sorted repo-relative POSIX paths for all tracked + non-ignored local files + `.agents/`."""
    root = repo_root.resolve()
    rels: Set[str] = set()
    used_git = False
    if (root / ".git").exists():
        for cmd in (
            ["git", "ls-files", "-z"],
            ["git", "ls-files", "--others", "--exclude-standard", "-z"],
        ):
            try:
                res = subprocess.run(
                    cmd,
                    cwd=str(root),
                    capture_output=True,
                    stdin=subprocess.DEVNULL,
                    timeout=10,
                )
                if res.returncode == 0:
                    used_git = True
                    for raw in res.stdout.split(b"\x00"):
                        if not raw:
                            continue
                        rel = raw.decode("utf-8", errors="replace").replace("\\", "/")
                        p = root / rel
                        if p.is_file() and not _is_skipped_path(Path(rel).parts, p.suffix, p.name):
                            rels.add(rel)
            except (OSError, subprocess.SubprocessError):
                pass

    if not used_git:
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            try:
                rel = p.relative_to(root).as_posix()
            except ValueError:
                continue
            if _is_skipped_path(Path(rel).parts, p.suffix, p.name):
                continue
            rels.add(rel)

    # Always include `.agents/` files (including gitignored `.agents/federation/*.md`),
    # while explicitly excluding `.agents/rag/`, `.agents/context-log/*.md`, `.agents/audit/`,
    # `.agents/canonical/`, and `.agents/context-harness/{work,history,rejected}/`.
    agents_dir = root / ".agents"
    if agents_dir.is_dir():
        for p in agents_dir.rglob("*"):
            if not p.is_file():
                continue
            try:
                rel = p.relative_to(root).as_posix()
            except ValueError:
                continue
            parts = Path(rel).parts
            if len(parts) >= 2 and parts[1] in ("rag", "audit", "canonical", "skills"):
                continue
            if len(parts) >= 3 and parts[1] == "context-log" and p.name != "llms.txt":
                continue
            if len(parts) >= 3 and parts[1] == "context-harness" and parts[2] in ("work", "history", "rejected"):
                continue
            if ".live." in p.name or p.name.endswith(".live.txt"):
                continue
            if p.suffix.lower() in _DOC_EXTS and not _is_skipped_path(parts, p.suffix, p.name):
                rels.add(rel)

    return sorted(rels)


def _classify_corpus_files(
    repo_root: Path, rel_paths: Sequence[str]
) -> Dict[str, Tuple[str, str, int]]:
    """Map each repo-relative path to `(kind, tier, date_key)`."""
    out: Dict[str, Tuple[str, str, int]] = {}

    # Pre-compute newest 3 originals per coordination folder and newest 3 federation days.
    folder_originals: Dict[str, List[Tuple[int, str]]] = {f: [] for f in COORD_FOLDERS}
    fed_days: List[Tuple[int, str]] = []

    for rel in rel_paths:
        parts = Path(rel).parts
        name = parts[-1]
        if len(parts) == 3 and parts[0] == ".agents" and parts[1] in COORD_FOLDERS:
            if name != "llms.txt" and not _is_digest_name(name) and ".live." not in name and name.endswith((".md", ".txt")):
                folder_originals[parts[1]].append((date_sort_key(name), rel))
        elif len(parts) == 3 and parts[0] == ".agents" and parts[1] == "federation":
            if _FED_DATE_RE.match(name):
                fed_days.append((date_sort_key(name), rel))

    hot_coord: Set[str] = set()
    for folder, items in folder_originals.items():
        items.sort(key=lambda x: (x[0], x[1]), reverse=True)
        for _, rel in items[:HOT_ORIGINALS_PER_FOLDER]:
            hot_coord.add(rel)

    fed_days.sort(key=lambda x: (x[0], x[1]), reverse=True)
    hot_fed: Set[str] = {rel for _, rel in fed_days[:HOT_FEDERATION_DAYS]}

    for rel in rel_paths:
        p = repo_root / rel
        parts = Path(rel).parts
        name = parts[-1]
        suffix = p.suffix.lower()

        if rel in ("AGENTS.md", "llms.txt"):
            out[rel] = ("contract", "hot", 0)
            continue
        if name == "llms.txt":
            if len(parts) >= 2 and parts[0] == ".agents" and parts[1] == "context-log":
                out[rel] = ("map", "hot", 0)
            elif parts[0] != "skills-to-distribute":
                out[rel] = ("map", "hot", 0)
            continue

        if parts[0] == "research":
            if suffix in _DOC_EXTS:
                out[rel] = ("research", "cold", date_sort_key(name))
            continue

        if parts[0] == ".agents" and len(parts) >= 2:
            sub = parts[1]
            if sub in ("rag", "audit", "canonical", "skills"):
                continue
            if sub == "context-log":
                continue
            if ".live." in name or name.endswith(".live.txt"):
                continue
            if suffix not in _DOC_EXTS:
                continue
            if sub == "wiki":
                out[rel] = ("wiki", "hot", date_sort_key(name))
            elif sub == "templates":
                out[rel] = ("templates", "hot", 0)
            elif sub == "jobs":
                if name != "_template.md":
                    out[rel] = ("jobs", "hot", 0)
            elif sub == "context-harness" and len(parts) >= 4 and parts[2] == "skills" and name == "SKILL.md":
                out[rel] = ("pseudoskill", "hot", 0)
            elif sub == "context-harness" and len(parts) == 3 and name in ("SIM.md", "EXPERIENCE.md"):
                out[rel] = ("harness", "cold", 0)
            elif sub == "federation" and _FED_DATE_RE.match(name):
                tier = "hot" if rel in hot_fed else "cold"
                out[rel] = ("federation", tier, date_sort_key(name))
            elif sub in COORD_FOLDERS:
                if _is_digest_name(name):
                    out[rel] = (sub, "warm", date_sort_key(name))
                else:
                    tier = "hot" if rel in hot_coord else "warm"
                    out[rel] = (sub, tier, date_sort_key(name))
            continue

        # Exclude vendored distribution copies from code symbol noise unless explicitly queried.
        if parts[0] == "skills-to-distribute":
            continue

        if suffix in _CODE_EXTS or (suffix == "" and (parts[0] in ("bin", "scripts") or _has_shebang_script(p))):
            kind = "test" if is_test_path(rel) else "code"
            out[rel] = (kind, "hot", 0)

    return out


# ── Chunk extractors ────────────────────────────────────────────────────────

def _chunk_markdown_sections(
    rel: str, kind: str, tier: str, date_key: int, text: str, *, max_chars: int = 1400
) -> List[Dict[str, Any]]:
    meta, body, body_start = strip_frontmatter(text)
    status = (meta.get("status") or "active").lower()
    if status in ("resolved", "superseded", "retired", "abandoned"):
        chunk_tier = "cold"
    else:
        chunk_tier = tier

    offsets = [(m.start(), m.group(1).strip()) for m in re.finditer(r"(?m)^##\s+(.+)$", body)]
    if not offsets:
        snippet = body[:max_chars].strip()
        if not snippet:
            return []
        return [{
            "path": rel,
            "kind": kind,
            "tier": chunk_tier,
            "section": Path(rel).stem,
            "start_line": body_start,
            "end_line": body_start + snippet.count("\n"),
            "title": meta.get("title") or Path(rel).stem,
            "body": snippet,
            "date_key": date_key,
            "status": status,
        }]

    chunks: List[Dict[str, Any]] = []
    for idx, (start, title) in enumerate(offsets):
        if title.strip().lower() in _NAV_HEADINGS:
            continue
        end = offsets[idx + 1][0] if idx + 1 < len(offsets) else len(body)
        sec_text = body[start:end].strip()
        if not sec_text:
            continue
        s_line = body_start + body[:start].count("\n")
        # Split oversized sections cleanly so long architecture docs don't lose tail content.
        pos = 0
        while pos < len(sec_text):
            piece = sec_text[pos : pos + max_chars]
            if pos + max_chars < len(sec_text):
                nl = piece.rfind("\n")
                if nl > max_chars // 2:
                    piece = piece[:nl]
            piece_s = piece.strip()
            if piece_s:
                line_off = sec_text[:pos].count("\n")
                chunks.append({
                    "path": rel,
                    "kind": kind,
                    "tier": chunk_tier,
                    "section": title,
                    "start_line": s_line + line_off,
                    "end_line": s_line + line_off + piece_s.count("\n"),
                    "title": title,
                    "body": piece_s,
                    "date_key": date_key,
                    "status": status,
                })
            step = max(1, len(piece))
            pos += step
    return chunks


def _chunk_digest_file(
    rel: str,
    kind: str,
    date_key: int,
    text: str,
    live_paths: Optional[Set[str]] = None,
    live_symbols: Optional[Set[str]] = None,
    code_symbol_probe: Optional[Callable[[str], bool]] = None,
) -> List[Dict[str, Any]]:
    """Split `consolidates.*.md` / `DIGEST-*.md` per section & bullet group with tiering."""
    _meta, body, body_start = strip_frontmatter(text)
    lines = body.splitlines()
    chunks: List[Dict[str, Any]] = []

    current_section = "Overview"
    active_buf: List[Tuple[int, str]] = []
    cold_buf: List[Tuple[int, str]] = []

    def _flush(buf: List[Tuple[int, str]], sec_name: str, tier: str, status: str) -> None:
        if not buf:
            return
        cur_lines: List[str] = []
        cur_start = buf[0][0]
        cur_end = buf[0][0]
        cur_len = 0
        for ln_no, ln_txt in buf:
            if cur_lines and cur_len + len(ln_txt) + 1 > DIGEST_CHUNK_CHARS:
                chunks.append({
                    "path": rel,
                    "kind": kind,
                    "tier": tier,
                    "section": sec_name,
                    "start_line": cur_start,
                    "end_line": cur_end,
                    "title": f"{Path(rel).name} :: {sec_name}",
                    "body": "\n".join(cur_lines),
                    "date_key": date_key,
                    "status": status,
                })
                cur_lines = []
                cur_start = ln_no
                cur_len = 0
            cur_lines.append(ln_txt)
            cur_end = ln_no
            cur_len += len(ln_txt) + 1
        if cur_lines:
            chunks.append({
                "path": rel,
                "kind": kind,
                "tier": tier,
                "section": sec_name,
                "start_line": cur_start,
                "end_line": cur_end,
                "title": f"{Path(rel).name} :: {sec_name}",
                "body": "\n".join(cur_lines),
                "date_key": date_key,
                "status": status,
            })

    for offset, raw in enumerate(lines):
        ln_no = body_start + offset
        s = raw.strip()
        if s.startswith("## "):
            sec_low = current_section.lower()
            base_tier = "cold" if sec_low in _COLD_SECTIONS else "warm"
            _flush(active_buf, current_section, base_tier, "archived" if base_tier == "cold" else "active")
            _flush(cold_buf, current_section, "cold", "stale")
            active_buf = []
            cold_buf = []
            current_section = s[3:].strip()
            continue
        if current_section.lower() in _NAV_HEADINGS:
            continue
        if not s.startswith(("- ", "* ")):
            continue
        if "(none recorded" in s.lower():
            continue
        s_up = s.upper()
        is_stale_or_done = (
            "[STALE-REF" in s_up
            or "[RESOLVED]" in s_up
            or re.match(r"^[-*]\s+\[[xX]\]\s+", s) is not None
        )
        if not is_stale_or_done and live_paths and current_section.lower() not in _COLD_SECTIONS:
            if evergreen.check_entry_liveness(
                s[2:].strip(),
                live_paths,
                live_symbols=live_symbols,
                code_symbol_probe=code_symbol_probe,
            )["status"] == "stale":
                is_stale_or_done = True
        if current_section.lower() in _COLD_SECTIONS or is_stale_or_done:
            cold_buf.append((ln_no, s))
        else:
            active_buf.append((ln_no, s))

    sec_low = current_section.lower()
    base_tier = "cold" if sec_low in _COLD_SECTIONS else "warm"
    _flush(active_buf, current_section, base_tier, "archived" if base_tier == "cold" else "active")
    _flush(cold_buf, current_section, "cold", "stale")
    return chunks


def _chunk_protocol_ledger(
    rel: str, kind: str, tier: str, date_key: int, text: str
) -> List[Dict[str, Any]]:
    """Strip `<PROTOCOL>...</PROTOCOL>` and chunk `### [` entries or bullet blocks."""
    body, body_start = strip_protocol(text)
    if not body.strip():
        return []
    blocks = list(re.finditer(r"(?m)^### \[", body))
    if not blocks:
        snippet = body.strip()[:CODE_CHUNK_CHARS]
        if not snippet:
            return []
        return [{
            "path": rel,
            "kind": kind,
            "tier": tier,
            "section": Path(rel).stem,
            "start_line": body_start,
            "end_line": body_start + snippet.count("\n"),
            "title": Path(rel).stem,
            "body": snippet,
            "date_key": date_key,
            "status": "active",
        }]

    chunks: List[Dict[str, Any]] = []
    # Group up to ~1100 chars of entries per chunk, newest blocks preserved (not dropped).
    cur_text: List[str] = []
    cur_start = body_start
    cur_end = body_start
    cur_len = 0
    for idx, m in enumerate(blocks):
        start = m.start()
        end = blocks[idx + 1].start() if idx + 1 < len(blocks) else len(body)
        blk = body[start:end].strip()
        if not blk:
            continue
        s_ln = body_start + body[:start].count("\n")
        e_ln = s_ln + blk.count("\n")
        if cur_text and cur_len + len(blk) + 2 > DIGEST_CHUNK_CHARS:
            chunks.append({
                "path": rel,
                "kind": kind,
                "tier": tier,
                "section": Path(rel).stem,
                "start_line": cur_start,
                "end_line": cur_end,
                "title": cur_text[0].splitlines()[0][:100],
                "body": "\n\n".join(cur_text),
                "date_key": date_key,
                "status": "active",
            })
            cur_text = []
            cur_len = 0
        if not cur_text:
            cur_start = s_ln
        cur_text.append(blk)
        cur_end = e_ln
        cur_len += len(blk) + 2

    if cur_text:
        chunks.append({
            "path": rel,
            "kind": kind,
            "tier": tier,
            "section": Path(rel).stem,
            "start_line": cur_start,
            "end_line": cur_end,
            "title": cur_text[0].splitlines()[0][:100],
            "body": "\n\n".join(cur_text),
            "date_key": date_key,
            "status": "active",
        })
    return chunks


def _chunk_coord_original(
    rel: str, kind: str, tier: str, date_key: int, text: str
) -> List[Dict[str, Any]]:
    meta, body, body_start = strip_frontmatter(text)
    status = (meta.get("status") or "").lower()
    if not status:
        m_st = re.search(r"(?im)^-\s*status:\s*([A-Za-z_-]+)", body[:600])
        if m_st:
            status = m_st.group(1).lower()
    if not status:
        status = "active"
    eff_tier = "cold" if status in ("resolved", "superseded", "retired", "abandoned") else tier
    # Split long task/plan/suggestion records at `## ` if > 1400 chars so tail facts stay indexed.
    if len(body) > CODE_CHUNK_CHARS and re.search(r"(?m)^##\s+", body):
        return _chunk_markdown_sections(rel, kind, eff_tier, date_key, text, max_chars=CODE_CHUNK_CHARS)
    snippet = body.strip()[:CODE_CHUNK_CHARS]
    if not snippet:
        return []
    title = meta.get("title") or meta.get("topic") or Path(rel).stem
    for ln in snippet.splitlines()[:5]:
        if ln.startswith("# "):
            title = ln[2:].strip()[:120]
            break
    return [{
        "path": rel,
        "kind": kind,
        "tier": eff_tier,
        "section": title,
        "start_line": body_start,
        "end_line": body_start + snippet.count("\n"),
        "title": title,
        "body": snippet,
        "date_key": date_key,
        "status": status,
    }]


# ── Code symbol & edge extractors ───────────────────────────────────────────

_SH_FN_RE = re.compile(r"^\s*(?:function\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(\)\s*\{")
_JS_FN_RE = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(([^)]*)\)"
)
_JS_CLS_RE = re.compile(r"^\s*(?:export\s+(?:default\s+)?)?class\s+([A-Za-z_$][A-Za-z0-9_$]*)")
_JS_ARROW_RE = re.compile(
    r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s+)?\(([^)]*)\)\s*=>"
)
_RS_ITEM_RE = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(fn|struct|enum|trait)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_GO_ITEM_RE = re.compile(
    r"^\s*(?:func\s+(?:\([^)]*\)\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(|type\s+([A-Za-z_][A-Za-z0-9_]*)\s+(?:struct|interface))"
)
_PY_FALLBACK_RE = re.compile(r"^\s*(?:async\s+)?(def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
_TOP_CONST_RE = re.compile(r"^([A-Z][A-Z0-9]+_[A-Z0-9_]+)\s*(?::[^=\n]+)?=")


def extract_code_symbols(rel: str, text: str) -> List[Dict[str, Any]]:
    """Extract `(name, sym_kind, line, signature)` across Python (AST), Shell, JS/TS, Rust, Go."""
    suffix = Path(rel).suffix.lower()
    symbols: List[Dict[str, Any]] = []
    seen_const: Set[str] = set()

    if suffix == ".py":
        try:
            tree = ast.parse(text, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    args = [a.arg for a in node.args.args]
                    sig = f"def {node.name}({', '.join(args[:8])})"
                    symbols.append({
                        "path": rel,
                        "name": node.name,
                        "sym_kind": "async_def" if isinstance(node, ast.AsyncFunctionDef) else "def",
                        "line": int(getattr(node, "lineno", 1)),
                        "signature": sig[:180],
                    })
                elif isinstance(node, ast.ClassDef):
                    symbols.append({
                        "path": rel,
                        "name": node.name,
                        "sym_kind": "class",
                        "line": int(getattr(node, "lineno", 1)),
                        "signature": f"class {node.name}",
                    })
            for idx, ln in enumerate(text.splitlines(), 1):
                mc = _TOP_CONST_RE.match(ln)
                if mc and mc.group(1) not in seen_const:
                    seen_const.add(mc.group(1))
                    symbols.append({
                        "path": rel,
                        "name": mc.group(1),
                        "sym_kind": "const",
                        "line": idx,
                        "signature": ln.strip()[:140],
                    })
            symbols.sort(key=lambda s: s["line"])
            return symbols
        except SyntaxError:
            pass

    for idx, line in enumerate(text.splitlines(), 1):
        if suffix == ".py":
            m = _PY_FALLBACK_RE.match(line)
            if m:
                symbols.append({"path": rel, "name": m.group(2), "sym_kind": m.group(1), "line": idx, "signature": line.strip()[:180]})
        elif suffix in (".sh", ".bash", ".zsh", ""):
            m = _SH_FN_RE.match(line)
            if m:
                symbols.append({"path": rel, "name": m.group(1), "sym_kind": "fn", "line": idx, "signature": f"{m.group(1)}()"})
        elif suffix in (".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"):
            m = _JS_FN_RE.match(line)
            if m:
                symbols.append({"path": rel, "name": m.group(1), "sym_kind": "fn", "line": idx, "signature": f"function {m.group(1)}({m.group(2)[:80]})"})
                continue
            m = _JS_CLS_RE.match(line)
            if m:
                symbols.append({"path": rel, "name": m.group(1), "sym_kind": "class", "line": idx, "signature": f"class {m.group(1)}"})
                continue
            m = _JS_ARROW_RE.match(line)
            if m:
                symbols.append({"path": rel, "name": m.group(1), "sym_kind": "fn", "line": idx, "signature": f"const {m.group(1)} = ({m.group(2)[:60]}) =>"})
        elif suffix == ".rs":
            m = _RS_ITEM_RE.match(line)
            if m:
                symbols.append({"path": rel, "name": m.group(2), "sym_kind": m.group(1), "line": idx, "signature": line.strip()[:180]})
        elif suffix == ".go":
            m = _GO_ITEM_RE.match(line)
            if m:
                nm = m.group(1) or m.group(2)
                sk = "func" if m.group(1) else "type"
                symbols.append({"path": rel, "name": nm, "sym_kind": sk, "line": idx, "signature": line.strip()[:180]})
    return symbols


def _chunk_code_file(rel: str, kind: str, text: str, symbols: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Build compact searchable chunks for a code file (header + symbol blocks)."""
    lines = text.splitlines()
    if not lines:
        return []
    chunks: List[Dict[str, Any]] = []
    # 1. File overview chunk: path + symbol outline + opening lines (catches docstrings, CLI flags, imports).
    sym_summary = ", ".join(f"{s['name']}:L{s['line']}" for s in symbols[:24])
    head_text = "\n".join(lines[:40])[:900]
    overview = (f"Symbols: {sym_summary}\n" if sym_summary else "") + head_text
    chunks.append({
        "path": rel,
        "kind": kind,
        "tier": "hot",
        "section": "overview",
        "start_line": 1,
        "end_line": min(len(lines), 40),
        "title": f"{rel} (overview)",
        "body": overview[:CODE_CHUNK_CHARS],
        "date_key": 0,
        "status": "active",
    })
    # 2. Sliding code blocks (every ~60 lines, up to 24 blocks for large scripts) so mid-file
    #    logic, CLI flags, and error strings are searchable via BM25 even without naming the file.
    step = 60
    max_blocks = 24
    for idx in range(1, min(max_blocks + 1, (len(lines) + step - 1) // step)):
        s0 = idx * step
        e0 = min(len(lines), s0 + step)
        seg = "\n".join(lines[s0:e0]).strip()
        if not seg:
            continue
        # Find nearest symbol header inside or just above this block.
        sec = f"L{s0 + 1}-L{e0}"
        for sym in symbols:
            if s0 + 1 <= sym["line"] <= e0:
                sec = sym["name"]
                break
        chunks.append({
            "path": rel,
            "kind": kind,
            "tier": "hot",
            "section": sec,
            "start_line": s0 + 1,
            "end_line": e0,
            "title": f"{rel} :: {sec}",
            "body": seg[:CODE_CHUNK_CHARS],
            "date_key": 0,
            "status": "active",
        })
    return chunks


def _extract_code_edges(
    rel: str,
    kind: str,
    text: str,
    all_code_paths: Sequence[str],
    by_name: Dict[str, List[str]],
    by_stem: Dict[str, List[str]],
) -> List[Tuple[str, str, str, str]]:
    """Extract `(src, dst, edge_kind, label)` call/import/test edges deterministically."""
    edges: List[Tuple[str, str, str, str]] = []
    seen_dst: Set[Tuple[str, str]] = set()
    suffix = Path(rel).suffix.lower()
    is_test = kind == "test"

    def _add(dst: str, ekind: str, label: str) -> None:
        if dst == rel:
            return
        key = (dst, ekind)
        if key not in seen_dst:
            seen_dst.add(key)
            edges.append((rel, dst, ekind, label[:80]))

    def _resolve_target(raw_ref: str, ekind: str) -> None:
        ref = raw_ref.strip().strip("\"'`()").replace("\\", "/")
        if not ref:
            return
        # Clean shell variable prefixes like "${SRC_DIR}/foo.sh" or "$SELF_DIR/../src/foo.py".
        ref_clean = _norm_rel(re.sub(r"\$\{?[A-Za-z_][A-Za-z0-9_]*\}?/", "", ref))
        while ref_clean.startswith("../"):
            ref_clean = ref_clean[3:]
        base = Path(ref_clean).name
        stem = Path(ref_clean).stem
        if ref_clean in all_code_paths:
            _add(ref_clean, ekind, ref_clean)
            return
        if base and base in by_name:
            for cand in by_name[base]:
                if cand.endswith(ref_clean) or len(by_name[base]) == 1:
                    _add(cand, ekind, base)
            return
        if stem and len(stem) >= 3 and stem in by_stem:
            for cand in by_stem[stem]:
                # Prefer same parent directory or unique stem match.
                if Path(cand).parent == Path(rel).parent or len(by_stem[stem]) == 1:
                    _add(cand, ekind, stem)

    # 1. Python imports (AST when valid).
    if suffix == ".py":
        ek = "tests" if is_test else "imports"
        try:
            tree = ast.parse(text, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        mod = alias.name.split(".")[-1]
                        _resolve_target(f"{mod}.py", ek)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    mod = node.module.split(".")[-1]
                    _resolve_target(f"{mod}.py", ek)
                    for alias in node.names:
                        if alias.name != "*":
                            _resolve_target(f"{alias.name}.py", ek)
        except SyntaxError:
            pass

    # 2. Shell / CLI invocations & sourcing (`source`, `.`, `bash`, `python3`, `node`, `exec`).
    if suffix in (".sh", ".bash", ".zsh", "") or is_test:
        ek = "tests" if is_test else "calls"
        for m in re.finditer(
            r"(?im)^\s*(?:exec\s+)?(?:source|\.|bash|sh|python3?|node)\s+[^\n#]*?([A-Za-z0-9_${}./\-]+\.(?:sh|py|mjs|js|ts)|(?:bin|scripts)/[A-Za-z0-9_.\-]+)",
            text,
        ):
            _resolve_target(m.group(1), ek)
        # Direct `"${AINISH_BIN_DIR}/ainish-context"` or `source "${SRC_DIR}/foo.sh"` or `./bin/foo` invocations.
        for m in re.finditer(
            r'(?m)(?:\$\{[A-Za-z_][A-Za-z0-9_]*\}/|\./)(?:bin/|src/|scripts/)?([A-Za-z0-9_.\-/]+(?:\.(?:sh|py|mjs|js|ts))?)',
            text,
        ):
            tok = m.group(1)
            base_tok = Path(tok).name
            if tok in all_code_paths or base_tok in by_name or (len(base_tok) >= 4 and base_tok in by_stem):
                _resolve_target(tok, ek)
        # Also detect tracked asset/script paths referenced directly inside deployment/orchestration scripts
        # (e.g. `scripts/opsec/opsec-gate.mjs` copied or invoked by a shell script) for 1-hop test ownership.
        if not is_test:
            for m in re.finditer(
                r"(?<![A-Za-z0-9_.-])([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+\.(?:sh|py|mjs|js|ts|tsx|rs|go))\b",
                text,
            ):
                cand_ref = _norm_rel(m.group(1))
                if cand_ref in all_code_paths:
                    _add(cand_ref, "refs", cand_ref)

    # 3. JS / TS imports & requires.
    if suffix in (".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"):
        ek = "tests" if is_test else "imports"
        for m in re.finditer(r"""(?:from|require\s*\()\s*['"]([^'"]+)['"]""", text):
            raw = m.group(1)
            if raw.startswith("."):
                _resolve_target(raw, ek)
                if not Path(raw).suffix:
                    for ext in (".ts", ".tsx", ".js", ".mjs"):
                        _resolve_target(raw + ext, ek)

    # 4. Rust `mod foo` / `use crate::foo`.
    if suffix == ".rs":
        ek = "tests" if is_test else "imports"
        for m in re.finditer(r"(?m)^\s*(?:pub\s+)?mod\s+([A-Za-z_][A-Za-z0-9_]*)\s*;", text):
            _resolve_target(f"{m.group(1)}.rs", ek)
        for m in re.finditer(r"\bcrate::([A-Za-z_][A-Za-z0-9_]*)", text):
            _resolve_target(f"{m.group(1)}.rs", ek)

    # 5. For test files: also scan body for explicit repo-relative paths and filenames of real
    #    non-test code files so integration shell/node/python tests map cleanly to every target
    #    they exercise — with zero hardcoded repository names.
    if is_test:
        body_low = text.lower()
        rel_stem = Path(rel).stem.lower()
        for prefix in ("test_", "test-"):
            if rel_stem.startswith(prefix):
                rel_stem = rel_stem[len(prefix):]
        for suf in ("_test", "-test", ".test", ".spec"):
            if rel_stem.endswith(suf):
                rel_stem = rel_stem[: -len(suf)]
        stem_variants = {rel_stem, rel_stem.replace("-", "_"), rel_stem.replace("_", "-")}

        for cand in all_code_paths:
            if cand == rel or is_test_path(cand):
                continue
            cname = Path(cand).name.lower()
            cstem = Path(cand).stem.lower()
            if cstem in stem_variants and len(cstem) >= 3:
                _add(cand, "tests", f"stem:{cstem}")
            elif cand.lower() in body_low:
                _add(cand, "tests", cand)
            elif len(cname) >= 6 and ("." in cname or Path(cand).parent.name == "bin") and cname in body_low:
                _add(cand, "tests", cname)

    return edges


# ── SQLite Index Engine ─────────────────────────────────────────────────────

class ContextIndex:
    """Incremental SQLite + FTS5 (BM25) index with transparent pure-Python BM25 fallback."""

    def __init__(self, repo_root: Path, *, read_only: bool = False, refresh: bool = True) -> None:
        self.repo_root = repo_root.resolve()
        self.db_path = self.repo_root / ".agents" / "rag" / INDEX_FILENAME
        self.read_only = read_only
        self.use_fts5 = has_fts5_support()
        self.backend = "sqlite-fts5" if self.use_fts5 else "python-bm25"
        self.conn: sqlite3.Connection
        self.incremental_updated = 0
        self.build_ms = 0.0
        self._ephemeral = False

        t0 = time.monotonic()
        self._connect_and_init(refresh=refresh)
        self.build_ms = round((time.monotonic() - t0) * 1000.0, 1)

    def close(self) -> None:
        try:
            self.conn.close()
        except sqlite3.Error:
            pass

    def __enter__(self) -> "ContextIndex":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def _connect_and_init(self, *, refresh: bool) -> None:
        if self.read_only:
            if self.db_path.is_file():
                try:
                    uri = f"file:{self.db_path.as_posix()}?mode=ro"
                    conn = sqlite3.connect(uri, uri=True)
                    conn.row_factory = sqlite3.Row
                    ver = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
                    if ver and ver["value"] == INDEX_SCHEMA_VERSION:
                        self.conn = conn
                        has_fts_tbl = conn.execute(
                            "SELECT 1 FROM sqlite_master WHERE name='chunks_fts'"
                        ).fetchone()
                        self.use_fts5 = bool(has_fts_tbl) and has_fts5_support()
                        self.backend = "sqlite-fts5" if self.use_fts5 else "python-bm25"
                        return
                    conn.close()
                except sqlite3.Error:
                    pass
            # No usable on-disk DB in read-only mode: build purely in memory (zero disk writes).
            self._ephemeral = True
            self.conn = sqlite3.connect(":memory:")
            self.conn.row_factory = sqlite3.Row
            self._create_schema()
            self.refresh()
            return

        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.db_path))
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            self.conn = conn
        except sqlite3.Error:
            self._ephemeral = True
            self.conn = sqlite3.connect(":memory:")
            self.conn.row_factory = sqlite3.Row

        needs_reset = False
        try:
            ver = self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            if not ver or ver["value"] != INDEX_SCHEMA_VERSION:
                needs_reset = True
            else:
                has_fts_tbl = self.conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='chunks_fts'"
                ).fetchone()
                if self.use_fts5 and not has_fts_tbl:
                    needs_reset = True
        except sqlite3.Error:
            needs_reset = True

        if needs_reset:
            self._reset_schema()
        if refresh:
            self.refresh()

    def _reset_schema(self) -> None:
        cur = self.conn.cursor()
        for tbl in ("chunks_fts", "symbols_fts", "chunks", "symbols", "edges", "files", "meta"):
            cur.execute(f"DROP TABLE IF EXISTS {tbl}")
        self.conn.commit()
        self._create_schema()

    def _create_schema(self) -> None:
        cur = self.conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS files (
                path TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                tier TEXT NOT NULL,
                mtime_ns INTEGER NOT NULL,
                size INTEGER NOT NULL,
                date_key INTEGER NOT NULL,
                sha16 TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT NOT NULL,
                kind TEXT NOT NULL,
                tier TEXT NOT NULL,
                section TEXT NOT NULL,
                start_line INTEGER NOT NULL,
                end_line INTEGER NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                date_key INTEGER NOT NULL,
                status TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_chunks_path ON chunks(path);
            CREATE INDEX IF NOT EXISTS idx_chunks_tier_kind ON chunks(tier, kind);
            CREATE TABLE IF NOT EXISTS symbols (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT NOT NULL,
                name TEXT NOT NULL,
                sym_kind TEXT NOT NULL,
                line INTEGER NOT NULL,
                signature TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_symbols_path ON symbols(path);
            CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
            CREATE TABLE IF NOT EXISTS edges (
                src_path TEXT NOT NULL,
                dst_path TEXT NOT NULL,
                edge_kind TEXT NOT NULL,
                label TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_edges_src ON edges(src_path);
            CREATE INDEX IF NOT EXISTS idx_edges_dst ON edges(dst_path);
            """
        )
        if self.use_fts5:
            cur.executescript(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    title,
                    body,
                    path,
                    section,
                    tokenize='porter unicode61'
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS symbols_fts USING fts5(
                    symbol_id UNINDEXED,
                    name,
                    signature,
                    path,
                    tokenize='unicode61'
                );
                """
            )
        cur.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('schema_version', ?)", (INDEX_SCHEMA_VERSION,))
        cur.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('backend', ?)", (self.backend,))
        self.conn.commit()

    def _delete_file_rows(self, path: str) -> None:
        cur = self.conn.cursor()
        if self.use_fts5:
            cur.execute("DELETE FROM chunks_fts WHERE chunk_id IN (SELECT id FROM chunks WHERE path=?)", (path,))
            cur.execute("DELETE FROM symbols_fts WHERE symbol_id IN (SELECT id FROM symbols WHERE path=?)", (path,))
        cur.execute("DELETE FROM chunks WHERE path=?", (path,))
        cur.execute("DELETE FROM symbols WHERE path=?", (path,))
        cur.execute("DELETE FROM edges WHERE src_path=?", (path,))
        cur.execute("DELETE FROM files WHERE path=?", (path,))

    def refresh(self) -> int:
        """Incrementally sync disk files into SQLite. Returns count of added/updated/deleted files."""
        rel_paths = list_repo_files(self.repo_root)
        classified = _classify_corpus_files(self.repo_root, rel_paths)

        existing: Dict[str, Tuple[str, str, int, int]] = {}
        for row in self.conn.execute("SELECT path, kind, tier, mtime_ns, size FROM files"):
            existing[row["path"]] = (row["kind"], row["tier"], int(row["mtime_ns"]), int(row["size"]))

        removed = [p for p in existing if p not in classified]
        changed: List[str] = []
        file_stats: Dict[str, Tuple[int, int]] = {}

        for rel, (kind, tier, _dk) in classified.items():
            full = self.repo_root / rel
            try:
                st = full.stat()
            except OSError:
                continue
            max_bytes = MAX_CODE_FILE_BYTES if kind in ("code", "test") else MAX_DOC_FILE_BYTES
            if st.st_size > max_bytes:
                continue
            file_stats[rel] = (int(st.st_mtime_ns), int(st.st_size))
            prev = existing.get(rel)
            if prev is None or prev != (kind, tier, int(st.st_mtime_ns), int(st.st_size)):
                changed.append(rel)

        if not removed and not changed:
            self.incremental_updated = 0
            return 0

        # Precompute lookup maps for link/import edge resolution.
        live_paths_set = set(rel_paths)
        all_code_paths = [r for r, (k, _, _) in classified.items() if k in ("code", "test")]
        by_name: Dict[str, List[str]] = {}
        by_stem: Dict[str, List[str]] = {}
        for c in all_code_paths:
            by_name.setdefault(Path(c).name, []).append(c)
            by_stem.setdefault(Path(c).stem, []).append(c)
        doc_by_stem: Dict[str, List[str]] = {}
        all_doc_paths = [r for r, (k, _, _) in classified.items() if k not in ("code", "test")]
        for d in all_doc_paths:
            doc_by_stem.setdefault(Path(d).stem, []).append(d)

        cur = self.conn.cursor()
        for rel in removed:
            self._delete_file_rows(rel)

        # Index code/test files FIRST so `symbols` and code chunks are fully populated before
        # digest files run symbol-level `[STALE-REF]` liveness checks on cold builds.
        changed.sort(key=lambda r: (0 if classified[r][0] in ("code", "test") else 1, r))
        live_symbols_cache: Optional[Set[str]] = None

        for rel in changed:
            self._delete_file_rows(rel)
            kind, tier, dkey = classified[rel]
            mtime_ns, size = file_stats[rel]
            full = self.repo_root / rel
            try:
                raw_text = full.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            sha16 = hashlib.sha256(raw_text.encode("utf-8", errors="replace")).hexdigest()[:16]
            cur.execute(
                "INSERT INTO files(path, kind, tier, mtime_ns, size, date_key, sha16) VALUES(?,?,?,?,?,?,?)",
                (rel, kind, tier, mtime_ns, size, dkey, sha16),
            )

            chunks: List[Dict[str, Any]] = []
            symbols: List[Dict[str, Any]] = []
            edges: List[Tuple[str, str, str, str]] = []

            if kind in ("code", "test"):
                symbols = extract_code_symbols(rel, raw_text)
                chunks = _chunk_code_file(rel, kind, raw_text, symbols)
                edges = _extract_code_edges(rel, kind, raw_text, all_code_paths, by_name, by_stem)
            elif kind in COORD_FOLDERS and _is_digest_name(Path(rel).name):
                if live_symbols_cache is None:
                    live_symbols_cache = self.all_live_symbols()
                chunks = _chunk_digest_file(
                    rel,
                    kind,
                    dkey,
                    raw_text,
                    live_paths=live_paths_set,
                    live_symbols=live_symbols_cache,
                    code_symbol_probe=self.symbol_exists_in_code,
                )
            elif kind in ("federation", "comms"):
                chunks = _chunk_protocol_ledger(rel, kind, tier, dkey, raw_text)
            elif kind in ("wiki", "contract", "research", "pseudoskill", "templates", "map", "jobs"):
                chunks = _chunk_markdown_sections(rel, kind, tier, dkey, raw_text)
            else:
                chunks = _chunk_coord_original(rel, kind, tier, dkey, raw_text)

            # Doc explicit link edges (`[[wikilinks]]` and `(path.md)`).
            if kind not in ("code", "test"):
                seen_doc_dst: Set[str] = set()
                for target in _extract_doc_links(raw_text):
                    dsts = [d for d in all_doc_paths if d != rel and (d == target or d.endswith("/" + target) or Path(d).name == target)]
                    if not dsts:
                        stem = target.rsplit(".", 1)[0] if target.lower().endswith((".md", ".txt")) else target
                        dsts = [d for d in doc_by_stem.get(stem, []) if d != rel]
                    for dst in dsts[:3]:
                        if dst not in seen_doc_dst:
                            seen_doc_dst.add(dst)
                            edges.append((rel, dst, "link", target[:80]))

            for ch in chunks:
                cur.execute(
                    """
                    INSERT INTO chunks(path, kind, tier, section, start_line, end_line, title, body, date_key, status)
                    VALUES(?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        ch["path"], ch["kind"], ch["tier"], ch["section"],
                        int(ch["start_line"]), int(ch["end_line"]),
                        ch["title"], ch["body"], int(ch["date_key"]), ch["status"],
                    ),
                )
                cid = cur.lastrowid
                if self.use_fts5:
                    cur.execute(
                        "INSERT INTO chunks_fts(chunk_id, title, body, path, section) VALUES(?,?,?,?,?)",
                        (cid, ch["title"], ch["body"], ch["path"], ch["section"]),
                    )

            for sym in symbols:
                cur.execute(
                    "INSERT INTO symbols(path, name, sym_kind, line, signature) VALUES(?,?,?,?,?)",
                    (sym["path"], sym["name"], sym["sym_kind"], int(sym["line"]), sym["signature"]),
                )
                sid = cur.lastrowid
                if self.use_fts5:
                    cur.execute(
                        "INSERT INTO symbols_fts(symbol_id, name, signature, path) VALUES(?,?,?,?)",
                        (sid, sym["name"], sym["signature"], sym["path"]),
                    )

            if edges:
                cur.executemany(
                    "INSERT INTO edges(src_path, dst_path, edge_kind, label) VALUES(?,?,?,?)",
                    edges,
                )

        self.conn.commit()
        self.incremental_updated = len(removed) + len(changed)
        return self.incremental_updated

    # ── Introspection ───────────────────────────────────────────────────────

    def stats(self) -> Dict[str, Any]:
        cur = self.conn.cursor()
        files_n = cur.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        chunks_n = cur.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        symbols_n = cur.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
        edges_n = cur.execute("SELECT COUNT(*) FROM edges").fetchone()[0]
        tiers = {
            r["tier"]: int(r["n"])
            for r in cur.execute("SELECT tier, COUNT(*) AS n FROM chunks GROUP BY tier")
        }
        return {
            "backend": self.backend,
            "ephemeral": self._ephemeral,
            "files": int(files_n),
            "chunks": int(chunks_n),
            "symbols": int(symbols_n),
            "edges": int(edges_n),
            "tiers": tiers,
            "incremental_updated": self.incremental_updated,
            "build_ms": self.build_ms,
        }

    def all_tracked_paths(self) -> Set[str]:
        return {r["path"] for r in self.conn.execute("SELECT path FROM files")}

    def has_tracked_path(self, rel_path: str) -> bool:
        norm = _norm_rel(rel_path)
        row = self.conn.execute("SELECT 1 FROM files WHERE path=? LIMIT 1", (norm,)).fetchone()
        return row is not None

    def has_symbol(self, name: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM symbols WHERE name=? LIMIT 1", (name,)).fetchone()
        return row is not None

    def all_live_symbols(self) -> Set[str]:
        """Return every indexed function, class, type, and top-level constant name."""
        return {str(r["name"]) for r in self.conn.execute("SELECT DISTINCT name FROM symbols")}

    def symbol_exists_in_code(self, name: str) -> bool:
        """Two-stage live-code check: `symbols` table first, then tracked code/test chunks.

        Eliminates false positives on constants, methods, JSON keys, or shell helpers still
        referenced anywhere in live code while accurately flagging deleted internal symbols.
        """
        if not name:
            return False
        if self.has_symbol(name):
            return True
        if self.use_fts5:
            safe = name.replace('"', "")
            try:
                row = self.conn.execute(
                    """
                    SELECT c.body FROM chunks_fts
                    JOIN chunks c ON c.id = chunks_fts.chunk_id
                    WHERE chunks_fts MATCH ? AND c.kind IN ('code', 'test')
                    LIMIT 12
                    """,
                    (f'"{safe}"',),
                ).fetchall()
                if any(name in str(r["body"]) for r in row):
                    return True
            except sqlite3.Error:
                pass
        row2 = self.conn.execute(
            "SELECT 1 FROM chunks WHERE kind IN ('code', 'test') AND instr(body, ?) > 0 LIMIT 1",
            (name,),
        ).fetchone()
        return row2 is not None

    def find_symbol_definitions(self, names: Sequence[str], *, limit: int = 12) -> List[Dict[str, Any]]:
        clean = [n for n in names if n]
        if not clean:
            return []
        placeholders = ",".join("?" for _ in clean)
        rows = self.conn.execute(
            f"SELECT path, name, sym_kind, line, signature FROM symbols WHERE name IN ({placeholders}) LIMIT ?",
            (*clean, int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Pure-Python BM25 Fallback ───────────────────────────────────────────

    def _python_bm25_chunks(
        self,
        tokens: Sequence[str],
        *,
        allowed_tiers: Sequence[str],
        kinds: Optional[Sequence[str]],
        limit: int,
    ) -> List[Tuple[sqlite3.Row, float]]:
        tier_ph = ",".join("?" for _ in allowed_tiers)
        params: List[Any] = list(allowed_tiers)
        sql = f"SELECT * FROM chunks WHERE tier IN ({tier_ph})"
        if kinds:
            kind_ph = ",".join("?" for _ in kinds)
            sql += f" AND kind IN ({kind_ph})"
            params.extend(kinds)
        rows = self.conn.execute(sql, params).fetchall()
        if not rows or not tokens:
            return []
        qset = list(dict.fromkeys(tokens))
        docs_tokens: List[List[str]] = []
        df: Dict[str, int] = {t: 0 for t in qset}
        total_len = 0
        for r in rows:
            blob = f"{r['title']} {r['section']} {r['path']} {r['body']}".lower()
            dtoks = re.findall(r"[a-z0-9_]+", blob)
            docs_tokens.append(dtoks)
            total_len += len(dtoks)
            dset = set(dtoks)
            for t in qset:
                if t in dset:
                    df[t] += 1
        n_docs = len(rows)
        avgdl = max(1.0, total_len / max(1, n_docs))
        k1, b = 1.5, 0.75
        scored: List[Tuple[sqlite3.Row, float]] = []
        for r, dtoks in zip(rows, docs_tokens):
            dl = len(dtoks)
            if dl == 0:
                continue
            tf_map: Dict[str, int] = {}
            for dt in dtoks:
                if dt in df:
                    tf_map[dt] = tf_map.get(dt, 0) + 1
            if not tf_map:
                continue
            score = 0.0
            for t, tf in tf_map.items():
                idf = math.log(1.0 + (n_docs - df[t] + 0.5) / (df[t] + 0.5))
                score += idf * ((tf * (k1 + 1.0)) / (tf + k1 * (1.0 - b + b * dl / avgdl)))
            if score > 0:
                scored.append((r, score))
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:limit]

    # ── Primary Search APIs ─────────────────────────────────────────────────

    def search_chunks(
        self,
        query: str,
        *,
        limit: int = 12,
        kinds: Optional[Sequence[str]] = None,
        include_cold: bool = False,
        kind_weights: Optional[Dict[str, float]] = None,
        intent_boosts: Optional[Dict[str, float]] = None,
        domain_hints: Optional[Set[str]] = None,
        recency_floor: float = 0.55,
    ) -> List[Dict[str, Any]]:
        """BM25 + kind-weighted + recency + 1-hop graph expansion over indexed chunks."""
        toks = query_tokens(query)
        if not toks:
            return []

        allowed_tiers = ("hot", "warm", "cold") if include_cold else ("hot", "warm")
        pool_limit = max(limit * 4, 48)
        raw_hits: List[Tuple[sqlite3.Row, float]] = []

        if self.use_fts5:
            fts_q = _fts_or_query(toks)
            if fts_q:
                tier_ph = ",".join("?" for _ in allowed_tiers)
                params: List[Any] = [fts_q, *allowed_tiers]
                sql = (
                    "SELECT c.*, bm25(chunks_fts, 3.0, 1.0, 2.0, 1.8) AS raw_bm25 "
                    "FROM chunks_fts "
                    "JOIN chunks c ON c.id = chunks_fts.chunk_id "
                    f"WHERE chunks_fts MATCH ? AND c.tier IN ({tier_ph})"
                )
                if kinds:
                    kind_ph = ",".join("?" for _ in kinds)
                    sql += f" AND c.kind IN ({kind_ph})"
                    params.extend(kinds)
                sql += " ORDER BY raw_bm25 LIMIT ?"
                params.append(pool_limit)
                try:
                    for r in self.conn.execute(sql, params).fetchall():
                        # SQLite bm25() is negative (more negative = better match).
                        raw_hits.append((r, max(0.05, -float(r["raw_bm25"]))))
                except sqlite3.Error:
                    raw_hits = self._python_bm25_chunks(
                        toks, allowed_tiers=allowed_tiers, kinds=kinds, limit=pool_limit
                    )
        else:
            raw_hits = self._python_bm25_chunks(
                toks, allowed_tiers=allowed_tiers, kinds=kinds, limit=pool_limit
            )

        if not raw_hits:
            return []

        weights = dict(_DEFAULT_KIND_WEIGHTS)
        if kind_weights:
            for k, v in kind_weights.items():
                try:
                    weights[k] = float(v)
                except (TypeError, ValueError):
                    pass

        q_low = (query or "").lower()
        q_set = set(toks)
        # Compute within-kind date recency across candidate rows.
        max_date_by_kind: Dict[str, int] = {}
        for r, _ in raw_hits:
            dk = int(r["date_key"] or 0)
            k = str(r["kind"])
            if dk > max_date_by_kind.get(k, 0):
                max_date_by_kind[k] = dk

        span = max(0.0, 1.0 - float(recency_floor))
        scored: Dict[int, Tuple[sqlite3.Row, float]] = {}

        for r, bm25_score in raw_hits:
            kind = str(r["kind"])
            path = str(r["path"])
            tier = str(r["tier"])
            status = str(r["status"] or "active")
            score = bm25_score * float(weights.get(kind, 1.0))

            # Tier weighting: Hot > Warm > Cold.
            if tier == "hot":
                score *= 1.15
            elif tier == "cold":
                score *= 0.55

            # Demote marketing page on engineering prompts & resolved/stale records.
            if path.endswith("06-marketing-and-positioning.md") and not any(
                w in q_low for w in ("market", "position", "pitch", "value prop")
            ):
                score *= 0.45
            if status in ("resolved", "superseded", "retired", "abandoned", "stale"):
                score *= 0.35

            if intent_boosts and kind in intent_boosts:
                score *= float(intent_boosts[kind])

            if domain_hints:
                body_low = f"{r['title']} {r['body']}".lower()
                if any(h in body_low for h in domain_hints):
                    score *= 1.25

            # Exact multi-token overlap bonus (reward chunks matching several distinct query terms).
            blob_low = f"{path} {r['title']} {r['section']} {r['body']}".lower()
            distinct_hits = sum(1 for t in q_set if t in blob_low)
            score *= (1.0 + 0.18 * min(6, distinct_hits))

            dk = int(r["date_key"] or 0)
            max_dk = max_date_by_kind.get(kind, 0)
            rec = 1.0 if (max_dk == 0 or dk == max_dk) else max(0.2, 1.0 - (max_dk - dk) / 500_000.0)
            score *= (float(recency_floor) + span * rec)

            scored[int(r["id"])] = (r, score)

        # 1-hop graph boost for linked docs/code neighbors already in candidate set.
        top_seed_paths = {
            str(r["path"]): sc
            for r, sc in sorted(scored.values(), key=lambda x: x[1], reverse=True)[:6]
        }
        if top_seed_paths:
            ph = ",".join("?" for _ in top_seed_paths)
            edge_rows = self.conn.execute(
                f"SELECT src_path, dst_path FROM edges WHERE src_path IN ({ph}) OR dst_path IN ({ph})",
                (*top_seed_paths.keys(), *top_seed_paths.keys()),
            ).fetchall()
            neighbor_boost: Dict[str, float] = {}
            for er in edge_rows:
                s_p, d_p = str(er["src_path"]), str(er["dst_path"])
                if s_p in top_seed_paths and d_p not in top_seed_paths:
                    neighbor_boost[d_p] = max(neighbor_boost.get(d_p, 0.0), top_seed_paths[s_p] * 0.25)
                elif d_p in top_seed_paths and s_p not in top_seed_paths:
                    neighbor_boost[s_p] = max(neighbor_boost.get(s_p, 0.0), top_seed_paths[d_p] * 0.25)
            if neighbor_boost:
                for cid, (r, sc) in list(scored.items()):
                    nb = neighbor_boost.get(str(r["path"]))
                    if nb:
                        scored[cid] = (r, sc + nb * 0.35)

        ranked = sorted(scored.values(), key=lambda x: (x[1], int(x[0]["date_key"] or 0)), reverse=True)
        # Keep diversity: max 2 chunks per file unless explicitly narrow.
        picked: List[Tuple[sqlite3.Row, float]] = []
        per_path: Dict[str, int] = {}
        for r, sc in ranked:
            p = str(r["path"])
            if per_path.get(p, 0) >= 2:
                continue
            per_path[p] = per_path.get(p, 0) + 1
            picked.append((r, sc))
            if len(picked) >= limit:
                break

        top_score = max((sc for _, sc in picked), default=1.0) or 1.0
        out: List[Dict[str, Any]] = []
        for r, sc in picked:
            norm = round(min(1.0, sc / top_score), 4)
            out.append({
                "id": f"{r['path']}#{r['start_line']}",
                "kind": str(r["kind"]),
                "tier": str(r["tier"]),
                "path": str(r["path"]),
                "section": str(r["section"]),
                "start_line": int(r["start_line"]),
                "end_line": int(r["end_line"]),
                "title": str(r["title"]),
                "content": str(r["body"]),
                "status": str(r["status"]),
                "score": norm,
                "decision_score": norm,
                "decision_role": "index",
                "noul_band": "yes" if norm >= 0.5 else "partial",
                "decision_utility": 2.7 if norm >= 0.5 else 1.1,
            })
        return out

    def search_symbols(
        self,
        query: str,
        *,
        limit: int = 12,
        include_tests: bool = False,
    ) -> List[Dict[str, Any]]:
        """Rank code symbol definitions matching `query` (enables file-less code discovery)."""
        toks = query_tokens(query)
        if not toks:
            return []

        rows: List[Tuple[sqlite3.Row, float]] = []
        if self.use_fts5:
            fts_q = _fts_or_query(toks)
            if fts_q:
                try:
                    for r in self.conn.execute(
                        """
                        SELECT s.*, bm25(symbols_fts, 4.0, 2.0, 1.5) AS raw_bm25
                        FROM symbols_fts
                        JOIN symbols s ON s.id = symbols_fts.symbol_id
                        WHERE symbols_fts MATCH ?
                        ORDER BY raw_bm25
                        LIMIT ?
                        """,
                        (fts_q, max(limit * 4, 40)),
                    ).fetchall():
                        rows.append((r, max(0.05, -float(r["raw_bm25"]))))
                except sqlite3.Error:
                    rows = []

        if not rows:
            # Pure-Python fallback or substring match on symbol names.
            all_syms = self.conn.execute("SELECT * FROM symbols").fetchall()
            for r in all_syms:
                hay = f"{r['name']} {r['signature']} {r['path']}".lower()
                hits = sum(1 for t in toks if t in hay)
                if hits > 0:
                    rows.append((r, float(hits)))

        qset = set(toks)
        scored: List[Tuple[sqlite3.Row, float]] = []
        for r, base in rows:
            path = str(r["path"])
            if not include_tests and is_test_path(path):
                continue
            name_low = str(r["name"]).lower()
            parts = set(re.split(r"[_\-.]+", name_low))
            bonus = 1.0
            if name_low in qset:
                bonus += 2.5
            else:
                overlap = len(parts & qset)
                if overlap:
                    bonus += 0.9 * overlap
            # Also reward path stem overlap.
            p_parts = set(re.split(r"[/_\-.]+", path.lower()))
            bonus += 0.4 * len(p_parts & qset)
            scored.append((r, base * bonus))

        scored.sort(key=lambda pair: pair[1], reverse=True)
        out: List[Dict[str, Any]] = []
        seen: Set[Tuple[str, str]] = set()
        for r, sc in scored:
            key = (str(r["path"]), str(r["name"]))
            if key in seen:
                continue
            seen.add(key)
            out.append({
                "path": str(r["path"]),
                "name": str(r["name"]),
                "sym_kind": str(r["sym_kind"]),
                "line": int(r["line"]),
                "signature": str(r["signature"]),
                "score": round(sc, 3),
            })
            if len(out) >= limit:
                break
        return out

    def resolve_candidate_files(
        self,
        query: str,
        *,
        explicit_paths: Sequence[str] = (),
        limit: int = 3,
    ) -> List[Dict[str, Any]]:
        """Infer primary code files for file-less queries using symbols + code BM25."""
        if explicit_paths:
            return [{"path": p, "reason": "explicit", "symbols": []} for p in list(explicit_paths)[:limit]]

        scores: Dict[str, float] = {}
        file_syms: Dict[str, List[str]] = {}

        sym_hits = self.search_symbols(query, limit=16, include_tests=False)
        for sh in sym_hits:
            p = sh["path"]
            scores[p] = scores.get(p, 0.0) + float(sh["score"]) * 1.4
            file_syms.setdefault(p, []).append(f"{sh['name']}:L{sh['line']}")

        code_hits = self.search_chunks(query, limit=10, kinds=("code",), include_cold=False)
        for ch in code_hits:
            p = ch["path"]
            scores[p] = scores.get(p, 0.0) + float(ch["score"]) * 3.0

        if not scores:
            return []
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        top_val = ranked[0][1]
        # Only return confident inferred files (within 45% of top match).
        out: List[Dict[str, Any]] = []
        for p, val in ranked[:limit]:
            if val < top_val * 0.45 and out:
                break
            out.append({
                "path": p,
                "reason": "inferred_symbol_bm25",
                "score": round(val, 3),
                "symbols": list(dict.fromkeys(file_syms.get(p, [])))[:5],
            })
        return out

    def related_for_paths(
        self,
        target_paths: Sequence[str],
        *,
        max_callers: int = 4,
        max_tests: int = 6,
    ) -> Dict[str, List[str]]:
        """O(1) indexed lookup for DOX chain, reverse callers, and owning tests (any repo layout)."""
        targets = [_norm_rel(t) for t in target_paths if t]
        if not targets:
            return {"tests": [], "callers": [], "dox": []}

        # 1. Nearest `llms.txt` chain walking root -> each target.
        dox: List[str] = []
        if (self.repo_root / "llms.txt").is_file():
            dox.append("llms.txt")
        for rel in targets:
            cur = Path(rel).parent
            chain: List[str] = []
            while str(cur) not in ("", "."):
                cand = self.repo_root / cur / "llms.txt"
                if cand.is_file():
                    chain.append((cur / "llms.txt").as_posix())
                cur = cur.parent
            for item in reversed(chain):
                if item not in dox:
                    dox.append(item)

        # 2. Reverse callers & owning tests from indexed `edges` table (plus 1-hop referenced assets).
        ph = ",".join("?" for _ in targets)
        rows = self.conn.execute(
            f"SELECT src_path, dst_path, edge_kind, label FROM edges WHERE dst_path IN ({ph})",
            targets,
        ).fetchall()

        target_set = set(targets)
        non_test_targets = {t for t in targets if not is_test_path(t)}
        callers: List[str] = []
        tests: List[str] = []
        test_strength: Dict[str, int] = {}

        def _record_test(tpath: str, strength: int) -> None:
            if tpath in target_set:
                return
            if tpath not in tests:
                tests.append(tpath)
            if strength > test_strength.get(tpath, 0):
                test_strength[tpath] = strength

        for r in rows:
            src = str(r["src_path"])
            dst = str(r["dst_path"])
            ek = str(r["edge_kind"])
            lbl = str(r["label"])
            if src in target_set:
                continue
            if ek == "tests" or is_test_path(src):
                # Stem or import/call matches outrank bare string occurrences.
                strength = 3 if lbl.startswith("stem:") else (2 if "/" not in lbl else 1)
                _record_test(src, strength)
            elif dst in non_test_targets and ek in ("imports", "calls"):
                if src not in callers:
                    callers.append(src)

        # 1-hop test ownership: if target deploys/calls asset A, tests covering A also cover target.
        if non_test_targets:
            nt_list = sorted(non_test_targets)
            nt_ph = ",".join("?" for _ in nt_list)
            dep_rows = self.conn.execute(
                f"SELECT dst_path FROM edges WHERE src_path IN ({nt_ph}) AND edge_kind IN ('refs', 'calls', 'imports')",
                nt_list,
            ).fetchall()
            deps = sorted({str(dr["dst_path"]) for dr in dep_rows if str(dr["dst_path"]) not in target_set})
            if deps:
                d_ph = ",".join("?" for _ in deps)
                hop_rows = self.conn.execute(
                    f"SELECT src_path FROM edges WHERE dst_path IN ({d_ph}) AND edge_kind = 'tests'",
                    deps,
                ).fetchall()
                for hr in hop_rows:
                    _record_test(str(hr["src_path"]), 2)

        # Rank items whose filename shares a target stem ahead of incidental edges.
        stems = {Path(t).stem.lower().replace("-", "_") for t in targets if len(Path(t).stem) >= 3}

        def _rank_caller(item: str) -> Tuple[int, str]:
            nm = Path(item).stem.lower().replace("-", "_")
            hit = any(st in nm for st in stems)
            return (0 if hit else 1, item)

        def _rank_test(item: str) -> Tuple[int, int, str]:
            nm = Path(item).stem.lower().replace("-", "_")
            hit = any(st in nm for st in stems)
            return (0 if hit else 1, -test_strength.get(item, 0), item)

        callers.sort(key=_rank_caller)
        tests.sort(key=_rank_test)
        return {
            "tests": tests[:max_tests],
            "callers": callers[:max_callers],
            "dox": dox[:4],
        }

    def active_invariants_for(
        self,
        target_paths: Sequence[str],
        query: str,
        *,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        """Return ONLY live, non-stale memory gotchas & open suggestions relevant to the task/files."""
        targets = [_norm_rel(t) for t in target_paths if t]
        search_q = " ".join(list(targets) + [Path(t).stem for t in targets] + [query or ""])
        hits = self.search_chunks(
            search_q,
            limit=max(limit * 3, 12),
            kinds=("memories", "suggestions"),
            include_cold=False,
        )
        target_tokens = {
            tok.lower()
            for t in targets
            for tok in (t, Path(t).name, Path(t).stem)
            if len(tok) >= 4
        }
        q_toks = set(query_tokens(query))

        bullets: List[Tuple[float, Dict[str, Any]]] = []
        seen_norm: Set[str] = set()
        for h in hits:
            if h.get("status") in ("resolved", "superseded", "retired", "abandoned", "stale"):
                continue
            path = str(h["path"])
            s_ln = int(h["start_line"])
            for offset, raw in enumerate(str(h["content"]).splitlines()):
                s = raw.strip()
                if not s.startswith(("- ", "* ")):
                    continue
                item = s[2:].strip()
                if len(item) < 18:
                    continue
                up = item.upper()
                if "[RESOLVED]" in up or "[STALE-REF" in up or item.startswith(("[x]", "[X]")):
                    continue
                norm = re.sub(r"\s+", " ", item.lower())[:120]
                if norm in seen_norm:
                    continue
                low = item.lower()
                t_hits = sum(1 for tt in target_tokens if tt in low)
                q_hits = sum(1 for qt in q_toks if qt in low)
                if t_hits == 0 and q_hits < 2:
                    continue
                seen_norm.add(norm)
                sc = float(h["score"]) + t_hits * 1.5 + q_hits * 0.35
                bullets.append((
                    sc,
                    {
                        "path": path,
                        "kind": h["kind"],
                        "line": s_ln + offset,
                        "text": item[:220],
                        "score": round(sc, 3),
                    },
                ))
        bullets.sort(key=lambda pair: pair[0], reverse=True)
        return [b for _, b in bullets[:limit]]


def open_index(
    repo_root: Path, *, read_only: bool = False, refresh: bool = True
) -> ContextIndex:
    """Open (and incrementally sync unless `read_only=True`) the repo's context index."""
    return ContextIndex(repo_root, read_only=read_only, refresh=refresh)
