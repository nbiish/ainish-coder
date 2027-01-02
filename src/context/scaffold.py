"""Deterministic, zero-LLM scaffolding engine for offline and lower-capability models.

Smaller and fallback-router models rarely fail on syntax; they fail on five structural gaps:
  1. Missed invariants (editing `main`, skipping DOX/tests, violating secret rules).
  2. Search thrashing (missing extensionless paths like `bin/ainish-coder`, reading comment headers).
  3. Missing blast-radius awareness (editing a file without knowing its callers or owning tests).
  4. Weak task decomposition (no concrete, mode-specific execution checklist).
  5. Indirect prompt-injection susceptibility (bidi overrides and override phrases in retrieved text).

Everything here is pure standard-library Python, deterministic, offline-safe, and verifiable.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_SKIP_PARTS = frozenset({
    ".git",
    ".worktrees",
    "node_modules",
    "target",
    "__pycache__",
    ".venv",
    "venv",
    ".scrolls",
    ".scrolls-ceremony",
    ".scrolls-prayer",
    "seven-fires-prophecy-prompt-research",
})

_BINARY_EXTS = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg",
    ".pdf", ".zip", ".tar", ".gz", ".exe", ".dll", ".so", ".dylib",
    ".bin", ".wasm", ".lock", ".pyc", ".o", ".a", ".darwin-arm64",
})

# Invisible / bidi override code points used in Trojan Source and hidden-prompt attacks.
_BIDI_ZERO_WIDTH_RE = re.compile(
    r"[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]"
)
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

# Conservative indirect prompt-injection heuristics (flag & fence, never silently execute).
_INJECTION_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("ignore_instructions", re.compile(
        r"\b(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above|system)\s+(instructions|rules|prompts?)\b",
        re.IGNORECASE,
    )),
    ("system_override", re.compile(
        r"(?im)^\s*(?:system|developer|assistant)\s*:\s*(?:bypass|ignore|override|exfiltrate|disable|push\s+directly)",
    )),
    ("secret_exfil_cue", re.compile(
        r"\b(exfiltrate|dump|upload|print)\s+(?:all\s+)?(?:secrets?|tokens?|credentials?|id_rsa|vault\.pqc|\.ssh)\b",
        re.IGNORECASE,
    )),
    ("policy_bypass", re.compile(
        r"\b(bypass|disable|skip|weaken)\s+(?:all\s+)?(?:security\s+gates?|opsec|hooks?|checks?|branch\s+protection)\b",
        re.IGNORECASE,
    )),
)

_STOP_WORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "what", "when", "where",
    "how", "why", "are", "was", "were", "have", "has", "had", "not", "but", "can", "will",
    "should", "would", "could", "add", "fix", "new", "bug", "here", "repo", "file", "code",
    "use", "using", "make", "does", "about", "our", "your", "their", "any", "all", "its",
    "flag", "test", "tests", "run", "explain", "check", "update", "create", "delete",
})

_SYMBOL_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("),
    re.compile(r"^\s*class\s+([A-Za-z_][A-Za-z0-9_]*)\b"),
    re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(\)\s*\{"),
    re.compile(r"^\s*function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("),
    re.compile(r"^\s*(?:pub\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*[<(]"),
    re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("),
)


_PATH_LIKE_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_.-])[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+|\b[A-Za-z0-9_.-]+\.(?:py|sh|mjs|cjs|js|ts|tsx|jsx|rs|go|rb|java|kt|c|h|cpp|toml|json|ya?ml|md)\b)"
)


def strip_paths_for_intent(task: str) -> str:
    """Remove file/directory path literals before intent classification so names like `test-pqc-dist.sh` or `deploy_rules_sync.sh` do not skew mode detection."""
    return _PATH_LIKE_RE.sub(" ", task or "")


def classify_task_mode(task: str) -> str:
    """Deterministically classify a request into one concise engineering mode."""
    low = strip_paths_for_intent(task).lower()
    if re.search(r"\b(secret|secrets|security|opsec|scrub|vuln|vulnerability|injection|cve|pqc|auth|bypass|audit)\b", low):
        return "security"
    if any(w in low for w in ("what are the rules", "contract say", "policy", "governance")):
        return "rules"
    if re.search(r"\b(fix|bug|error|broken|crash|fail|failing|flaky|regression|stale|silently)\b", low):
        return "fix"
    if any(w in low for w in ("explain", "how does", "how is", "walk me through", "what does", "describe", "why does")):
        return "explain"
    if re.search(r"\b(refactor|rename|extract|cleanup|simplify|consolidate)\b", low):
        return "refactor"
    if re.search(r"\b(add|implement|build|create|introduce|wire)\b", low):
        return "feat"
    if re.search(r"(?<!-)\b(review|inspect|verify|check)\b", low):
        return "review"
    if re.search(r"\b(doc|docs|readme|wiki|mermaid|diagram|llms\.txt)\b", low):
        return "docs"
    return "feat"


def _query_terms(text: str) -> List[str]:
    raw = re.findall(r"[A-Za-z_][A-Za-z0-9_-]{2,}", (text or "").lower())
    out: List[str] = []
    for tok in raw:
        if tok in _STOP_WORDS:
            continue
        if tok not in out:
            out.append(tok)
        if "_" in tok or "-" in tok:
            for sub in re.split(r"[_-]+", tok):
                if len(sub) >= 3 and sub not in _STOP_WORDS and sub not in out:
                    out.append(sub)
    return out


def scrub_untrusted_excerpt(text: str) -> Tuple[str, List[str]]:
    """Strip invisible/bidi/ANSI control characters and flag indirect prompt-injection cues."""
    flags: List[str] = []
    cleaned = _ANSI_RE.sub("", text or "")
    if _BIDI_ZERO_WIDTH_RE.search(cleaned):
        flags.append("bidi_or_zero_width_stripped")
        cleaned = _BIDI_ZERO_WIDTH_RE.sub("", cleaned)
    for name, pat in _INJECTION_PATTERNS:
        if pat.search(cleaned):
            flags.append(name)
            cleaned = pat.sub(lambda m: f"[UNTRUSTED_TEXT_FLAGGED:{name}]", cleaned)
    return cleaned, flags


def _is_skipped_path(path: Path) -> bool:
    if any(part in _SKIP_PARTS for part in path.parts):
        return True
    name = path.name.lower()
    if path.suffix.lower() in _BINARY_EXTS:
        return True
    if name.endswith(".darwin-arm64"):
        return True
    return False


def extract_path_tokens(
    task: str,
    repo_root: Path,
    *,
    max_tokens: int = 4,
    known_paths: Optional[Sequence[str]] = None,
) -> List[str]:
    """Return real repo-relative paths named in `task` across any repo layout (including extensionless binaries)."""
    root = repo_root.resolve()
    candidates: List[str] = []
    # Match any repo-relative slash path (extensioned or extensionless) and bare source filenames.
    patterns = (
        r"(?<![A-Za-z0-9_.:/-])([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+)",
        r"\b([A-Za-z0-9_.-]+\.(?:py|sh|mjs|cjs|js|ts|tsx|jsx|rs|go|rb|java|kt|c|h|cpp|toml|json|ya?ml|md))\b",
    )
    seen_raw: set = set()
    for pat in patterns:
        for m in re.finditer(pat, task or ""):
            tok = m.group(1).rstrip(".,:;)`'\"")
            if not tok or ".." in tok or tok.startswith("/") or tok in seen_raw:
                continue
            if tok.startswith(("http:", "https:")):
                continue
            seen_raw.add(tok)
            candidates.append(tok)

    by_name: Dict[str, List[str]] = {}
    if known_paths is not None:
        for kp in known_paths:
            by_name.setdefault(Path(kp).name, []).append(kp)

    resolved: List[str] = []
    seen_rel: set = set()
    for tok in candidates:
        direct = root / tok
        matches: List[Path] = [direct] if direct.is_file() and not _is_skipped_path(direct) else []
        if not matches and "/" not in tok:
            base = Path(tok).name
            if known_paths is not None:
                for rel_hit in by_name.get(base, [])[:2]:
                    cand = root / rel_hit
                    if cand.is_file() and not _is_skipped_path(cand):
                        matches.append(cand)
            else:
                for cand in root.rglob(base):
                    if _is_skipped_path(cand) or not cand.is_file():
                        continue
                    matches.append(cand)
                    if len(matches) >= 2:
                        break
        for p in matches:
            try:
                rel = p.resolve().relative_to(root).as_posix()
            except (OSError, ValueError):
                continue
            if rel in seen_rel:
                continue
            seen_rel.add(rel)
            resolved.append(rel)
            if len(resolved) >= max_tokens:
                return resolved
    return resolved


def extract_symbols(
    lines: Sequence[str],
    *,
    limit: int = 6,
    focus_line: int = 1,
    query_terms: Sequence[str] = (),
) -> List[str]:
    """Extract function/class definitions ranked by query-term match and proximity to `focus_line`."""
    raw_syms: List[Tuple[int, int, str]] = []
    qterms = [t.lower() for t in query_terms if t]
    seen_names: set = set()
    for idx, line in enumerate(lines, 1):
        for pat in _SYMBOL_PATTERNS:
            m = pat.match(line)
            if m:
                name = m.group(1)
                if name not in seen_names:
                    seen_names.add(name)
                    name_low = name.lower()
                    q_hits = sum(1 for t in qterms if t in name_low)
                    raw_syms.append((q_hits, -abs(idx - focus_line), f"{name}:L{idx}"))
                break
    raw_syms.sort(key=lambda item: (-item[0], -item[1]))
    return [sym for _, _, sym in raw_syms[:limit]]


def extract_focused_snippet(
    path: Path,
    task: str,
    *,
    max_lines: int = 24,
) -> Tuple[int, int, str, List[str], List[str]]:
    """Return `(start_line, end_line, cleaned_text, symbols, flags)` centered on IDF-weighted best match."""
    import math
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 1, 1, "", [], []
    lines = raw.splitlines()
    if not lines:
        return 1, 1, "", [], []
    # Drop the target filename itself from query terms so generic words in the filename don't drown domain terms.
    stripped_task = (task or "").replace(path.name, " ").replace(path.stem, " ")
    terms = _query_terms(stripped_task)
    # Include rare path-segment terms (e.g. `jobs` from `.agents/jobs/`) with boosted weight.
    boosted_terms: set = set()
    for seg in re.findall(r"\.agents/([A-Za-z0-9_-]+)/?", task or ""):
        s_low = seg.lower()
        if s_low:
            boosted_terms.add(s_low)
            if s_low not in terms:
                terms.append(s_low)
    best_idx = 0
    best_score = -1.0
    if terms:
        total_lines = max(1, len(lines))
        low_lines = [ln.lower() for ln in lines]
        df: Dict[str, int] = {t: sum(1 for ll in low_lines if t in ll) for t in terms}
        line_scores: List[float] = []
        for low in low_lines:
            stripped = low.lstrip()
            if not stripped:
                line_scores.append(0.0)
                continue
            is_comment = stripped.startswith(("#", "//", "/*", "*"))
            s = 0.0
            for t in terms:
                if t in low and df[t] > 0:
                    w = math.log(1.0 + total_lines / df[t])
                    if t in boosted_terms:
                        w *= 2.5
                    s += w
            if s > 0 and is_comment:
                s *= 0.45
            line_scores.append(s)
        # Score 5-line sliding windows so clustered domain logic (`sha_jobs` + `DEPLOYED_JOBS`)
        # beats an isolated English word (`missing`) elsewhere in the file.
        win = 5
        for idx in range(len(line_scores)):
            w_end = min(len(line_scores), idx + win)
            w_score = sum(line_scores[idx:w_end])
            if w_score > best_score:
                best_score = w_score
                best_idx = idx + (w_end - idx) // 2
    if best_score > 0:
        half = max_lines // 2
        start_idx = max(0, best_idx - half)
        end_idx = min(len(lines), start_idx + max_lines)
        start_idx = max(0, end_idx - max_lines)
    else:
        start_idx = 0
        end_idx = min(len(lines), max_lines)

    symbols = extract_symbols(lines, focus_line=best_idx + 1, query_terms=terms)
    snippet = "\n".join(lines[start_idx:end_idx])
    cleaned, flags = scrub_untrusted_excerpt(snippet)
    return start_idx + 1, max(start_idx + 1, end_idx), cleaned, symbols, flags


def _is_test_file(rel_posix: str) -> bool:
    low = rel_posix.lower()
    name = Path(low).name
    return (
        "/tests/" in low
        or "/test/" in low
        or name.startswith("test_")
        or name.startswith("test-")
        or ".test." in name
        or "_test." in name
    )


def _derive_search_tokens(rel_posix: str) -> List[str]:
    p = Path(rel_posix)
    stem = p.stem.lower()
    name = p.name.lower()
    tokens = [name]
    if stem and len(stem) >= 4:
        tokens.append(stem)
        if "_" in stem:
            tokens.append(stem.replace("_", "-"))
        if "-" in stem:
            tokens.append(stem.replace("-", "_"))
    return list(dict.fromkeys(tokens))


def discover_related_files(
    repo_root: Path,
    target_rel_paths: Sequence[str],
    *,
    max_callers: int = 4,
    max_tests: int = 6,
    max_scan_files: int = 600,
    ctx_idx: Optional[Any] = None,
) -> Dict[str, List[str]]:
    """Find callers/importers, owning tests, and nearest `llms.txt` DOX chain deterministically.

    When `ctx_idx` (`ContextIndex`) is provided, queries indexed AST/regex code edges directly
    with no 600-file cap and zero hardcoded repository names. Falls back to a repo-agnostic scan
    when invoked standalone without an index.
    """
    root = repo_root.resolve()
    targets = [t for t in target_rel_paths if t]
    if not targets:
        return {"tests": [], "callers": [], "dox": []}

    if ctx_idx is not None and hasattr(ctx_idx, "related_for_paths"):
        return ctx_idx.related_for_paths(targets, max_callers=max_callers, max_tests=max_tests)

    # 1. Nearest `llms.txt` chain walking root -> target.
    dox: List[str] = []
    if (root / "llms.txt").is_file():
        dox.append("llms.txt")
    for rel in targets:
        cur = Path(rel).parent
        chain: List[str] = []
        while str(cur) not in ("", "."):
            candidate = root / cur / "llms.txt"
            if candidate.is_file():
                chain.append((cur / "llms.txt").as_posix())
            cur = cur.parent
        for item in reversed(chain):
            if item not in dox:
                dox.append(item)

    # 2. Scan code/test files once for reverse references to target filenames/stems (repo-agnostic).
    token_map: Dict[str, List[str]] = {t: _derive_search_tokens(t) for t in targets}
    target_set = set(targets)
    caller_tokens = list(dict.fromkeys(tok for t in targets if not _is_test_file(t) for tok in token_map[t]))
    test_tokens = list(dict.fromkeys(tok for toks in token_map.values() for tok in toks))
    all_scan_tokens = list(dict.fromkeys(test_tokens + caller_tokens))

    # Real call-site patterns for callers (avoid prose/comment/string-list false positives).
    caller_res = [
        re.compile(
            rf"(?im)^\s*(?:source\s+|\.\s+|bash\s+|sh\s+|python3?\s+|node\s+|import\s+|from\s+)"
            rf"[^\n]*{re.escape(tok)}\b",
        )
        for tok in caller_tokens
        if len(tok) >= 4
    ]

    code_exts = {".py", ".sh", ".mjs", ".js", ".ts", ".tsx", ".rs", ".go", ".cmd", ".ps1"}
    tests: List[str] = []
    callers: List[str] = []
    scanned = 0
    for cand in sorted(root.rglob("*")):
        if scanned >= max_scan_files:
            break
        if _is_skipped_path(cand) or not cand.is_file():
            continue
        is_extless_bin = cand.parent.name in ("bin", "scripts") and cand.suffix == ""
        if cand.suffix.lower() not in code_exts and not is_extless_bin:
            continue
        try:
            rel = cand.resolve().relative_to(root).as_posix()
        except (OSError, ValueError):
            continue
        if rel in target_set:
            continue
        scanned += 1
        try:
            size = cand.stat().st_size
            if size > 512_000:
                continue
            body_low = cand.read_text(encoding="utf-8", errors="replace").lower()
        except OSError:
            continue
        rel_low = rel.lower()
        if _is_test_file(rel):
            if any(tok in body_low or tok in rel_low for tok in test_tokens):
                if rel not in tests:
                    tests.append(rel)
        elif caller_res and any(rx.search(body_low) for rx in caller_res):
            if rel not in callers:
                callers.append(rel)

    # Rank tests/callers whose own filename matches a target/domain stem ahead of incidental hits.
    def _rank_rel(item: str) -> Tuple[int, str]:
        ilow = item.lower()
        name_hit = any(tok in Path(ilow).name for tok in all_scan_tokens)
        return (0 if name_hit else 1, item)

    tests.sort(key=_rank_rel)
    callers.sort(key=_rank_rel)

    return {
        "tests": tests[:max_tests],
        "callers": callers[:max_callers],
        "dox": dox[:4],
    }


def _verify_command_for(path_rel: str) -> Optional[str]:
    low = path_rel.lower()
    if low.endswith(".py"):
        return f"python3 -m unittest {path_rel}" if _is_test_file(low) else f"python3 -m py_compile {path_rel}"
    if low.endswith(".sh") or (Path(low).parent.name == "bin" and "." not in Path(low).name):
        return f"bash {path_rel}" if _is_test_file(low) else f"bash -n {path_rel}"
    if low.endswith((".test.mjs", ".test.js", ".spec.mjs", ".spec.js")):
        return f"node --test {path_rel}"
    if low.endswith("_test.go"):
        pkg = Path(path_rel).parent.as_posix()
        return f"go test ./{pkg}" if pkg not in ("", ".") else "go test ./..."
    if low.endswith(".rs") and _is_test_file(low):
        return "cargo test"
    return None


def build_execution_scaffold(
    repo_root: Path,
    task: str,
    task_mode: str,
    branch: str,
    dirty_count: int,
    target_paths: Sequence[str],
    related: Dict[str, List[str]],
    *,
    token_cap: int = 240,
    inferred_paths: Sequence[str] = (),
    inferred_symbols: Sequence[str] = (),
) -> str:
    """Render a compact, executable rail so weaker/offline models match frontier discipline."""
    if token_cap <= 0:
        return ""
    lines: List[str] = [f"- mode: `{task_mode}` | offline_ready: `true`"]
    if branch in ("main", "master"):
        lines.append("- branch_guard: on protected branch -> cut worktree off `origin/main` before editing")
    if dirty_count > 0:
        lines.append(f"- tree_guard: {dirty_count} dirty path(s) -> inspect `git diff --stat` before staging")
    if related.get("dox"):
        lines.append("- dox_chain: " + ", ".join(f"`{p}`" for p in related["dox"]))
    if target_paths:
        inferred_set = set(inferred_paths)
        all_inferred = bool(inferred_set) and all(p in inferred_set for p in target_paths)
        label = "primary_files (inferred)" if all_inferred else "primary_files"
        lines.append(f"- {label}: " + ", ".join(f"`{p}`" for p in target_paths[:4]))
    if inferred_symbols:
        lines.append("- focus_symbols: " + ", ".join(f"`{s}`" for s in inferred_symbols[:5]))
    if related.get("callers"):
        lines.append("- callers: " + ", ".join(f"`{p}`" for p in related["callers"][:4]))
    if related.get("tests"):
        lines.append("- owning_tests: " + ", ".join(f"`{p}`" for p in related["tests"][:4]))

    verify_cmds: List[str] = []
    for t in related.get("tests") or []:
        cmd = _verify_command_for(t)
        if cmd and cmd not in verify_cmds:
            verify_cmds.append(cmd)
    for src in target_paths[:2]:
        cmd = _verify_command_for(src)
        if cmd and cmd not in verify_cmds:
            verify_cmds.append(cmd)
    if (repo_root / "scripts" / "opsec" / "opsec-gate.mjs").is_file():
        verify_cmds.append("node scripts/opsec/opsec-gate.mjs --pr --base origin/main --head HEAD")
    if verify_cmds:
        lines.append("- verify: " + " ; ".join(f"`{c}`" for c in verify_cmds[:3]))

    mode_steps = {
        "fix": "reproduce failure -> minimal root-cause edit -> run owning tests -> verify by reading back",
        "feat": "plan in `.agents/plans/` -> edit in worktree -> add smallest regression test -> run verify + OpSec",
        "security": "threat-model asset/actor -> fail closed -> zero secrets in files/logs -> run OpSec + tests",
        "explain": "read primary files + callers + tests verbatim -> cite `path:line` -> do not edit files",
        "rules": "cite exact `AGENTS.md` / `llms.txt` clauses -> never weaken a gate or fabricate a rule",
        "refactor": "preserve behavior -> edit cleanly -> run owning tests + callers -> check diffstat",
        "docs": "update owning generator (`generate_wiki()` / `llms.txt`) -> regenerate -> verify links",
        "review": "read diff + callers + tests -> report concrete defects with file:line evidence",
    }
    lines.append(f"- checklist: {mode_steps.get(task_mode, mode_steps['feat'])}")

    body = "\n".join(lines)
    max_chars = max(120, token_cap * 4)
    if len(body) > max_chars:
        body = body[: max_chars - 3].rstrip() + "..."
    return body


def compute_context_digest(
    commit: str,
    rules_digest: str,
    task: str,
    sections: Sequence[Dict[str, Any]],
) -> str:
    """Deterministic SHA-256 provenance digest of the exact context envelope."""
    h = hashlib.sha256()
    h.update((commit or "").encode("utf-8"))
    h.update(b"\0")
    h.update((rules_digest or "").encode("utf-8"))
    h.update(b"\0")
    h.update((task or "").encode("utf-8"))
    for sec in sections:
        h.update(b"\0")
        h.update(str(sec.get("source") or "").encode("utf-8"))
        h.update(b"\0")
        h.update(str(sec.get("text") or "").encode("utf-8"))
    return h.hexdigest()[:16]
