"""3-Tier Evergreen `.agents/` Memory & Anti-Promptarding Anchor-Liveness Engine.

Keeps long-lived repositories (months to years of `.agents/` history) sharp and contradiction-free
for local models and arbitrary agent harnesses:
  - Hot Tier: 3 newest original records per folder + last 3 days of post-`</PROTOCOL>` federation.
  - Warm Tier: active evergreen insights/invariants, open todos, open suggestions, recurring lessons.
  - Cold Tier: historical `## Accomplished` entries and `## Archived / Stale` items whose cited
    repository paths no longer exist on disk (`[STALE-REF: missing <path>]`).

All checks are deterministic, pure stdlib, zero-LLM, and fail-closed: stale entries are demoted
to the Cold Archive section (searchable with `--history`, recoverable from git) rather than
silently dropped or allowed to poison local-model working memory.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

_REPO_ROOT_PREFIXES = (
    "src/", "bin/", "scripts/", "config/", "docs/",
    "app/", "lib/", "pkg/", "cmd/", "crates/", "packages/",
    "tests/", "test/", "internal/", ".github/",
    ".agents/skills/", ".agents/jobs/",
)

_REPO_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_./~:\\-])"
    r"("
    r"(?:"
    + "|".join(re.escape(p) for p in _REPO_ROOT_PREFIXES)
    + r")[A-Za-z0-9_./-]+"
    r")"
)

# Explicit retired artifact filenames that historically appear bare without a slash.
_RETIRED_BARE_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])"
    r"(ainish-rag(?:\.native)?\.exe|ainish-rag-darwin|ainish-rag-linux|ainish-rag-windows\.exe)"
    r"(?![A-Za-z0-9_./-])"
)

_PLACEHOLDER_HINTS = (
    "<", ">", "*", "{", "}", "foo", "bar", "baz", "example", "sample", "my-",
    "demo-", "placeholder", "target_dir", "slug",
)


_EXTERNAL_REPO_HINTS = (
    "external checkout",
    "separate local-router repo",
    "other repo",
    "another repo",
    "upstream repo",
)

# Backticked internal code symbols:
#  1. Private helper starting with `_` (`_pack_consolidation_batches`, `_wiki_evidence_bundle`)
#  2. Explicit callable snake_case function ending with `()` (`run_context_setup()`)
#  3. Multi-segment UPPER_SNAKE_CASE constant (`CONTEXT_ROLE_TIERS`, `GRAPH_KIND_WEIGHTS`)
_BACKTICK_TOKEN_RE = re.compile(r"`([A-Za-z_][A-Za-z0-9_]{5,}(?:\(\))?)`")
_PRIVATE_SYM_RE = re.compile(r"^_[a-z][a-z0-9]*_[a-z0-9_]{2,}$")
_CALLABLE_SNAKE_RE = re.compile(r"^[a-z][a-z0-9]*_[a-z0-9_]{3,}\(\)$")
_UPPER_CONST_RE = re.compile(r"^[A-Z][A-Z0-9]+_[A-Z0-9]+_[A-Z0-9_]+$")

_IGNORED_SYMBOL_PREFIXES = (
    "AINISH_",
    "LOCALROUTER_",
    "OPENROUTER_",
    "PQC_",
    "STRONG_",
    "FAIL_",
    "CLAIM_",
    "UNTRUSTED_",
    "STALE_",
    "GITHUB_",
    "AWS_",
    "HOME_",
    "XDG_",
    "NODE_",
    "PYTHON",
    "DRIVER_",
    "JEV_",
    "OPSEC_",
    "HERMES_",
)


def extract_code_symbol_refs(text: str) -> List[str]:
    """Conservatively extract backticked internal repo code symbols (helpers, callables, constants).

    Ignores file paths, CLI flags, env-var/status prefixes, and short tokens to keep false positives
    at zero across historical prose.
    """
    if not text:
        return []
    found: List[str] = []
    seen: Set[str] = set()
    for m in _BACKTICK_TOKEN_RE.finditer(text):
        raw = m.group(1)
        is_callable = raw.endswith("()")
        sym = raw[:-2] if is_callable else raw
        if len(sym) < 6 or "/" in sym or "." in sym or "-" in sym:
            continue
        if any(sym.startswith(pref) for pref in _IGNORED_SYMBOL_PREFIXES):
            continue
        low = sym.lower()
        if any(ph in low for ph in _PLACEHOLDER_HINTS):
            continue
        matched = (
            _PRIVATE_SYM_RE.match(sym) is not None
            or (is_callable and _CALLABLE_SNAKE_RE.match(raw) is not None)
            or _UPPER_CONST_RE.match(sym) is not None
        )
        if matched and sym not in seen:
            seen.add(sym)
            found.append(sym)
    return found


def _clean_path_token(raw: str) -> str:
    tok = (raw or "").strip().strip("`'\"()[]").rstrip(".,;:")
    tok = re.sub(r":L?\d+(?:-L?\d+)?$", "", tok)
    while tok.startswith("./"):
        tok = tok[2:]
    return tok


def extract_code_path_refs(text: str) -> List[str]:
    """Extract concrete repo-relative code/config paths cited in a coordination bullet.

    Conservatively ignores URLs, home/absolute paths, placeholders, globs, and date-stamped
    `.agents/` citation filenames so general engineering lessons are never misclassified as stale.
    """
    if not text:
        return []
    # Strip URLs and home/temp/Windows absolute paths before matching.
    cleaned = re.sub(r"https?://\S+", " ", text)
    cleaned = re.sub(r"(?:~/|/Users/|/home/|/tmp/|/mnt/|[A-Za-z]:[/\\])\S+", " ", cleaned)

    found: List[str] = []
    seen: Set[str] = set()

    for rx in (_REPO_PATH_RE, _RETIRED_BARE_RE):
        for m in rx.finditer(cleaned):
            tok = _clean_path_token(m.group(1))
            if not tok or len(tok) < 5:
                continue
            low = tok.lower()
            if any(ph in low for ph in _PLACEHOLDER_HINTS):
                continue
            # Ignore truncated fragments ending with ellipsis or punctuation.
            if tok.endswith(("…", "...")):
                continue
            # Require either a concrete file extension, a `bin/` command, or a trailing directory.
            base = Path(tok).name
            is_dir_ref = tok.endswith("/")
            has_ext = "." in base and not base.startswith(".")
            is_bin = tok.startswith("bin/") and len(base) >= 3
            if not (has_ext or is_bin or is_dir_ref):
                continue
            if tok not in seen:
                seen.add(tok)
                found.append(tok)
    return found


def _path_is_alive(cited: str, live_paths: Set[str]) -> bool:
    norm = cited.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    if norm in live_paths:
        return True
    if norm.endswith("/"):
        return any(lp.startswith(norm) for lp in live_paths)
    # Also allow directory reference written without trailing slash (e.g. `src/context`).
    prefix = norm + "/"
    if any(lp.startswith(prefix) for lp in live_paths):
        return True
    # Match bare retired artifact names only if present under `bin/` or repo root.
    if "/" not in norm:
        return any(lp == norm or lp.endswith("/" + norm) for lp in live_paths)
    return False


def check_entry_liveness(
    entry: str,
    live_paths: Set[str],
    live_symbols: Optional[Set[str]] = None,
    code_symbol_probe: Optional[Callable[[str], bool]] = None,
) -> Dict[str, Any]:
    """Check whether a coordination bullet's cited repository paths and symbols still exist.

    3-Layer conservative rule (zero false positives):
      1. File paths: if concrete repo paths are cited and ZERO exist on disk -> `stale`
         (`[STALE-REF: missing <path>]`).
      2. Code symbols: when `live_symbols` or `code_symbol_probe` is provided, check backticked
         internal helpers/callables/constants (`extract_code_symbol_refs`). A symbol is alive if it
         is in `live_symbols` OR `code_symbol_probe(sym)` finds it anywhere in live code. If one or
         more symbols are cited and ZERO exist in live code -> `stale`
         (`[STALE-REF: missing symbol <sym>]`).
      3. General lessons with no concrete code anchors, migration notes with at least one live
         anchor, and external-checkout notes always stay `active`.
    """
    if "[STALE-REF" in (entry or "").upper():
        return {"status": "stale", "cited": [], "alive": [], "missing": [], "tag": ""}
    low_entry = (entry or "").lower()
    if any(hint in low_entry for hint in _EXTERNAL_REPO_HINTS):
        return {"status": "active", "cited": [], "alive": [], "missing": [], "tag": ""}

    cited_paths = extract_code_path_refs(entry)
    if cited_paths:
        alive_paths = [c for c in cited_paths if _path_is_alive(c, live_paths)]
        missing_paths = [c for c in cited_paths if c not in alive_paths]
        if not alive_paths:
            tag = f"[STALE-REF: missing {', '.join(missing_paths[:2])}]"
            return {"status": "stale", "cited": cited_paths, "alive": [], "missing": missing_paths, "tag": tag}

    if live_symbols is not None or code_symbol_probe is not None:
        cited_syms = extract_code_symbol_refs(entry)
        if cited_syms:
            sym_set = live_symbols or set()
            alive_syms: List[str] = []
            missing_syms: List[str] = []
            for sym in cited_syms:
                is_live = (sym in sym_set) or (code_symbol_probe is not None and bool(code_symbol_probe(sym)))
                if is_live:
                    alive_syms.append(sym)
                else:
                    missing_syms.append(sym)
            if not alive_syms:
                tag = f"[STALE-REF: missing symbol {', '.join(missing_syms[:2])}]"
                return {
                    "status": "stale",
                    "cited": cited_syms,
                    "alive": [],
                    "missing": missing_syms,
                    "tag": tag,
                }
            return {
                "status": "active",
                "cited": cited_paths + cited_syms,
                "alive": alive_syms,
                "missing": missing_syms,
                "tag": "",
            }

    return {"status": "active", "cited": cited_paths, "alive": cited_paths, "missing": [], "tag": ""}


def partition_evergreen_buckets(
    buckets: Dict[str, List[str]],
    live_paths: Set[str],
    live_symbols: Optional[Set[str]] = None,
    code_symbol_probe: Optional[Callable[[str], bool]] = None,
) -> Tuple[Dict[str, List[str]], Dict[str, int]]:
    """Demote anchor-dead entries from active buckets into `archived_stale` (Cold Tier).

    Preserves `accomplished` verbatim as historical log; filters `unfinished`, `insights`,
    and `recurring` so obsolete contradictions never pollute Warm active retrieval.
    """
    out: Dict[str, List[str]] = {
        "accomplished": list(buckets.get("accomplished") or []),
        "unfinished": [],
        "insights": [],
        "recurring": [],
        "archived_stale": list(buckets.get("archived_stale") or []),
    }
    stats = {"checked": 0, "kept_active": 0, "demoted_stale": 0}
    seen_stale: Set[str] = set(out["archived_stale"])

    for sec in ("unfinished", "insights", "recurring"):
        for item in buckets.get(sec) or []:
            stats["checked"] += 1
            verdict = check_entry_liveness(
                item, live_paths, live_symbols, code_symbol_probe=code_symbol_probe
            )
            if verdict["status"] == "stale":
                tagged = item if "[STALE-REF" in item.upper() else f"{verdict['tag']} {item}"
                if tagged not in seen_stale:
                    seen_stale.add(tagged)
                    out["archived_stale"].append(tagged)
                stats["demoted_stale"] += 1
            else:
                out[sec].append(item)
                stats["kept_active"] += 1

    return out, stats


def audit_digest_liveness(
    digest_path: Path,
    live_paths: Set[str],
    live_symbols: Optional[Set[str]] = None,
    code_symbol_probe: Optional[Callable[[str], bool]] = None,
) -> Dict[str, Any]:
    """Read-only liveness audit of an existing `consolidates.*.md` file."""
    if not digest_path.is_file():
        return {"path": str(digest_path), "active": 0, "stale": 0, "stale_samples": []}
    text = digest_path.read_text(encoding="utf-8", errors="replace")
    section = ""
    active = 0
    stale = 0
    samples: List[Dict[str, Any]] = []
    for ln_no, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        if s.startswith("## "):
            section = s[3:].strip().lower()
            continue
        if section in ("accomplished", "source index", "archived / stale"):
            continue
        if not s.startswith(("- ", "* ")):
            continue
        item = s[2:].strip()
        if not item or item.startswith("(none") or "[RESOLVED]" in item.upper():
            continue
        verdict = check_entry_liveness(
            item, live_paths, live_symbols, code_symbol_probe=code_symbol_probe
        )
        if verdict["status"] == "stale":
            stale += 1
            if len(samples) < 8:
                samples.append({
                    "line": ln_no,
                    "section": section,
                    "missing": verdict["missing"],
                    "excerpt": item[:140],
                })
        else:
            active += 1
    return {
        "path": str(digest_path),
        "active": active,
        "stale": stale,
        "stale_samples": samples,
    }
