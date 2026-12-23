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
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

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
) -> Dict[str, Any]:
    """Check whether a coordination bullet's cited repository paths still exist on disk.

    Conservative rule (zero false positives):
      - No concrete repo code paths cited -> `active` (durable conceptual/platform lessons).
      - At least one cited repo path still exists -> `active` (migration notes remain live).
      - One or more cited repo paths AND zero exist on disk -> `stale` (`[STALE-REF: missing ...]`).
    """
    _ = live_symbols  # Reserved for symbol-level anchor verification.
    if "[STALE-REF" in (entry or "").upper():
        return {"status": "stale", "cited": [], "alive": [], "missing": [], "tag": ""}
    low_entry = (entry or "").lower()
    if any(hint in low_entry for hint in _EXTERNAL_REPO_HINTS):
        return {"status": "active", "cited": [], "alive": [], "missing": [], "tag": ""}

    cited = extract_code_path_refs(entry)
    if not cited:
        return {"status": "active", "cited": [], "alive": [], "missing": [], "tag": ""}

    alive = [c for c in cited if _path_is_alive(c, live_paths)]
    missing = [c for c in cited if c not in alive]
    if alive:
        return {"status": "active", "cited": cited, "alive": alive, "missing": missing, "tag": ""}

    tag = f"[STALE-REF: missing {', '.join(missing[:2])}]"
    return {"status": "stale", "cited": cited, "alive": [], "missing": missing, "tag": tag}


def partition_evergreen_buckets(
    buckets: Dict[str, List[str]],
    live_paths: Set[str],
    live_symbols: Optional[Set[str]] = None,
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
            verdict = check_entry_liveness(item, live_paths, live_symbols)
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


def audit_digest_liveness(digest_path: Path, live_paths: Set[str]) -> Dict[str, Any]:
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
        verdict = check_entry_liveness(item, live_paths)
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
