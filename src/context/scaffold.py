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


def classify_task_mode(task: str) -> str:
    """Deterministically classify a request into one concise engineering mode."""
    low = (task or "").lower()
    if re.search(r"\b(secret|secrets|security|opsec|scrub|vuln|vulnerability|injection|cve|pqc|auth|bypass|audit)\b", low):
        return "security"
    if any(w in low for w in ("what are the rules", "contract say", "policy", "governance")):
        return "rules"
    if re.search(r"\b(fix|bug|error|broken|crash|fail|failing|regression|stale|silently)\b", low):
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


def extract_path_tokens(task: str, repo_root: Path, *, max_tokens: int = 4) -> List[str]:
    """Return real repo-relative paths named in `task`, including extensionless paths (`bin/ainish-coder`)."""
    root = repo_root.resolve()
    candidates: List[str] = []
    # Match explicit slash paths (extensioned or extensionless) and bare source filenames.
    patterns = (
        r"(?<![A-Za-z0-9_.-])((?:bin|src|scripts|config|\.agents|\.github)/[A-Za-z0-9_./-]+)",
        r"\b([A-Za-z0-9_.-]+\.(?:py|sh|mjs|js|ts|tsx|rs|go|toml|json|ya?ml|md))\b",
    )
    seen_raw: set = set()
    for pat in patterns:
        for m in re.finditer(pat, task or ""):
            tok = m.group(1).rstrip(".,:;)`'\"")
            if not tok or ".." in tok or tok.startswith("/") or tok in seen_raw:
                continue
            seen_raw.add(tok)
            candidates.append(tok)

    resolved: List[str] = []
    seen_rel: set = set()
    for tok in candidates:
        direct = root / tok
        matches: List[Path] = [direct] if direct.is_file() and not _is_skipped_path(direct) else []
        if not matches and "/" not in tok:
            base = Path(tok).name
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


def extract_symbols(lines: Sequence[str], *, limit: int = 8) -> List[str]:
    """Extract top function/class definitions with 1-based line numbers."""
    found: List[str] = []
    for idx, line in enumerate(lines, 1):
        for pat in _SYMBOL_PATTERNS:
            m = pat.match(line)
            if m:
                sym = f"{m.group(1)}:L{idx}"
                if sym not in found:
                    found.append(sym)
                break
        if len(found) >= limit:
            break
    return found


def extract_focused_snippet(
    path: Path,
    task: str,
    *,
    max_lines: int = 24,
) -> Tuple[int, int, str, List[str], List[str]]:
    """Return `(start_line, end_line, cleaned_text, symbols, flags)` centered on best term match."""
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 1, 1, "", [], []
    lines = raw.splitlines()
    if not lines:
        return 1, 1, "", [], []
    symbols = extract_symbols(lines)
    terms = _query_terms(task)
    best_idx = 0
    best_score = -1
    # Prefer lines matching the exact `--flag` or domain keyword over generic boilerplate.
    if terms:
        for idx, line in enumerate(lines):
            low = line.lower()
            is_comment = low.lstrip().startswith(("#", "//", "/*", "*"))
            hits = sum(1 for t in terms if t in low)
            score = hits * 10 - (4 if is_comment else 0)
            if hits > 0 and score > best_score:
                best_score = score
                best_idx = idx
    if best_score > 0:
        half = max_lines // 2
        start_idx = max(0, best_idx - half)
        end_idx = min(len(lines), start_idx + max_lines)
        start_idx = max(0, end_idx - max_lines)
    else:
        start_idx = 0
        end_idx = min(len(lines), max_lines)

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
) -> Dict[str, List[str]]:
    """Find callers/importers, owning tests, and nearest `llms.txt` DOX chain deterministically."""
    root = repo_root.resolve()
    targets = [t for t in target_rel_paths if t]
    if not targets:
        return {"tests": [], "callers": [], "dox": []}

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

    # 2. Scan code/test files once for reverse references to target filenames/stems.
    token_map: Dict[str, List[str]] = {t: _derive_search_tokens(t) for t in targets}
    target_set = set(targets)
    # Track sibling test files in the same domain (e.g. `federation_pqc` for `machine_sync.sh`).
    extra_tokens: List[str] = []
    for t in targets:
        low = t.lower()
        if "machine_sync" in low:
            extra_tokens.extend(["test-machine-sync", "federation_pqc"])
        if "deploy_opsec_ci" in low:
            extra_tokens.extend(["opsec-ci.test", "opsec-gate"])
        if "ainish-coder" in low:
            extra_tokens.extend(["test-pqc-dist"])
    all_scan_tokens = list(dict.fromkeys([tok for toks in token_map.values() for tok in toks] + extra_tokens))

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
        matched = any(tok in body_low or tok in rel_low for tok in all_scan_tokens)
        if not matched:
            continue
        if _is_test_file(rel):
            if rel not in tests:
                tests.append(rel)
        else:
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
    if low.endswith(".sh") or Path(low).parent.name == "bin" and "." not in Path(low).name:
        return f"bash {path_rel}" if _is_test_file(low) else f"bash -n {path_rel}"
    if low.endswith(".test.mjs") or low.endswith(".test.js"):
        return f"node --test {path_rel}"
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
        lines.append("- primary_files: " + ", ".join(f"`{p}`" for p in target_paths[:4]))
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
