#!/bin/bash
# MOLECULE: Rules distribution & continuous auto-sync
# Makes `ainish-coder --rules` a one-time setup per repository:
#   1. writes .agents/ainish-deploy.json (source repo, source commit, AGENTS digest),
#   2. installs .agents/bin/ainish-rules-sync (portable sh refresher),
#   3. installs post-merge / post-checkout git hooks that call the refresher,
#   4. registers the target in ~/.config/ainish-coder/targets.txt for fleet sync,
#   5. installs a root post-commit/post-merge hook so every root contract advance
#      refreshes all registered targets via `--rules-sync --all`.
# The refresher is a no-op when the source commit/digest already matches, so hooks
# are cheap on ordinary git activity.

_AINISH_RULES_HOOK_START="# --- AINISH-CODER RULES SYNC START ---"
_AINISH_RULES_HOOK_END="# --- AINISH-CODER RULES SYNC END ---"

_ainish_rules_config_dir() {
    local dir="${AINISH_CONFIG_DIR:-${HOME}/.config/ainish-coder}"
    mkdir -p "$dir" 2>/dev/null || return 1
    printf '%s\n' "$dir"
}

_ainish_rules_registry_file() {
    local dir
    dir="$(_ainish_rules_config_dir)" || return 1
    printf '%s\n' "${dir}/targets.txt"
}

# Imports a fleet enrolled by the pre-Round-17 tooling (rules-targets.json plus
# the repos map in skills-selection.json) into the official targets.txt registry.
# Only runs while targets.txt is missing or empty, so it is idempotent; paths
# that no longer exist and throwaway temp/test dirs are dropped.
_ainish_rules_migrate_legacy_registry() {
    local registry dir
    registry="$(_ainish_rules_registry_file)" || { printf '0\n'; return 0; }
    if [[ -s "$registry" ]] && grep -q '[^[:space:]]' "$registry" 2>/dev/null; then
        printf '0\n'
        return 0
    fi
    dir="$(_ainish_rules_config_dir)" || { printf '0\n'; return 0; }

    local tmp="${registry}.migrate.$$"
    : > "$tmp" || { printf '0\n'; return 0; }

    if command -v python3 >/dev/null 2>&1; then
        python3 - "$dir" "$REPO_DIR" >"$tmp" 2>/dev/null <<'PY' || true
import json
import os
import sys
import tempfile

config_dir, source = sys.argv[1], os.path.realpath(sys.argv[2])
skip_roots = [tempfile.gettempdir(), "/tmp", "/private/tmp", "/var/tmp",
              "/private/var/folders", "/var/folders"]
skip_roots = [os.path.realpath(root) for root in skip_roots]


def entries(filename, key):
    try:
        with open(filename, encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception:
        return []
    values = data.get(key, []) if isinstance(data, dict) else []
    if isinstance(values, dict):
        values = list(values)
    return values if isinstance(values, list) else []


candidates = entries(os.path.join(config_dir, "rules-targets.json"), "targets")
candidates += entries(os.path.join(config_dir, "skills-selection.json"), "repos")

seen = set()
for raw in candidates:
    if not isinstance(raw, str) or not raw.strip():
        continue
    real = os.path.realpath(os.path.expanduser(raw.strip()))
    if real == source or real in seen or not os.path.isdir(real):
        continue
    if any(real == root or real.startswith(root + os.sep) for root in skip_roots):
        continue
    seen.add(real)
    sys.stdout.write(real + "\n")
PY
    fi

    local imported
    imported="$(grep -c '[^[:space:]]' "$tmp" 2>/dev/null || true)"
    imported="${imported:-0}"
    if [[ "$imported" -gt 0 ]]; then
        mv "$tmp" "$registry" 2>/dev/null || { rm -f "$tmp"; printf '0\n'; return 0; }
        echo -e "${YELLOW}↺ Imported ${imported} legacy rules target(s) into ${registry}${RESET}" >&2
    else
        rm -f "$tmp"
    fi
    printf '%s\n' "$imported"
}

_ainish_rules_source_commit() {
    git -C "${REPO_DIR}" rev-parse HEAD 2>/dev/null || printf 'unknown\n'
}

_ainish_rules_source_agents_sha() {
    _calc_sha256 "${REPO_DIR}/AGENTS.md" 2>/dev/null | tr -d '[:space:]'
}

# Resolves this installation's CLI. SCRIPT_DIR is re-pointed at src/ by the
# sibling modules, so the launcher is always addressed through REPO_DIR/bin.
_ainish_rules_cli() {
    if [[ -x "${REPO_DIR}/bin/ainish-coder" ]]; then
        printf '%s\n' "${REPO_DIR}/bin/ainish-coder"
    else
        command -v ainish-coder 2>/dev/null || return 1
    fi
}

# Resolves the context engine for ML-DSA-65 signing and verification.
#
# This looked for a COMPILED binary and deliberately excluded the launcher, to avoid re-entering
# deployment. That reasoning is obsolete: the compiled engine was deleted 2026-11-19 and the launcher
# runs a short Python command, not a deploy. With no binary to find, every `--rules` manifest would go
# out UNSIGNED — a supply-chain regression introduced by a rename.
#
# Deliberately does NOT fall back to `command -v`: REPO_DIR is the installation doing the deploying,
# and signing with some OTHER installation's engine would stamp a manifest with a key this install
# does not own. If this install has no engine, that is the fact to report.
_ainish_context_bin() {
    if [[ -x "${REPO_DIR}/bin/ainish-context" ]]; then
        printf '%s\n' "${REPO_DIR}/bin/ainish-context"
        return 0
    fi
    return 1
}
_ainish_rules_host_path() {
    local path="$1"
    if command -v wslpath >/dev/null 2>&1; then
        wslpath -w -- "$path" 2>/dev/null || printf '%s\n' "$path"
    elif command -v cygpath >/dev/null 2>&1; then
        cygpath -w -- "$path" 2>/dev/null || printf '%s\n' "$path"
    else
        printf '%s\n' "$path"
    fi
}

_ainish_rules_sign_arg() {
    local rag="$1" path="$2"
    case "$rag" in
        *.exe) _ainish_rules_host_path "$path" ;;
        *) printf '%s\n' "$path" ;;
    esac
}

# Signs a deployed manifest with FIPS 204 ML-DSA-65; deployment fails if signing
# or the verifier is unavailable.
# A signer that stalls must never hang a deploy or a fleet sync: bound it with
# timeout where the platform provides one.
#
# stdin is detached on every path. Under WSL the Windows .exe is launched via
# /init, which reads inherited stdin; when this runs in a non-foreground process
# group (routinely — deployment, git hooks, command substitutions) that read
# raises SIGTTIN and the child STOPS. A stopped child stops `timeout` with it,
# so without this redirect the bound below is unenforceable and the deploy hangs.
_ainish_rules_sign_manifest() {
    local manifest="$1"
    local rag
    rag="$(_ainish_context_bin)" || {
        printf 'ainish-context is required to sign %s\n' "$manifest" >&2
        return 1
    }
    local sign_target
    sign_target="$(_ainish_rules_sign_arg "$rag" "$manifest")"
    if command -v timeout >/dev/null 2>&1; then
        (cd "${REPO_DIR}" && timeout 20 "$rag" audit sign "$sign_target" </dev/null >/dev/null 2>&1)
    else
        local python
        python="$(ainish_python 2>/dev/null || true)"
        [[ -n "$python" ]] || {
            printf 'A working Python 3 interpreter is required for portable signing timeouts\n' >&2
            return 1
        }
        (
            cd "${REPO_DIR}" || exit 1
            "$python" -c '
import subprocess
import sys
try:
    completed = subprocess.run(sys.argv[1:], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=20)
except subprocess.TimeoutExpired:
    raise SystemExit(124)
raise SystemExit(completed.returncode)
' "$rag" audit sign "$sign_target"
        )
    fi
}

# Verifies a deployed manifest's detached signature envelope with the source trust
# anchor. A matching digest alone is not a signature and is never accepted.
_ainish_rules_verify_manifest_sig() {
    local manifest="$1"
    local sig="${manifest%.json}.sig"
    [[ -f "$manifest" ]] || { printf 'MISSING_MANIFEST\n'; return 1; }
    [[ -f "$sig" ]] || { printf 'MISSING_SIG\n'; return 1; }
    local rag python
    rag="$(_ainish_context_bin)" || { printf 'NO_VERIFIER\n'; return 1; }
    # Verify the MANIFEST, not its directory. This used to pass `$(dirname "$manifest")`,
    # so `audit verify` swept every receipt in .agents/ and any unrelated stale or
    # differently-keyed receipt failed the whole rules deploy. At a home directory (where
    # .agents/ also holds mcp-settings, a skill lock, and contract history) that made
    # `ainish-coder --rules ~` impossible to complete even when the manifest was fine.
    # A rules deploy is answerable only for the artifact it just wrote.
    local verify_target
    verify_target="$(_ainish_rules_sign_arg "$rag" "$manifest")"
    if command -v timeout >/dev/null 2>&1; then
        if (cd "${REPO_DIR}" && timeout 20 "$rag" audit verify --path "$verify_target" </dev/null >/dev/null 2>&1); then
            printf 'VERIFIED\n'
            return 0
        fi
    else
        python="$(ainish_python 2>/dev/null || true)"
        if [[ -n "$python" ]] && (
            cd "${REPO_DIR}" || exit 1
            "$python" -c '
import subprocess
import sys
try:
    completed = subprocess.run(sys.argv[1:], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=20)
except subprocess.TimeoutExpired:
    raise SystemExit(124)
raise SystemExit(completed.returncode)
' "$rag" audit verify --path "$verify_target"
        ); then
            printf 'VERIFIED\n'
            return 0
        fi
    fi
    printf 'INVALID_SIGNATURE\n'
    return 1
}

_ainish_rules_reject_symlinked_layout() {
    local target_dir="$1"
    [[ -L "${target_dir}/.agents" ]] && {
        printf 'Refusing symlinked target path: %s/.agents\n' "$target_dir" >&2
        return 1
    }
    [[ -L "${target_dir}/.agents/bin" ]] && {
        printf 'Refusing symlinked target path: %s/.agents/bin\n' "$target_dir" >&2
        return 1
    }
    return 0
}

_ainish_rules_install_hook_block() {
    local hook="$1"
    local block="$2"
    # The start marker of THIS block, read from its own first line. It used to compare every block
    # against `_AINISH_RULES_HOOK_START` (the rules-sync marker), so a DIFFERENT block appended to a
    # hook was never recognised on the next run and simply got appended again — one checkout
    # accumulated 12 duplicate identity-guard blocks. Reading the marker from the block itself makes
    # installation idempotent for any block, without a second parameter to keep in sync.
    local start_marker end_marker
    start_marker="$(printf '%s' "$block" | head -1)"
    end_marker="$(printf '%s' "$block" | tail -1)"
    mkdir -p "$(dirname "$hook")" 2>/dev/null || return 1

    if [[ ! -f "$hook" ]]; then
        printf '#!/bin/sh\n\n%s\n' "$block" > "$hook"
    elif grep -qF "$start_marker" "$hook" 2>/dev/null; then
        local tmp="${hook}.tmp.$$"
        BLOCK="$block" START="$start_marker" END="$end_marker" \
            awk '
                $0 == ENVIRON["START"] { inblock=1; printf "%s\n", ENVIRON["BLOCK"]; next }
                $0 == ENVIRON["END"]   { inblock=0; next }
                !inblock
            ' "$hook" > "$tmp" && mv "$tmp" "$hook"
    else
        # Append so existing hook logic (Husky, lefthook, etc.) is preserved.
        printf '\n%s\n' "$block" >> "$hook"
    fi
    chmod 755 "$hook" 2>/dev/null || chmod +x "$hook" 2>/dev/null || true
    return 0
}

# Writes the portable refresher that every deployed repo runs from its git hooks.
_ainish_rules_write_sync_script() {
    local target_dir="$1"
    local bin_dir="${target_dir}/.agents/bin"
    local script="${bin_dir}/ainish-rules-sync"
    _ainish_rules_reject_symlinked_layout "$target_dir" || return 1
    mkdir -p "$bin_dir" 2>/dev/null || return 1

    cat > "$script" <<'AINISH_RULES_SYNC_EOF'
#!/bin/sh
# Managed by ainish-coder. Refreshes this repository's agent rules when the
# ainish-coder source contract advances. Safe no-op when already current.
set -u
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." 2>/dev/null && pwd) || exit 0
# Safe no-op when fired via shared common-dir hooks inside a disposable linked git worktree.
_gd=$(git -C "$ROOT" rev-parse --git-dir 2>/dev/null || true)
_gcd=$(git -C "$ROOT" rev-parse --git-common-dir 2>/dev/null || true)
if [ -n "$_gd" ] && [ -n "$_gcd" ]; then
    _gd_r=$(CDPATH= cd -- "$ROOT" && CDPATH= cd -- "$_gd" 2>/dev/null && pwd || printf '%s' "$_gd")
    _gcd_r=$(CDPATH= cd -- "$ROOT" && CDPATH= cd -- "$_gcd" 2>/dev/null && pwd || printf '%s' "$_gcd")
    [ "$_gd_r" != "$_gcd_r" ] && exit 0
fi
MANIFEST="$ROOT/.agents/ainish-deploy.json"
LOG="$ROOT/.agents/ainish-sync.log"
QUIET=0
[ "${1:-}" = "--quiet" ] && QUIET=1
[ -f "$MANIFEST" ] || exit 0

field() {
    sed -n "s/^[[:space:]]*\"$1\":[[:space:]]*\"\([^\"]*\)\".*/\1/p" "$MANIFEST" 2>/dev/null | head -n 1
}

SRC=$(field source_repo)
DEPLOYED_COMMIT=$(field source_commit)
DEPLOYED_SHA=$(field source_agents_sha256)
DEPLOYED_PACK=$(field source_pack_sha256)
DEPLOYED_MANDATORY=$(field source_mandatory_skills_sha256)
DEPLOYED_JOBS=$(field source_jobs_sha256)
DEPLOYED_OPSEC=$(field source_opsec_ci_sha256)
if [ -z "$SRC" ]; then
    if [ "${AINISH_RULES_SYNC_STRICT:-0}" = "1" ]; then
        printf '[ainish-rules-sync] missing source_repo in %s\n' "$MANIFEST" >&2
        exit 1
    fi
    exit 0
fi

# Resolve source_repo across macOS/Linux, WSL (/mnt/<drv>/...), Git Bash (/<drv>/...),
# and Windows drive paths (<Drv>:/... or <Drv>:\...) so a manifest written from one
# Windows environment still refreshes cleanly when invoked from the sibling shell.
resolve_src() {
    cand="$1"
    if [ -n "$cand" ] && [ -d "$cand" ]; then
        printf '%s\n' "$cand"
        return 0
    fi
    case "$cand" in
        /mnt/[A-Za-z]/*)
            drv=$(printf '%s' "$cand" | sed 's|^/mnt/\([A-Za-z]\)/.*|\1|' | tr 'A-Z' 'a-z')
            rest=$(printf '%s' "$cand" | sed 's|^/mnt/[A-Za-z]/||')
            if [ -d "/$drv/$rest" ]; then
                printf '/%s/%s\n' "$drv" "$rest"
                return 0
            fi
            ;;
        /[A-Za-z]/*)
            drv=$(printf '%s' "$cand" | sed 's|^/\([A-Za-z]\)/.*|\1|' | tr 'A-Z' 'a-z')
            rest=$(printf '%s' "$cand" | sed 's|^/[A-Za-z]/||')
            if [ -d "/mnt/$drv/$rest" ]; then
                printf '/mnt/%s/%s\n' "$drv" "$rest"
                return 0
            fi
            ;;
        [A-Za-z]:/*|[A-Za-z]:\\*)
            norm=$(printf '%s' "$cand" | tr '\\' '/')
            drv=$(printf '%s' "$norm" | sed 's|^\([A-Za-z]\):/.*|\1|' | tr 'A-Z' 'a-z')
            rest=$(printf '%s' "$norm" | sed 's|^[A-Za-z]:/||')
            if [ -d "/mnt/$drv/$rest" ]; then
                printf '/mnt/%s/%s\n' "$drv" "$rest"
                return 0
            fi
            if [ -d "/$drv/$rest" ]; then
                printf '/%s/%s\n' "$drv" "$rest"
                return 0
            fi
            ;;
    esac
    if [ -n "${AINISH_SOURCE_REPO:-}" ] && [ -d "${AINISH_SOURCE_REPO}" ]; then
        printf '%s\n' "${AINISH_SOURCE_REPO}"
        return 0
    fi
    printf '%s\n' "$cand"
    return 1
}

SRC=$(resolve_src "$SRC" || true)

CUR_SHA=""
sha_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" 2>/dev/null | awk '{print $1}' | tr 'A-F' 'a-f'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" 2>/dev/null | awk '{print $1}' | tr 'A-F' 'a-f'
    elif command -v openssl >/dev/null 2>&1; then
        openssl dgst -sha256 "$1" 2>/dev/null | awk '{print $NF}' | tr 'A-F' 'a-f'
    fi
}

# Digest of a directory tree, mirroring the source's pack digest. Used so a skill-pack
# edit (not just an AGENTS.md edit) is still seen as a real change.
sha_dir() {
    [ -d "$1" ] || return 0
    local tmp
    tmp="$(mktemp "${TMPDIR:-/tmp}/ainish-pack.XXXXXX" 2>/dev/null)" || return 0
    (cd "$1" 2>/dev/null && find . -type f | LC_ALL=C sort | while IFS= read -r f; do
        printf '%s  %s\n' "$(sha_of "$f")" "$f"
    done) > "$tmp" 2>/dev/null
    sha_of "$tmp"
    rm -f "$tmp"
}

# Mandatory skill names derived from source _skill_mandatory() so adding or
# updating any mandatory pack (e.g. ainish-security, pqc-secrets) triggers refresh.
mandatory_packs() {
    if [ -f "$SRC/src/skills_selection.sh" ]; then
        sed -n '/^_skill_mandatory()/,/^}/s/^[[:space:]]*\([a-zA-Z0-9_|-]*\))[[:space:]]*return 0.*/\1/p' "$SRC/src/skills_selection.sh" 2>/dev/null \
            | tr '|' '\n' | LC_ALL=C sort -u
    else
        printf '%s\n' ainish-security pqc-secrets
    fi
}

sha_mandatory() {
    [ -d "$1" ] || return 0
    local tmp p
    tmp="$(mktemp "${TMPDIR:-/tmp}/ainish-mandatory.XXXXXX" 2>/dev/null)" || return 0
    mandatory_packs | while IFS= read -r p; do
        [ -n "$p" ] || continue
        [ -d "$1/$p" ] || continue
        (cd "$1/$p" 2>/dev/null && find . -type f | LC_ALL=C sort | while IFS= read -r f; do
            printf '%s  %s/%s\n' "$(sha_of "$f")" "$p" "${f#./}"
        done)
    done > "$tmp" 2>/dev/null
    if [ -s "$tmp" ]; then
        sha_of "$tmp"
    fi
    rm -f "$tmp"
}

# Digest of the five MANAGED reference job files, computed byte-identically to the
# source-side _ainish_rules_jobs_digest so the staleness test can compare directly. Only
# these files are managed; a target's own job records never move this digest.
sha_jobs() {
    [ -d "$1" ] || return 0
    local tmp f
    tmp="$(mktemp "${TMPDIR:-/tmp}/ainish-jobs.XXXXXX" 2>/dev/null)" || return 0
    for f in _template.md llms.txt consolidate-record.md learn-harness.md sync-fleet.md; do
        [ -f "$1/$f" ] || continue
        printf '%s  %s\n' "$(sha_of "$1/$f")" "$f" >> "$tmp"
    done
    if [ -s "$tmp" ]; then
        sha_of "$tmp"
    fi
    rm -f "$tmp"
}

sha_opsec() {
    [ -d "$1" ] || return 0
    local tmp f
    tmp="$(mktemp "${TMPDIR:-/tmp}/ainish-opsec.XXXXXX" 2>/dev/null)" || return 0
    (
        cd "$1" 2>/dev/null || exit 0
        for f in config/opsec-rules.json config/gitleaks.dist.toml bin/security_gate.py .github/workflows/opsec-pr-gate.yml .github/workflows/opsec-pr-crawler.yml .github/workflows/security-supply-chain.yml .github/workflows/security-provenance-and-posture.yml; do
            [ -f "$f" ] && printf '%s  %s\n' "$(sha_of "$f")" "$f"
        done
        if [ -d scripts/opsec ]; then
            find scripts/opsec -type f | LC_ALL=C sort | while IFS= read -r f; do
                printf '%s  %s\n' "$(sha_of "$f")" "$f"
            done
        fi
    ) > "$tmp" 2>/dev/null
    if [ -s "$tmp" ]; then
        sha_of "$tmp"
    fi
    rm -f "$tmp"
}

CURRENT_COMMIT=""
if command -v git >/dev/null 2>&1; then
    # git -C resolves both a normal checkout and a worktree (where .git is a file).
    CURRENT_COMMIT=$(git -C "$SRC" rev-parse HEAD 2>/dev/null || true)
fi

# Content, not commit SHA, decides staleness: a commit that did not change the deployed
# bytes must not redeploy and re-sign the whole fleet. Commit equality is only a fallback
# for manifests written before content hashes were recorded.
UP_TO_DATE=0
if [ -f "$SRC/AGENTS.md" ] && [ -n "$DEPLOYED_SHA" ]; then
    CUR_SHA=$(sha_of "$SRC/AGENTS.md")
    CUR_PACK=$(sha_dir "$SRC/skills-to-distribute/skills/pqc-secrets")
    CUR_JOBS=$(sha_jobs "$SRC/.agents/jobs")
    # NOTE: the staleness test deliberately hashes only the SOURCE. It cannot look at the
    # target: a target that forked a managed file (goal-first-trillion) would differ
    # forever and re-deploy + re-sign on every hook. Managed drift is therefore repaired
    # when a SOURCE change triggers a deploy, not on target-side change alone.
    CUR_MANDATORY=$(sha_mandatory "$SRC/skills-to-distribute/skills")
    CUR_OPSEC=$(sha_opsec "$SRC")
    if [ -n "$CUR_SHA" ] && [ "$CUR_SHA" = "$DEPLOYED_SHA" ] && \
       { [ -z "$DEPLOYED_PACK" ] || { [ -n "$CUR_PACK" ] && [ "$CUR_PACK" = "$DEPLOYED_PACK" ]; }; } && \
       { [ -z "$CUR_MANDATORY" ] || { [ -n "$DEPLOYED_MANDATORY" ] && [ "$CUR_MANDATORY" = "$DEPLOYED_MANDATORY" ]; }; } && \
       { [ -z "$DEPLOYED_JOBS" ] || { [ -n "$CUR_JOBS" ] && [ "$CUR_JOBS" = "$DEPLOYED_JOBS" ]; }; } && \
       { [ -z "$CUR_OPSEC" ] || { [ -n "$DEPLOYED_OPSEC" ] && [ "$CUR_OPSEC" = "$DEPLOYED_OPSEC" ]; }; }; then
        UP_TO_DATE=1
    fi
elif [ -n "$CURRENT_COMMIT" ] && [ "$CURRENT_COMMIT" = "$DEPLOYED_COMMIT" ]; then
    UP_TO_DATE=1
fi
[ "$UP_TO_DATE" = "1" ] && exit 0

CLI="$SRC/bin/ainish-coder"
[ -x "$CLI" ] || CLI=$(command -v ainish-coder 2>/dev/null || true)
if [ -z "$CLI" ]; then
    if [ "${AINISH_RULES_SYNC_STRICT:-0}" = "1" ]; then
        printf '[ainish-rules-sync] source CLI unavailable for %s (source_repo=%s)\n' "$ROOT" "$SRC" >&2
        exit 1
    fi
    exit 0
fi

LOCK="$ROOT/.agents/.rules-sync.lock"
# Directory lock: mkdir is atomic. A run killed before its EXIT trap leaves the
# lock behind, so a lock older than 15 minutes is reclaimed once — otherwise one
# crash would disable auto-sync for this repository forever.
if ! mkdir "$LOCK" 2>/dev/null; then
    if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +15 2>/dev/null)" ]; then
        rm -rf "$LOCK" 2>/dev/null || true
        mkdir "$LOCK" 2>/dev/null || exit 0
    else
        exit 0
    fi
fi
# rm -rf, not rmdir: macOS refuses rmdir on directories carrying the
# com.apple.provenance xattr (EPERM) even for the owner.
trap 'rm -rf "$LOCK" 2>/dev/null || true' EXIT INT TERM HUP

[ "$QUIET" = "1" ] || printf '[ainish-rules-sync] refreshing rules from %s\n' "$SRC"
# Exit non-zero on failure so `--rules-sync --all` can report a truthful fleet
# state; the git hooks that call this refresher already append `|| true`, so a
# failed refresh never blocks a commit or merge.
if AINISH_RULES_SYNC_ACTIVE=1 "$CLI" --rules "$ROOT" --headless -y </dev/null >>"$LOG" 2>&1; then
    [ "$QUIET" = "1" ] || printf '[ainish-rules-sync] rules refreshed\n'
    exit 0
fi
printf '[ainish-rules-sync] refresh failed; see %s\n' "$LOG" >&2
exit 1
AINISH_RULES_SYNC_EOF

    chmod 755 "$script" 2>/dev/null || chmod +x "$script" 2>/dev/null || true
    return 0
}

# Digest of the distributed PQC skill pack. Mirrors _pqc_pack_sha when the
# distribution module is loaded (it normally is); the fallback keeps manifest
# writing self-contained for the rules path.
_ainish_rules_pack_digest() {
    local dir="${REPO_DIR}/${AINISH_SKILLS_SOURCE_REL:-skills-to-distribute/skills}/pqc-secrets"
    [[ -d "$dir" ]] || return 1
    if declare -F _pqc_pack_sha >/dev/null 2>&1; then
        _pqc_pack_sha "$dir" 2>/dev/null && return 0
    fi
    local tmp
    tmp="$(mktemp "${TMPDIR:-/tmp}/ainish-pack.XXXXXX" 2>/dev/null)" || return 1
    (
        cd "$dir" || exit 1
        find . -type f | LC_ALL=C sort | while IFS= read -r file; do
            printf '%s  %s\n' \
                "$(_calc_sha256 "$file" 2>/dev/null | tr -d '[:space:]' | tr 'A-F' 'a-f')" \
                "$file"
        done
    ) > "$tmp" 2>/dev/null
    _calc_sha256 "$tmp" 2>/dev/null | tr -d '[:space:]' | tr 'A-F' 'a-f'
    rm -f "$tmp"
}

# Digest across ALL mandatory skill packs (_skill_mandatory in skills_selection.sh),
# complementing source_pack_sha256 (which pins pqc-secrets specifically for PQC
# attestation). Ensures adding or updating any mandatory skill (e.g. ainish-security)
# marks enrolled targets STALE and triggers refresh.
# Digest over the five managed reference job files. Only these are managed, so a
# target's own job records never move the digest and never get clobbered.
_ainish_rules_jobs_digest() {
    local jobs_dir="$1/.agents/jobs"  # $1 is a repo root
    [[ -d "$jobs_dir" ]] || return 0
    local f tmp
    tmp="$(mktemp "${TMPDIR:-/tmp}/ainish-jobs.XXXXXX" 2>/dev/null)" || return 0
    for f in _template.md llms.txt consolidate-record.md learn-harness.md sync-fleet.md; do
        [[ -f "$jobs_dir/$f" ]] || continue
        printf '%s  %s\n' \
            "$(_calc_sha256 "$jobs_dir/$f" 2>/dev/null | tr -d '[:space:]' | tr 'A-F' 'a-f')" \
            "$f" >> "$tmp"
    done
    if [[ -s "$tmp" ]]; then
        _calc_sha256 "$tmp" 2>/dev/null | tr -d '[:space:]' | tr 'A-F' 'a-f'
    fi
    rm -f "$tmp"
}

_ainish_rules_mandatory_skills_digest() {
    local root="${REPO_DIR}/${AINISH_SKILLS_SOURCE_REL:-skills-to-distribute/skills}"
    [[ -d "$root" ]] || return 1
    local packs=""
    if declare -F _skills_mandatory_names >/dev/null 2>&1; then
        packs="$(_skills_mandatory_names 2>/dev/null | LC_ALL=C sort -u)"
    fi
    if [[ -z "$packs" && -f "${REPO_DIR}/src/skills_selection.sh" ]]; then
        packs="$(sed -n '/^_skill_mandatory()/,/^}/s/^[[:space:]]*\([a-zA-Z0-9_|-]*\))[[:space:]]*return 0.*/\1/p' "${REPO_DIR}/src/skills_selection.sh" 2>/dev/null | tr '|' '\n' | LC_ALL=C sort -u)"
    fi
    if [[ -z "$packs" ]]; then
        packs="$(printf '%s\n' ainish-security pqc-secrets)"
    fi
    [[ -n "$packs" ]] || return 1
    local tmp p
    tmp="$(mktemp "${TMPDIR:-/tmp}/ainish-mandatory.XXXXXX" 2>/dev/null)" || return 1
    while IFS= read -r p; do
        [[ -n "$p" && -d "${root}/${p}" ]] || continue
        (
            cd "${root}/${p}" || exit 1
            find . -type f | LC_ALL=C sort | while IFS= read -r file; do
                printf '%s  %s/%s\n' \
                    "$(_calc_sha256 "$file" 2>/dev/null | tr -d '[:space:]' | tr 'A-F' 'a-f')" \
                    "$p" "${file#./}"
            done
        )
    done <<< "$packs" > "$tmp" 2>/dev/null
    if [[ -s "$tmp" ]]; then
        _calc_sha256 "$tmp" 2>/dev/null | tr -d '[:space:]' | tr 'A-F' 'a-f'
    fi
    rm -f "$tmp"
}

# Digest across the distributed OpSec PR CI bundle (rules, gitleaks template,
# workflows, and scripts/opsec). Mirrors sha_opsec() in ainish-rules-sync so
# updating PR/CI security rules marks enrolled targets STALE and triggers refresh.
_ainish_rules_opsec_ci_digest() {
    [[ -d "${REPO_DIR}" ]] || return 1
    local tmp f
    tmp="$(mktemp "${TMPDIR:-/tmp}/ainish-opsec.XXXXXX" 2>/dev/null)" || return 1
    (
        cd "${REPO_DIR}" || exit 1
        for f in config/opsec-rules.json config/gitleaks.dist.toml bin/security_gate.py .github/workflows/opsec-pr-gate.yml .github/workflows/opsec-pr-crawler.yml .github/workflows/security-supply-chain.yml .github/workflows/security-provenance-and-posture.yml; do
            [[ -f "$f" ]] && printf '%s  %s\n' \
                "$(_calc_sha256 "$f" 2>/dev/null | tr -d '[:space:]' | tr 'A-F' 'a-f')" \
                "$f"
        done
        if [[ -d scripts/opsec ]]; then
            find scripts/opsec -type f | LC_ALL=C sort | while IFS= read -r f; do
                printf '%s  %s\n' \
                    "$(_calc_sha256 "$f" 2>/dev/null | tr -d '[:space:]' | tr 'A-F' 'a-f')" \
                    "$f"
            done
        fi
    ) > "$tmp" 2>/dev/null
    if [[ -s "$tmp" ]]; then
        _calc_sha256 "$tmp" 2>/dev/null | tr -d '[:space:]' | tr 'A-F' 'a-f'
    fi
    rm -f "$tmp"
}

_ainish_rules_manifest_write() {
    local target_dir="$1"
    local manifest="${target_dir}/.agents/ainish-deploy.json"
    local source_repo="$2"
    local source_commit="$3"
    local source_sha="$4"
    local source_pack_sha source_mandatory_sha source_jobs_sha source_opsec_sha
    source_pack_sha="$(_ainish_rules_pack_digest 2>/dev/null || true)"
    source_mandatory_sha="$(_ainish_rules_mandatory_skills_digest 2>/dev/null || true)"
    source_jobs_sha="$(_ainish_rules_jobs_digest "${REPO_DIR}" 2>/dev/null || true)"
    source_opsec_sha="$(_ainish_rules_opsec_ci_digest 2>/dev/null || true)"
    local source_repo_json source_commit_json source_sha_json source_pack_sha_json source_mandatory_sha_json source_jobs_sha_json source_opsec_sha_json
    source_repo_json="$(_ainish_rules_json_escape "$source_repo")"
    source_commit_json="$(_ainish_rules_json_escape "$source_commit")"
    source_sha_json="$(_ainish_rules_json_escape "$source_sha")"
    source_pack_sha_json="$(_ainish_rules_json_escape "$source_pack_sha")"
    source_mandatory_sha_json="$(_ainish_rules_json_escape "$source_mandatory_sha")"
    source_jobs_sha_json="$(_ainish_rules_json_escape "$source_jobs_sha")"
    source_opsec_sha_json="$(_ainish_rules_json_escape "$source_opsec_sha")"
    mkdir -p "$(dirname "$manifest")" 2>/dev/null || return 1

    cat > "$manifest" <<MANIFEST_EOF
{
  "format": "ainish-coder/rules-deploy/v1",
  "source_repo": "${source_repo_json}",
  "source_commit": "${source_commit_json}",
  "source_agents_sha256": "${source_sha_json}",
  "source_pack_sha256": "${source_pack_sha_json}",
  "source_mandatory_skills_sha256": "${source_mandatory_sha_json}",
  "source_jobs_sha256": "${source_jobs_sha_json}",
  "source_opsec_ci_sha256": "${source_opsec_sha_json}",
  "deployed_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "auto_sync": true,
  "managed_paths": [
    "AGENTS.md",
    "llms.txt",
    ".gitignore",
    ".gitleaks.toml",
    ".github/scripts/opsec",
    ".github/workflows/opsec-pr-gate.yml",
    ".github/workflows/opsec-pr-crawler.yml",
    ".agents/skills",
    ".agents/comms",
    ".agents/federation",
    ".agents/templates",
    ".agents/jobs/llms.txt",
    ".agents/jobs/_template.md",
    ".agents/jobs/consolidate-record.md",
    ".agents/jobs/learn-harness.md",
    ".agents/jobs/sync-fleet.md",
    ".agents/plans/llms.txt",
    ".agents/bin/ainish-rules-sync"
  ],
  "sync_script": ".agents/bin/ainish-rules-sync"
}
MANIFEST_EOF
    return 0
}

register_rules_target() {
    local target_dir="$1"
    if _ainish_is_ephemeral_target "$target_dir"; then
        return 0
    fi
    local registry
    registry="$(_ainish_rules_registry_file)" || return 0
    grep -qxF "$target_dir" "$registry" 2>/dev/null || printf '%s\n' "$target_dir" >> "$registry"
    return 0
}

list_rules_targets() {
    local registry
    _ainish_rules_migrate_legacy_registry >/dev/null 2>&1 || true
    registry="$(_ainish_rules_registry_file)" || return 0
    [[ -f "$registry" ]] && cat "$registry"
    return 0
}

# Echoes the hooks directory that owns this target. Empty when the target is not
# a git checkout, or is nested inside a larger repo — arming that enclosing repo
# would refresh every sibling project, so hooks stay there and fleet sync covers
# the nested target instead.
_ainish_rules_target_hooks_dir() {
    local target_dir="$1"
    local top target_real top_real
    top="$(git -C "$target_dir" rev-parse --show-toplevel 2>/dev/null || true)"
    [[ -n "$top" ]] || return 0
    target_real="$(cd -P "$target_dir" 2>/dev/null && pwd)" || target_real="$target_dir"
    top_real="$(cd -P "$top" 2>/dev/null && pwd)" || top_real="$top"
    [[ "$top_real" == "$target_real" ]] || return 0
    # Resolve through git rather than assuming `<root>/.git/hooks`: in a WORKTREE `.git` is a FILE
    # pointing at the per-worktree git dir, and git only ever runs hooks from the COMMON dir. The old
    # `${target_real}/.git/hooks` therefore named a path that does not exist in a worktree at all.
    local hooks
    hooks="$(git -C "$target_dir" rev-parse --git-path hooks 2>/dev/null || true)"
    if [[ -n "$hooks" ]]; then
        # --git-path may answer relatively; anchor it at the target so the caller's cwd cannot matter.
        case "$hooks" in
            /*) printf '%s\n' "$hooks" ;;
            *)  printf '%s\n' "${target_real}/${hooks}" ;;
        esac
        return 0
    fi
    printf '%s\n' "${target_real}/.git/hooks"
}

# Installs the target-side hooks (post-merge + post-checkout) that invoke the refresher.
# Copies the commit-identity tooling into a target repo's `.agents/bin/`.
#
# WHY COPIES AND NOT A REFERENCE:
# the hooks used to point at `${REPO_DIR}/scripts/...` — the install that DEPLOYED them. A target then
# broke the moment that path moved (a worktree removed, a reinstall elsewhere), and it could never
# receive a new harness entry: the table it ran belonged to another repository. Measured 2026-11-20, a
# `--rules` target received NO identity hooks at all. Copying makes the target self-contained and gives
# every `--rules` re-run a way to refresh the table, which is the whole point of keeping it data.
_ainish_rules_deploy_identity_scripts() {
    local target_dir="$1"
    local bin_dir="${target_dir}/.agents/bin"
    local s
    for s in harness-attribution.txt strip-harness-trailers.sh commit-identity-guard.sh; do
        [[ -f "${REPO_DIR}/scripts/${s}" ]] || {
            printf 'missing source file: scripts/%s\n' "$s" >&2
            return 1
        }
    done
    mkdir -p "$bin_dir" 2>/dev/null || return 1
    cp "${REPO_DIR}/scripts/harness-attribution.txt"        "${bin_dir}/harness-attribution.txt"        || return 1
    cp "${REPO_DIR}/scripts/strip-harness-trailers.sh"      "${bin_dir}/strip-harness-trailers.sh"      || return 1
    cp "${REPO_DIR}/scripts/commit-identity-guard.sh"       "${bin_dir}/commit-identity-guard.sh"       || return 1
    # The table is DATA (0644); the two scripts are EXECUTABLE. A hook that cannot execute its script
    # fails silently, which is how the trailer strip looked installed and did nothing.
    chmod 0644 "${bin_dir}/harness-attribution.txt" 2>/dev/null || true
    chmod 0755 "${bin_dir}/strip-harness-trailers.sh" "${bin_dir}/commit-identity-guard.sh" 2>/dev/null || true
    return 0
}

# Context tooling is deterministic (zero LLM calls, no Hermes/pi host profiles required).

install_rules_sync_hooks() {
    local target_dir="$1"
    local hooks_dir
    hooks_dir="$(_ainish_rules_target_hooks_dir "$target_dir")"
    if [[ -z "$hooks_dir" ]]; then
        local top
        top="$(git -C "$target_dir" rev-parse --show-toplevel 2>/dev/null || true)"
        if [[ -n "$top" ]]; then
            echo -e "${YELLOW}⚠ ${target_dir} is nested in ${top}; hooks stay at that repo root — fleet sync covers it${RESET}"
        else
            echo -e "${YELLOW}⚠ ${target_dir} is not a git checkout — auto-sync hooks not installed${RESET}"
        fi
        return 0
    fi
    [[ -L "$hooks_dir" ]] && {
        printf 'Refusing symlinked hooks directory: %s\n' "$hooks_dir" >&2
        return 1
    }
    local block
    block="$(cat <<'HOOK_BLOCK'
# --- AINISH-CODER RULES SYNC START ---
# Refresh ainish-coder-managed rules when the source contract advanced.
if [ "${AINISH_RULES_SYNC_ACTIVE:-0}" != "1" ] && [ -x ".agents/bin/ainish-rules-sync" ]; then
    AINISH_RULES_SYNC_ACTIVE=1 sh ".agents/bin/ainish-rules-sync" --quiet >/dev/null 2>&1 || true
fi
# --- AINISH-CODER RULES SYNC END ---
HOOK_BLOCK
)"
    _ainish_rules_install_hook_block "${hooks_dir}/post-merge" "$block" || true
    _ainish_rules_install_hook_block "${hooks_dir}/post-checkout" "$block" || true

    # ── commit identity ────────────────────────────────────────────────────
    # Deployed the same way this repository runs them, and for the same reason: a repo that ships
    # `AGENTS.md` rule 4 ("the operator is the only author") must have the tooling that makes it true.
    # Without this, every commit a target repo generates carries whatever trailer its harness appends.
    #
    # Both blocks reference `.agents/bin/`, RELATIVE to the target, so the target runs its own copies.
    # An absolute path to the deploying install would break as soon as that install moved.
    _ainish_rules_deploy_identity_scripts "$target_dir" || {
        print_warning "Could not copy the commit-identity tools into ${target_dir}/.agents/bin"
    }
    _ainish_rules_install_hook_block "${hooks_dir}/commit-msg" \
"# --- AINISH-CODER IDENTITY STRIP START ---
# Remove tool self-attribution before the commit object exists (AGENTS.md rule 4).
if [ -x .agents/bin/strip-harness-trailers.sh ]; then
    .agents/bin/strip-harness-trailers.sh \"\$1\" || true
fi
# --- AINISH-CODER IDENTITY STRIP END ---" || true
    _ainish_rules_install_hook_block "${hooks_dir}/post-commit" \
"# --- AINISH-CODER IDENTITY GUARD START ---
# Re-author a commit whose author is a harness, re-signing it (AGENTS.md rule 4).
if [ \"\${AINISH_IDENTITY_GUARD_ACTIVE:-0}\" != \"1\" ] && [ -x .agents/bin/commit-identity-guard.sh ]; then
    AINISH_IDENTITY_GUARD=on .agents/bin/commit-identity-guard.sh >/dev/null 2>&1 || true
fi
# --- AINISH-CODER IDENTITY GUARD END ---" || true
    return 0
}

# Root-side hooks: every root commit/merge refreshes all registered targets.
install_root_rules_sync_hook() {
    [[ -d "${REPO_DIR}/.git" ]] || return 0
    local hooks_dir="${REPO_DIR}/.git/hooks"
    [[ -L "$hooks_dir" ]] && {
        printf 'Refusing symlinked hooks directory: %s\n' "$hooks_dir" >&2
        return 1
    }
    local block
    block="$(cat <<'ROOT_HOOK_BLOCK'
# --- AINISH-CODER RULES SYNC START ---
if [ "${AINISH_RULES_SYNC_ACTIVE:-0}" != "1" ] && [ -x REPO_CLI_PLACEHOLDER ]; then
    # Fast path: a commit that touched no managed rules content cannot make any target stale.
    # Without this guard every commit re-signed and rewrote all registered repos, which made
    # ordinary development and every agent commit wait on the whole fleet.
    if git diff-tree --no-commit-id --name-only -r -m HEAD 2>/dev/null \
        | grep -qE '(^|/)(AGENTS\.md|llms\.txt|\.gitignore)$|(^|/)\.agents/(skills|comms|templates|plans|bin)/|(^|/)\.agents/jobs/(_template|llms|consolidate-record|learn-harness|sync-fleet)\.(md|txt)$|(^|/)skills-to-distribute/skills/|(^|/)scripts/opsec/|(^|/)bin/security_gate\.py$|(^|/)config/(opsec-rules\.json|gitleaks\.dist\.toml)$|(^|/)\.github/workflows/(opsec-pr-|security-)|(^|/)src/templates/governance/'; then
        AINISH_RULES_SYNC_ACTIVE=1 REPO_CLI_PLACEHOLDER --rules-sync --all --quiet >/dev/null 2>&1 || true
    fi
fi
# --- AINISH-CODER RULES SYNC END ---
ROOT_HOOK_BLOCK
)"
    local quoted_cli
    printf -v quoted_cli "'%s'" "$(printf '%s' "${REPO_DIR}/bin/ainish-coder" | sed "s/'/'\\\\''/g")"
    block="${block//REPO_CLI_PLACEHOLDER/$quoted_cli}"
    local quoted_cli_guard
    printf -v quoted_cli_guard "'%s'" "$(printf '%s' "${REPO_DIR}/scripts/commit-identity-guard.sh" | sed "s/'/'\\\\''/g")"
    local already_armed=false
    if [[ -f "${hooks_dir}/post-commit" ]] && grep -qF "$_AINISH_RULES_HOOK_START" "${hooks_dir}/post-commit" 2>/dev/null; then
        already_armed=true
    fi
    _ainish_rules_install_hook_block "${hooks_dir}/post-commit" "$block" || true
    _ainish_rules_install_hook_block "${hooks_dir}/post-merge" "$block" || true
    # Second, independent block: a harness that forced its own authorship gets corrected to
    # "Nanoboozhoo embodied by: <harness>" instead of shipping claude/cursor/... as the author.
    #
    # This block only fixes the AUTHOR, and it has to amend to do it. Attribution TRAILERS
    # (`Co-authored-by: Cursor <...>`) are removed earlier, in commit-msg, where editing the message
    # costs nothing and cannot lose a signature. Deploying only this block is what let 82 commits in
    # this repository keep a Cursor trailer beside an already-correct author.
    local quoted_stripper
    printf -v quoted_stripper "'%s'" "$(printf '%s' "${REPO_DIR}/scripts/strip-harness-trailers.sh" | sed "s/'/'\\\\''/g")"
    local strip_block
    strip_block="$(cat <<STRIP_BLOCK
# --- AINISH-CODER IDENTITY STRIP START ---
if [ -x ${quoted_stripper} ]; then
    ${quoted_stripper} "\$1" || true
fi
# --- AINISH-CODER IDENTITY STRIP END ---
STRIP_BLOCK
)"
    _ainish_rules_install_hook_block "${hooks_dir}/commit-msg" "$strip_block" || true
    local guard_block
    guard_block="$(cat <<GUARD_BLOCK
# --- AINISH-CODER IDENTITY GUARD START ---
if [ "\${AINISH_IDENTITY_GUARD_ACTIVE:-0}" != "1" ] && [ -x ${quoted_cli_guard} ]; then
    AINISH_IDENTITY_GUARD=on ${quoted_cli_guard} >/dev/null 2>&1 || true
fi
# --- AINISH-CODER IDENTITY GUARD END ---
GUARD_BLOCK
)"
    _ainish_rules_install_hook_block "${hooks_dir}/post-commit" "$guard_block" || true
    [[ "$already_armed" == "true" ]] || echo -e "${GREEN}✓ Root auto-sync hooks installed (post-commit, post-merge)${RESET}"
    return 0
}

# _ainish_rules_require_signer — preflight: prove a signer exists before any
# deployment artifact is written.
#
# Deployment provenance is ML-DSA-65 signed, and that is enforced rather than
# optional. The compiled engine is a gitignored build artifact, so a fresh
# clone has no signer at all. Checking here — instead of discovering it after
# the manifest is written — means a clone fails cleanly, with instructions, and
# never leaves a signed-expectation manifest without its signature behind.
# _ainish_rules_anchor_mismatch — prints "signer|anchor" when this machine's signing key
# differs from the committed trust anchor, and nothing when they agree.
#
# Read-only and advisory: it never rotates the anchor or fails a deploy. A trust-root change
# must be a deliberate, reviewed act, not a side effect of `--rules`.
_ainish_rules_anchor_mismatch() {
    local rag
    rag="$(_ainish_context_bin)" || return 0
    # The engine resolves its anchor relative to the repo it runs in, so run it in REPO_DIR.
    ( cd "${REPO_DIR}" 2>/dev/null && "$rag" audit anchor-check 2>/dev/null ) || return 0
}

_ainish_rules_require_signer() {
    local rag
    if rag="$(_ainish_context_bin)"; then
        printf '%s\n' "$rag"
        return 0
    fi
    print_error "No context engine found — deploy provenance cannot be signed."
    echo "  Rules content deploys fine, but this run would leave an UNSIGNED manifest," >&2
    echo "  so it is refused rather than half-applied. The engine is Python and ships with" >&2
    echo "  this repository; what is missing is a usable interpreter or the launcher:" >&2
    echo "" >&2
    echo "    ls -l ${REPO_DIR}/bin/ainish-context" >&2
    echo "    command -v uv || python3 --version" >&2
    echo "" >&2
    echo "  Then re-run 'ainish-coder --rules <dir>' and verify with: ainish-coder --rules-status" >&2
    return 1
}

# _ainish_is_linked_worktree <dir> — returns 0 when <dir> is a linked git worktree
# (not the canonical main checkout). Placed below line 750 to keep bench-context.py
# line-range anchors for deploy_rules_sync.sh intact.
_ainish_is_linked_worktree() {
    local d="${1:-}"
    [[ -d "$d" ]] || return 1
    case "$d" in
        */.worktrees/*|*/ainish-coder/worktrees/*) return 0 ;;
    esac
    local gd gcd gd_r gcd_r
    gd="$(git -C "$d" rev-parse --git-dir 2>/dev/null || true)"
    gcd="$(git -C "$d" rev-parse --git-common-dir 2>/dev/null || true)"
    [[ -n "$gd" && -n "$gcd" ]] || return 1
    gd_r="$(cd -P "$d" 2>/dev/null && cd -P "$gd" 2>/dev/null && pwd)" || gd_r="$gd"
    gcd_r="$(cd -P "$d" 2>/dev/null && cd -P "$gcd" 2>/dev/null && pwd)" || gcd_r="$gcd"
    [[ "$gd_r" != "$gcd_r" ]]
}

_ainish_canonical_root_for_worktree() {
    local d="${1:-}" gcd gcd_r
    gcd="$(git -C "$d" rev-parse --git-common-dir 2>/dev/null || true)"
    [[ -n "$gcd" ]] || return 1
    gcd_r="$(cd -P "$d" 2>/dev/null && cd -P "$gcd" 2>/dev/null && pwd)" || return 1
    if [[ "$(basename "$gcd_r")" == ".git" ]]; then
        dirname "$gcd_r"
        return 0
    fi
    return 1
}

# _ainish_is_ephemeral_target <dir> — returns 0 for linked worktrees or temp directories
# outside the active test sandbox (prevents /tmp and worktree paths leaking into targets.txt).
_ainish_is_ephemeral_target() {
    local d="${1:-}"
    [[ -n "$d" ]] || return 0
    if _ainish_is_linked_worktree "$d"; then
        return 0
    fi
    local norm="$d"
    [[ -d "$d" ]] && norm="$(cd -P "$d" 2>/dev/null && pwd || printf '%s' "$d")"
    local home_real=""
    home_real="$(cd -P "${HOME:-/nonexistent}" 2>/dev/null && pwd || printf '%s' "${HOME:-}")"
    local home_parent=""
    [[ -n "$home_real" ]] && home_parent="$(dirname "$home_real")"
    case "$norm" in
        /tmp/*|/private/tmp/*|/var/folders/*|/private/var/folders/*)
            # Allow hermetic test suites whose HOME or AINISH_RULES_REGISTRY sits in the same temp sandbox.
            case "$home_real" in
                /tmp/*|/private/tmp/*|/var/folders/*|/private/var/folders/*)
                    [[ "$norm" == "$home_real"/* || ( -n "$home_parent" && "$norm" == "$home_parent"/* ) ]] && return 1
                    ;;
            esac
            if [[ -n "${AINISH_RULES_REGISTRY:-}" || -n "${AINISH_CONFIG_DIR:-}" ]]; then
                local cfg_d="${AINISH_CONFIG_DIR:-$(dirname "${AINISH_RULES_REGISTRY}")}"
                local cfg_r
                cfg_r="$(cd -P "$cfg_d" 2>/dev/null && pwd || printf '%s' "$cfg_d")"
                case "$cfg_r" in
                    /tmp/*|/private/tmp/*|/var/folders/*|/private/var/folders/*)
                        [[ "$norm" == "$(dirname "$cfg_r")"/* ]] && return 1
                        ;;
                esac
            fi
            return 0
            ;;
    esac
    return 1
}

# Deploys the auto-sync layer for a repository. Idempotent.
deploy_rules_sync() {
    local target_dir="${1:-.}"
    validate_target_dir "$target_dir" || return 1

    local target_abs
    target_abs="$(cd -P "$target_dir" 2>/dev/null && pwd)" || target_abs="$target_dir"
    _ainish_rules_reject_symlinked_layout "$target_abs" || return 1

    if _ainish_is_linked_worktree "$target_abs"; then
        local canon_hint
        canon_hint="$(_ainish_canonical_root_for_worktree "$target_abs" 2>/dev/null || true)"
        echo -e "${BRIGHT_RED}Error: Refusing to enroll linked git worktree in rules auto-sync: ${target_abs}${RESET}" >&2
        [[ -n "$canon_hint" ]] && echo -e "${YELLOW}Run on the canonical checkout instead: ainish-coder --rules ${canon_hint}${RESET}" >&2
        return 1
    fi

    # The source repo itself: install root-side fleet hooks, no manifest.
    if [[ "$target_abs" == "$REPO_DIR" ]]; then
        install_root_rules_sync_hook
        return 0
    fi

    # Preflight BEFORE writing anything: with no signer there is no valid
    # deployment, and an existing valid manifest must be left intact.
    _ainish_rules_require_signer >/dev/null || return 1

    local source_repo
    source_repo="$(cd -P "${REPO_DIR}" 2>/dev/null && pwd)" || source_repo="${REPO_DIR}"
    local source_commit source_sha
    source_commit="$(_ainish_rules_source_commit)"
    source_sha="$(_ainish_rules_source_agents_sha)"

    _ainish_rules_write_sync_script "$target_abs" || {
        print_warning "Could not write .agents/bin/ainish-rules-sync in ${target_abs}"
        return 1
    }
    _ainish_rules_manifest_write "$target_abs" "$source_repo" "$source_commit" "$source_sha" || {
        print_warning "Could not write .agents/ainish-deploy.json in ${target_abs}"
        return 1
    }
    _ainish_rules_sign_manifest "$target_abs/.agents/ainish-deploy.json" || {
        print_warning "Could not sign deployment manifest in ${target_abs}"
        return 1
    }
    # A signed manifest proves nothing if this machine's signer is not the committed trust
    # anchor: the signature verifies only against whoever holds that seed. Report both
    # fingerprints instead of claiming integrity, and keep deploying — the rules themselves
    # are correct, it is provenance that is unverifiable until the keypair and anchor agree.
    local _mismatch
    _mismatch="$(_ainish_rules_anchor_mismatch "${target_abs}" 2>/dev/null || true)"
    if [[ -n "$_mismatch" ]]; then
        print_warning "Signing key does not match the committed trust anchor in ${REPO_DIR}"
        echo -e "    signer: ${BRIGHT_WHITE}${_mismatch%%|*}${RESET}" >&2
        echo -e "    anchor: ${BRIGHT_WHITE}${_mismatch##*|}${RESET}" >&2
        echo -e "    signatures from this machine cannot verify until the anchor is rotated" >&2
        echo -e "    (or AINISHRAG_MLDSA65_SEED is set to the seed that produced the anchor)." >&2
    fi
    [[ "$(_ainish_rules_verify_manifest_sig "$target_abs/.agents/ainish-deploy.json" 2>/dev/null || true)" == "VERIFIED" ]] || {
        print_warning "Deployment manifest signature verification failed in ${target_abs}"
        return 1
    }
    install_rules_sync_hooks "$target_abs" || return 1
    register_rules_target "$target_abs"
    mkdir -p "$target_abs/.agents/memories" 2>/dev/null || true
    # Arm the source repo's fleet hooks too, so a target-only run also enables
    # automatic propagation on future root contract advances.
    install_root_rules_sync_hook 2>/dev/null || true

    echo -e "${GREEN}✓ Auto-sync armed: .agents/bin/ainish-rules-sync + git hooks${RESET}"
    echo -e "${BRIGHT_GREEN}🔄 Rules refresh automatically when the ainish-coder root contract advances${RESET}"
    return 0
}

# True when an enrolled target still carries a pre-upgrade refresher that does
# not check source_mandatory_skills_sha256, source_jobs_sha256, source_opsec_ci_sha256,
# or cross-environment resolve_src(). Running the old refresher would exit 0 without
# deploying newly-added mandatory skills, OpSec gates, or WSL/Git-Bash path resolution.
_ainish_rules_refresher_needs_upgrade() {
    local target="$1"
    local script="${target}/.agents/bin/ainish-rules-sync"
    [[ -x "$script" ]] || return 0
    grep -q 'source_mandatory_skills_sha256' "$script" 2>/dev/null && \
    grep -q 'source_jobs_sha256' "$script" 2>/dev/null && \
    grep -q 'source_opsec_ci_sha256' "$script" 2>/dev/null && \
    grep -q 'resolve_src' "$script" 2>/dev/null && return 1
    return 0
}

# Runs the deployed refresher for one target, or falls back to a headless rules deploy.
rules_sync_target() {
    local target_dir="${1:-.}"
    validate_target_dir "$target_dir" || return 1
    local target_abs
    target_abs="$(cd -P "$target_dir" 2>/dev/null && pwd)" || target_abs="$target_dir"

    if [[ "$target_abs" == "$REPO_DIR" ]]; then
        install_root_rules_sync_hook
        return 0
    fi
    if [[ -x "${target_abs}/.agents/bin/ainish-rules-sync" ]] && \
       ! _ainish_rules_refresher_needs_upgrade "$target_abs"; then
        local rc=0
        AINISH_RULES_SYNC_ACTIVE=1 AINISH_SOURCE_REPO="${REPO_DIR}" AINISH_RULES_SYNC_STRICT=1 \
            "${target_abs}/.agents/bin/ainish-rules-sync" </dev/null || rc=$?
        return "$rc"
    fi
    if [[ -x "${target_abs}/.agents/bin/ainish-rules-sync" ]]; then
        echo -e "${YELLOW}Upgrading rules refresher & mandatory skills in ${target_abs}...${RESET}"
    else
        echo -e "${YELLOW}No sync script in ${target_abs}; deploying rules once...${RESET}"
    fi
    local cli
    cli="$(_ainish_rules_cli)" || return 1
    AINISH_RULES_SYNC_ACTIVE=1 AINISH_HEADLESS=true "$cli" --rules "$target_abs" --headless -y </dev/null
}

# Prunes registry entries whose target directories no longer exist. Echoes the number
# of entries removed; rewrites the registry atomically.
_ainish_rules_prune_registry() {
    local registry
    registry="$(_ainish_rules_registry_file)" || { printf '0\n'; return 0; }
    [[ -f "$registry" ]] || { printf '0\n'; return 0; }
    local kept="" pruned=0 target
    while IFS= read -r target <&3 || [[ -n "$target" ]]; do
        target="${target%$'\r'}"
        [[ -z "$target" ]] && continue
        if [[ -d "$target" ]] && ! _ainish_is_ephemeral_target "$target"; then
            kept+="${target}"$'\n'
        else
            pruned=$((pruned + 1))
        fi
    done 3< "$registry"
    local tmp="${registry}.tmp.$$"
    printf '%s' "$kept" > "$tmp" && mv "$tmp" "$registry"
    printf '%d\n' "$pruned"
}

# Runs the deployed refresher across every registered target.
# Usage: rules_sync_all [true|false] [gc] [json]
rules_sync_all() {
    local quiet="${1:-false}"
    local gc="${2:-false}"
    local json="${3:-false}"
    local registry
    registry="$(_ainish_rules_registry_file)" || return 1

    # A fleet enrolled before the official registry existed still lives in the
    # legacy JSON files; import it once so the first sync reaches those repos.
    _ainish_rules_migrate_legacy_registry >/dev/null 2>&1 || true

    local pruned=0
    if [[ "$gc" == "true" ]]; then
        pruned="$(_ainish_rules_prune_registry)"
    fi

    if [[ ! -f "$registry" ]]; then
        if [[ "$json" == "true" ]]; then
            printf '{"format": "ainish-coder/rules-sync/v1", "source_commit": "%s", "targets": [], "pruned": %d, "summary": {"total": 0, "synced": 0, "bootstrapped": 0, "skipped": 0, "failed": 0}}\n' \
                "$(_ainish_rules_json_escape "$(_ainish_rules_source_commit)")" "$pruned"
            return 0
        fi
        echo -e "${YELLOW}No registered rules targets yet. Run 'ainish-coder --rules <dir>' in a repo.${RESET}"
        return 0
    fi

    local src_commit
    src_commit="$(_ainish_rules_source_commit)"
    local total=0 synced=0 bootstrapped=0 skipped=0 failed=0 target rc
    local entries=""
    # Read the registry from fd 3 and detach child stdin (`</dev/null`) so no child
    # refresher/CLI process (notably on Windows Git Bash) can drain the loop's stream
    # and silently skip subsequent registered targets.
    while IFS= read -r target <&3 || [[ -n "$target" ]]; do
        target="${target%$'\r'}"
        [[ -z "$target" ]] && continue
        total=$((total + 1))
        local state="synced" p_path=$(_ainish_rules_json_escape "$target")
        if [[ ! -d "$target" ]]; then
            [[ "$quiet" == "true" && "$json" != "true" ]] || echo -e "${YELLOW}⊘ Missing target: ${target}${RESET}"
            failed=$((failed + 1)); state="missing"
        elif [[ ! -r "$target" || ! -x "$target" ]]; then
            [[ "$quiet" == "true" && "$json" != "true" ]] || echo -e "${YELLOW}⊘ Unreadable target (permission denied): ${target}${RESET}"
            failed=$((failed + 1)); state="unreadable"
        elif [[ ! -x "${target}/.agents/bin/ainish-rules-sync" ]] || _ainish_rules_refresher_needs_upgrade "$target"; then
            # Legacy enrollment or pre-upgrade refresher: deploy the full bundle once
            # so mandatory skills, manifest hashes, and the refresher script all upgrade.
            local cli
            if ! cli="$(_ainish_rules_cli)"; then
                [[ "$quiet" == "true" && "$json" != "true" ]] || echo -e "${RED}✗ ainish-coder CLI not found; cannot enroll ${target}${RESET}"
                failed=$((failed + 1)); state="failed"
            else
                # `|| rc=$?` keeps errexit from aborting the whole fleet when one
                # target fails — the remaining repos must still be refreshed.
                rc=0
                if [[ "$quiet" == "true" || "$json" == "true" ]]; then
                    AINISH_RULES_SYNC_ACTIVE=1 "$cli" --rules "$target" --headless -y </dev/null >/dev/null 2>&1 || rc=$?
                else
                    echo -e "${BRIGHT_BLUE}→ ${target} (enrolling auto-sync)${RESET}"
                    AINISH_RULES_SYNC_ACTIVE=1 "$cli" --rules "$target" --headless -y </dev/null || rc=$?
                fi
                if [[ $rc -eq 0 ]]; then
                    bootstrapped=$((bootstrapped + 1)); synced=$((synced + 1)); state="bootstrapped"
                else
                    failed=$((failed + 1)); state="failed"
                fi
            fi
        else
            rc=0
            if [[ "$quiet" == "true" || "$json" == "true" ]]; then
                AINISH_RULES_SYNC_ACTIVE=1 AINISH_SOURCE_REPO="${REPO_DIR}" AINISH_RULES_SYNC_STRICT=1 \
                    "${target}/.agents/bin/ainish-rules-sync" --quiet </dev/null >/dev/null 2>&1 || rc=$?
            else
                echo -e "${BRIGHT_BLUE}→ ${target}${RESET}"
                AINISH_RULES_SYNC_ACTIVE=1 AINISH_SOURCE_REPO="${REPO_DIR}" AINISH_RULES_SYNC_STRICT=1 \
                    "${target}/.agents/bin/ainish-rules-sync" </dev/null || rc=$?
            fi
            if [[ $rc -eq 0 ]]; then
                synced=$((synced + 1))
            else
                failed=$((failed + 1)); state="failed"
            fi
        fi
        entries+="{\"path\": \"$p_path\", \"state\": \"$state\"},"
    done 3< "$registry"
    entries="${entries%,}"

    if [[ "$json" == "true" ]]; then
        printf '{"format": "ainish-coder/rules-sync/v1", "source_commit": "%s", "pruned": %d, "targets": [%s], "summary": {"total": %d, "synced": %d, "bootstrapped": %d, "skipped": %d, "failed": %d}}\n' \
            "$(_ainish_rules_json_escape "$src_commit")" "$pruned" "$entries" "$total" "$synced" "$bootstrapped" "$skipped" "$failed"
        [[ $failed -eq 0 ]] || return 1
        return 0
    fi

    [[ "$quiet" == "true" ]] || {
        echo -e "${BRIGHT_GREEN}✅ Rules fleet sync complete: ${synced} checked (${bootstrapped} newly enrolled), ${skipped} skipped, ${failed} failed, ${pruned} pruned (source ${src_commit:0:12})${RESET}"
    }
    # Exit non-zero when a target failed so CI can gate on the fleet; the root
    # git hooks call this with `|| true` and are unaffected.
    [[ $failed -eq 0 ]] || return 1
    return 0
}

_ainish_rules_json_escape() {
    local s="${1-}"
    s="${s//\\/\\\\}"
    printf '%s' "$s" | sed 's/"/\\"/g'
}

rules_status() {
    local json="${1:-false}"
    local registry src_commit
    _ainish_rules_migrate_legacy_registry >/dev/null 2>&1 || true
    registry="$(_ainish_rules_registry_file)" || return 1
    src_commit="$(_ainish_rules_source_commit)"
    local src_hash src_pack src_mandatory src_opsec
    src_hash="$(_ainish_rules_source_agents_sha)"
    src_pack="$(_ainish_rules_pack_digest 2>/dev/null || true)"
    src_mandatory="$(_ainish_rules_mandatory_skills_digest 2>/dev/null || true)"
    src_jobs="$(_ainish_rules_jobs_digest "${REPO_DIR}" 2>/dev/null || true)"
    src_opsec="$(_ainish_rules_opsec_ci_digest 2>/dev/null || true)"

    local entries="" human=""
    local total=0 current=0 stale=0 missing=0
    local target manifest deployed status label
    if [[ -f "$registry" ]]; then
        while IFS= read -r target <&3 || [[ -n "$target" ]]; do
            target="${target%$'\r'}"
            [[ -z "$target" ]] && continue
            total=$((total + 1))
            manifest="${target}/.agents/ainish-deploy.json"
            deployed=""
            if [[ ! -d "$target" ]]; then
                status="MISSING_DIR"; label="${YELLOW}?${RESET}"; missing=$((missing + 1))
            elif [[ ! -r "$target" || ! -x "$target" ]]; then
                status="UNREADABLE"; label="${YELLOW}?${RESET}"; missing=$((missing + 1))
            elif [[ ! -f "$manifest" ]]; then
                status="MISSING_MANIFEST"; label="${YELLOW}?${RESET}"; missing=$((missing + 1))
            else
                deployed="$(sed -n 's/^[[:space:]]*"source_commit":[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" | head -n 1)"
                local deployed_hash deployed_pack deployed_mandatory deployed_opsec
                deployed_hash="$(sed -n 's/^[[:space:]]*"source_agents_sha256":[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" | head -n 1)"
                deployed_pack="$(sed -n 's/^[[:space:]]*"source_pack_sha256":[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" | head -n 1)"
                deployed_mandatory="$(sed -n 's/^[[:space:]]*"source_mandatory_skills_sha256":[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" | head -n 1)"
                deployed_jobs="$(sed -n 's/^[[:space:]]*"source_jobs_sha256":[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" | head -n 1)"
                deployed_opsec="$(sed -n 's/^[[:space:]]*"source_opsec_ci_sha256":[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" | head -n 1)"
                # Compare deployed content, not the commit that wrote it: an unrelated commit
                # must not make every target look stale and trigger a full fleet re-sign.
                if [[ -n "$deployed_hash" && "$deployed_hash" == "$src_hash" && \
                      ( -z "$src_pack" || "$deployed_pack" == "$src_pack" ) && \
                      ( -z "$src_mandatory" || "$deployed_mandatory" == "$src_mandatory" ) && \
                      ( -z "$src_jobs" || "$deployed_jobs" == "$src_jobs" ) && \
                      ( -z "$src_opsec" || "$deployed_opsec" == "$src_opsec" ) ]]; then
                    status="CURRENT"; label="${GREEN}CURRENT${RESET}"; current=$((current + 1))
                else
                    status="STALE"; label="${YELLOW}STALE${RESET} (deployed ${deployed_hash:0:12})"; stale=$((stale + 1))
                fi
            fi
            local p_path=$(_ainish_rules_json_escape "$target")
            local p_commit=$(_ainish_rules_json_escape "$deployed")
            entries+="{\"path\": \"$p_path\", \"status\": \"$status\", \"deployed_commit\": \"$p_commit\"},"
            human+="$(printf '  %b %s\n' "$label" "$target")"$'\n'
        done 3< "$registry"
    fi
    entries="${entries%,}"

    if [[ "$json" == "true" ]]; then
        printf '{\n'
        printf '  "format": "ainish-coder/rules-status/v1",\n'
        printf '  "source": "%s",\n' "$(_ainish_rules_json_escape "$REPO_DIR")"
        printf '  "source_commit": "%s",\n' "$(_ainish_rules_json_escape "$src_commit")"
        printf '  "registry": "%s",\n' "$(_ainish_rules_json_escape "$registry")"
        printf '  "targets": [%s],\n' "$entries"
        printf '  "summary": {"total": %d, "current": %d, "stale": %d, "missing": %d}\n' "$total" "$current" "$stale" "$missing"
        printf '}\n'
        return 0
    fi

    echo -e "${BRIGHT_BLUE}ainish-coder Rules Deployment Status${RESET}"
    echo -e "  Source:      ${REPO_DIR}"
    echo -e "  Source HEAD: ${src_commit}"
    echo -e "  Registry:    ${registry}"
    if [[ "$total" -eq 0 ]]; then
        echo -e "  Targets:     ${YELLOW}none registered${RESET}"
        return 0
    fi
    printf '%s' "$human"
    echo -e "  Summary:     ${total} target(s) — ${current} current, ${stale} stale, ${missing} missing"
    return 0
}

# Verifies auto-sync health for the root repo and every registered target,
# repairing infrastructure (manifest, refresher, hooks, registration) in place.
# Content staleness is reported only — use `--rules-sync` to redeploy content.
rules_doctor() {
    local json=false target_filter=""
    local a
    _ainish_rules_migrate_legacy_registry >/dev/null 2>&1 || true
    for a in "$@"; do
        case "$a" in
            --json) json=true ;;
            -*) ;;
            *) target_filter="$a" ;;
        esac
    done

    local hooks_dir="${REPO_DIR}/.git/hooks"
    local root_issues=0 root_repairs=0 root_hooks_ok=true
    if [[ -d "${REPO_DIR}/.git" ]]; then
        local hook
        for hook in post-commit post-merge; do
            if [[ ! -f "${hooks_dir}/${hook}" ]] || ! grep -qF "$_AINISH_RULES_HOOK_START" "${hooks_dir}/${hook}" 2>/dev/null; then
                root_hooks_ok=false
                install_root_rules_sync_hook >/dev/null 2>&1 || true
                if [[ -f "${hooks_dir}/${hook}" ]] && grep -qF "$_AINISH_RULES_HOOK_START" "${hooks_dir}/${hook}" 2>/dev/null; then
                    root_repairs=$((root_repairs + 1))
                    root_hooks_ok=true
                else
                    root_issues=$((root_issues + 1))
                fi
            fi
        done
    fi

    local targets=""
    if [[ -n "$target_filter" ]]; then
        targets="$target_filter"
    elif [[ -f "$(_ainish_rules_registry_file)" ]]; then
        targets="$(list_rules_targets)"
    fi

    local entries="" human=""
    local total=0 healthy=0 stale=0 issues=0 repairs=0
    local target
    while IFS= read -r target <&3 || [[ -n "$target" ]]; do
        target="${target%$'\r'}"
        [[ -z "$target" ]] && continue
        total=$((total + 1))
        local manifest="${target}/.agents/ainish-deploy.json"
        local script="${target}/.agents/bin/ainish-rules-sync"
        local status="HEALTHY" t_issues=0 t_repairs=0 content="CURRENT"

        if [[ ! -d "$target" ]]; then
            status="MISSING_DIR"; t_issues=1; issues=$((issues + 1))
        elif [[ ! -r "$target" || ! -x "$target" ]]; then
            status="UNREADABLE"; t_issues=1; issues=$((issues + 1))
        else
            local need_repair=false
            local target_hooks
            target_hooks="$(_ainish_rules_target_hooks_dir "$target")"
            [[ -f "$manifest" ]] || need_repair=true
            [[ -f "$script" ]] || need_repair=true
            if [[ -n "$target_hooks" ]] && { [[ ! -f "${target_hooks}/post-merge" ]] || ! grep -qF "$_AINISH_RULES_HOOK_START" "${target_hooks}/post-merge" 2>/dev/null; }; then
                need_repair=true
            fi
            if [[ -f "$manifest" ]]; then
                local m_src
                m_src="$(sed -n 's/^[[:space:]]*"source_repo":[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" | head -n 1)"
                [[ "$m_src" == "$REPO_DIR" ]] || need_repair=true
            fi
            if [[ "$need_repair" == "true" ]]; then
                if deploy_rules_sync "$target" </dev/null >/dev/null 2>&1; then
                    t_repairs=1; repairs=$((repairs + 1))
                else
                    t_issues=1; issues=$((issues + 1))
                fi
            fi
            # Re-evaluate after the (idempotent) repair pass
            local target_healthy=true
            [[ -f "$manifest" && -f "$script" ]] || target_healthy=false
            if [[ "$target_healthy" == "true" && -n "$target_hooks" ]] \
                && { [[ ! -f "${target_hooks}/post-merge" ]] || ! grep -qF "$_AINISH_RULES_HOOK_START" "${target_hooks}/post-merge" 2>/dev/null; }; then
                target_healthy=false
            fi
            if [[ "$target_healthy" == "true" ]]; then
                if [[ "$status" != "UNHEALTHY" ]]; then status="HEALTHY"; healthy=$((healthy + 1)); fi
            else
                status="UNHEALTHY"; t_issues=1; issues=$((issues + 1))
            fi
            # Advisory: content staleness. Compare the SAME digest set --rules-status does,
            # or doctor reports green ("content: CURRENT") on a fleet status calls STALE.
            local src_sha deployed_sha d_pack d_mand d_jobs d_opsec src_jobs_d src_opsec_d
            src_sha="$(_ainish_rules_source_agents_sha)"
            src_jobs_d="$(_ainish_rules_jobs_digest "${REPO_DIR}" 2>/dev/null || true)"
            src_opsec_d="$(_ainish_rules_opsec_ci_digest 2>/dev/null || true)"
            deployed_sha="$(sed -n 's/^[[:space:]]*"source_agents_sha256":[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" 2>/dev/null | head -n 1)"
            d_pack="$(sed -n 's/^[[:space:]]*"source_pack_sha256":[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" 2>/dev/null | head -n 1)"
            d_mand="$(sed -n 's/^[[:space:]]*"source_mandatory_skills_sha256":[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" 2>/dev/null | head -n 1)"
            d_jobs="$(sed -n 's/^[[:space:]]*"source_jobs_sha256":[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" 2>/dev/null | head -n 1)"
            d_opsec="$(sed -n 's/^[[:space:]]*"source_opsec_ci_sha256":[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" 2>/dev/null | head -n 1)"
            local src_pack_d src_mand_d
            src_pack_d="$(_ainish_rules_pack_digest 2>/dev/null || true)"
            src_mand_d="$(_ainish_rules_mandatory_skills_digest 2>/dev/null || true)"
            if [[ ( -n "$deployed_sha" && "$src_sha" != "$deployed_sha" ) || \
                  ( -n "$src_pack_d" && -n "$d_pack" && "$src_pack_d" != "$d_pack" ) || \
                  ( -n "$src_mand_d" && -n "$d_mand" && "$src_mand_d" != "$d_mand" ) || \
                  ( -n "$src_jobs_d" && -n "$d_jobs" && "$src_jobs_d" != "$d_jobs" ) || \
                  ( -n "$src_opsec_d" && -n "$d_opsec" && "$src_opsec_d" != "$d_opsec" ) ]]; then
                content="STALE"
                if [[ "$status" == "HEALTHY" ]]; then
                    status="RULES_STALE"; stale=$((stale + 1)); healthy=$((healthy - 1))
                fi
            fi
        fi
        entries+="{\"path\": \"$(_ainish_rules_json_escape "$target")\", \"status\": \"$status\", \"issues\": ${t_issues}, \"repairs\": ${t_repairs}, \"rules_content\": \"$content\"},"
        human+="$(printf '  %b %s (content: %s)\n' \
            "$([ "$status" = "HEALTHY" ] && printf '%s' "${GREEN}HEALTHY${RESET}" || printf '%s' "${YELLOW}${status}${RESET}")" \
            "$target" "$content")"$'\n'
    done 3<<< "$targets"
    entries="${entries%,}"

    local rc=0
    [[ $((issues + root_issues)) -gt 0 ]] && rc=1

    if [[ "$json" == "true" ]]; then
        printf '{\n'
        printf '  "format": "ainish-coder/rules-doctor/v1",\n'
        printf '  "source": "%s",\n' "$(_ainish_rules_json_escape "$REPO_DIR")"
        printf '  "source_commit": "%s",\n' "$(_ainish_rules_json_escape "$(_ainish_rules_source_commit)")"
        printf '  "root_hooks": {"healthy": %s, "issues": %d, "repairs": %d},\n' "$root_hooks_ok" "$root_issues" "$root_repairs"
        printf '  "targets": [%s],\n' "$entries"
        printf '  "summary": {"total": %d, "healthy": %d, "stale": %d, "issues": %d, "repairs": %d}\n' "$total" "$healthy" "$stale" "$issues" "$repairs"
        printf '}\n'
        return $rc
    fi

    echo -e "${BRIGHT_BLUE}ainish-coder Rules Doctor${RESET}"
    echo -e "  Source:      ${REPO_DIR} ($(_ainish_rules_source_commit | cut -c1-12))"
    echo -e "  Root hooks:  $([ "$root_hooks_ok" = "true" ] && printf '%s' "${GREEN}HEALTHY${RESET}" || printf '%s' "${RED}UNHEALTHY${RESET}")"
    if [[ "$total" -eq 0 ]]; then
        echo -e "  Targets:     ${YELLOW}none registered${RESET} (run 'ainish-coder --rules <dir>' to enroll one)"
    else
        printf '%s' "$human"
    fi
    echo -e "  Summary:     ${total} target(s) — ${healthy} healthy, ${stale} stale content, ${issues} issue(s), ${repairs} repaired"
    if [[ $rc -eq 0 ]]; then
        echo -e "${BRIGHT_GREEN}🩺 Rules deployment is healthy${RESET}"
    else
        echo -e "${BRIGHT_RED}🩺 Rules deployment has unresolved issues${RESET}"
    fi
    return $rc
}

# Optional foreground watcher: polls the source HEAD and syncs the fleet on change.
rules_watch() {
    local interval="${1:-30}"
    local last_commit
    last_commit="$(_ainish_rules_source_commit)"
    echo -e "${BRIGHT_BLUE}Watching ${REPO_DIR} every ${interval}s (Ctrl+C to stop)...${RESET}"
    while true; do
        sleep "$interval" 2>/dev/null || sleep 30
        local current
        current="$(_ainish_rules_source_commit)"
        if [[ "$current" != "$last_commit" ]]; then
            last_commit="$current"
            echo -e "${YELLOW}Source advanced to ${current:0:12} — syncing fleet...${RESET}"
            rules_sync_all false
        fi
    done
}

# Verifies deployment provenance cryptographically: every registered target's manifest
# must carry a detached signature envelope whose digest matches the manifest bytes.
# Usage: rules_verify [TARGET_DIR] [--json]
rules_verify() {
    local json=false target_filter=""
    local a
    for a in "$@"; do
        case "$a" in
            --json) json=true ;;
            -*) ;;
            *) target_filter="$a" ;;
        esac
    done

    local targets=""
    if [[ -n "$target_filter" ]]; then
        targets="$target_filter"
    else
        targets="$(list_rules_targets)"
    fi

    local entries="" human=""
    local total=0 verified=0 failed=0 target
    local lock_ok_count=0 lock_fail_count=0
    local source_pack_sha pack_ok_count=0 pack_fail_count=0
    source_pack_sha="$(_ainish_rules_pack_digest 2>/dev/null || true)"
    while IFS= read -r target <&3 || [[ -n "$target" ]]; do
        target="${target%$'\r'}"
        [[ -z "$target" ]] && continue
        total=$((total + 1))
        local manifest="${target}/.agents/ainish-deploy.json"
        local state
        state="$(_ainish_rules_verify_manifest_sig "$manifest" </dev/null || true)"
        # Supply-chain: a target's dependency pinning is audited alongside its deployment manifest.
        local lf_state
        lf_state="$(_ainish_rules_lockfile_state "$target" </dev/null)"
        local lf_ok=false
        case "$lf_state" in
            VERIFIED) lf_ok=true; lock_ok_count=$((lock_ok_count + 1)) ;;
            ABSENT)   lock_ok_count=$((lock_ok_count + 1)) ;;   # not enrolled for lockfiles
            *)        lock_fail_count=$((lock_fail_count + 1)) ;;
        esac
        # Authorship: the signed manifest attests the pack digest it deployed, so
        # a target can prove the content on disk came from this root.
        local pack_signed pack_state
        pack_signed="$(sed -n 's/.*"source_pack_sha256"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" 2>/dev/null | head -n 1 | tr 'A-F' 'a-f')"
        if [[ -z "$source_pack_sha" ]]; then
            pack_state="PACK_UNAVAILABLE"
        elif [[ -z "$pack_signed" ]]; then
            pack_state="PACK_UNSIGNED"; pack_fail_count=$((pack_fail_count + 1))
        elif [[ "$source_pack_sha" == "$pack_signed" ]]; then
            pack_state="PACK_BOUND"; pack_ok_count=$((pack_ok_count + 1))
        else
            pack_state="PACK_MISMATCH"; pack_fail_count=$((pack_fail_count + 1))
        fi
        local ok=false
        if [[ "$state" == "VERIFIED" ]]; then
            ok=true; verified=$((verified + 1))
        else
            failed=$((failed + 1))
        fi
        local p_path=$(_ainish_rules_json_escape "$target")
        entries+="{\"path\": \"$p_path\", \"manifest_sig\": \"$state\", \"verified\": $ok, \"lockfile_manifest\": \"$lf_state\", \"pack\": \"$pack_state\"},"
        human+="$(printf '  %b %s (manifest: %s, lockfile: %s, pack: %s)\n' \
            "$([ "$ok" = "true" ] && printf '%s' "${GREEN}VERIFIED${RESET}" || printf '%s' "${RED}${state}${RESET}")" \
            "$target" "$state" "$lf_state" "$pack_state")"$'\n'
    done 3<<< "$targets"
    entries="${entries%,}"

    local rc=0
    [[ $failed -gt 0 ]] && rc=1
    [[ $lock_fail_count -gt 0 ]] && rc=1
    [[ $pack_fail_count -gt 0 ]] && rc=1

    if [[ "$json" == "true" ]]; then
        printf '{"format": "ainish-coder/rules-verify/v1", "source_commit": "%s", "targets": [%s], "summary": {"total": %d, "verified": %d, "failed": %d, "lockfile_ok": %d, "lockfile_failed": %d, "pack_bound": %d, "pack_failed": %d}}\n' \
            "$(_ainish_rules_json_escape "$(_ainish_rules_source_commit)")" "$entries" "$total" "$verified" "$failed" "$lock_ok_count" "$lock_fail_count" "$pack_ok_count" "$pack_fail_count"
        return $rc
    fi

    echo -e "${BRIGHT_BLUE}ainish-coder Rules Provenance Verification${RESET}"
    echo -e "  Source HEAD: $(_ainish_rules_source_commit | cut -c1-12)"
    if [[ "$total" -eq 0 ]]; then
        echo -e "  Targets:     ${YELLOW}none registered${RESET}"
        return 0
    fi
    printf '%s' "$human"
    echo -e "  Summary:     ${total} target(s) — ${verified} verified, ${failed} failed"
    echo -e "  Lockfiles:   ${lock_ok_count} ok, ${lock_fail_count} failed"
    [[ $rc -eq 0 ]] && echo -e "${BRIGHT_GREEN}🔐 All deployment manifests carry valid signatures${RESET}" \
                     || echo -e "${BRIGHT_RED}🔐 One or more manifests or lockfile manifests failed verification${RESET}"
    return $rc
}

# Removes a target from the fleet registry and uninstalls its sync hooks in place.
# Managed files (.agents/ainish-deploy.json, .agents/bin/ainish-rules-sync) are left for
# the operator to delete; this only severs the auto-sync wiring.
# Usage: rules_unenroll <TARGET_DIR>
rules_unenroll() {
    local target="${1:-}"
    if [[ -z "$target" ]]; then
        print_error "Usage: ainish-coder --rules-unenroll <dir>"
        return 1
    fi
    local target_abs
    target_abs="$(cd -P "$target" 2>/dev/null && pwd)" || target_abs="$target"

    local registry pruned
    registry="$(_ainish_rules_registry_file)" || return 1
    pruned=0
    if [[ -f "$registry" ]]; then
        local tmp="${registry}.tmp.$$"
        while IFS= read -r line <&3 || [[ -n "$line" ]]; do
            line="${line%$'\r'}"
            [[ "$line" == "$target_abs" ]] && { pruned=$((pruned + 1)); continue; }
            printf '%s\n' "$line"
        done 3< "$registry" > "$tmp" && mv "$tmp" "$registry"
    fi

    local hooks_removed=0 hook
    if [[ -d "${target_abs}/.git/hooks" ]]; then
        for hook in post-merge post-checkout; do
            local hp="${target_abs}/.git/hooks/${hook}"
            if [[ -f "$hp" ]] && grep -qF "$_AINISH_RULES_HOOK_START" "$hp" 2>/dev/null; then
                local tmp="${hp}.tmp.$$"
                BLOCK="" START="$_AINISH_RULES_HOOK_START" END="$_AINISH_RULES_HOOK_END" \
                    awk '
                        $0 == ENVIRON["START"] { inblock=1; next }
                        $0 == ENVIRON["END"]   { inblock=0; next }
                        !inblock
                    ' "$hp" > "$tmp" && mv "$tmp" "$hp"
                hooks_removed=$((hooks_removed + 1))
            fi
        done
    fi

    echo -e "${GREEN}✓ Unenrolled ${target_abs} (${pruned} registry entr$( [[ $pruned -eq 1 ]] && echo y || echo ies ), ${hooks_removed} hook(s) uninstalled)${RESET}"
    echo -e "${YELLOW}Managed files left in place: .agents/ainish-deploy.json, .agents/bin/ainish-rules-sync${RESET}"
    return 0
}

# Emits the provenance stamp (root commit SHA + deployment-manifest digest) for a target.
# Used to embed auditable provenance into per-session COMMS `checkin` headers.
# Usage: rules_provenance_stamp [--json] [--sign] <TARGET_DIR>
# `--sign` writes .agents/audit/provenance-stamp.json and detached-signs it with ML-DSA-65 so a
# COMMS `provenance:` header can be verified against the trust anchor, not merely cross-referenced.
rules_provenance_stamp() {
    local target="." want_json=false do_sign=false
    local a
    for a in "$@"; do
        case "$a" in
            --json) want_json=true ;;
            --sign) do_sign=true ;;
            -*) ;;
            *) target="$a" ;;
        esac
    done

    local target_abs
    target_abs="$(cd -P "$target" 2>/dev/null && pwd)" || target_abs="$target"
    local manifest="${target_abs}/.agents/ainish-deploy.json"
    local src_commit manifest_digest manifest_sig_status fingerprint=""
    src_commit="$(_ainish_rules_source_commit)"
    manifest_digest="$(_calc_sha256 "$manifest" 2>/dev/null | tr -d '[:space:]')"
    manifest_sig_status="$(_ainish_rules_verify_manifest_sig "$manifest" 2>/dev/null || true)"

    local stamp_sig_status="UNSIGNED" stamp_path=""
    if [[ "$do_sign" == "true" && -n "$manifest_digest" ]]; then
        local audit_dir="${target_abs}/.agents/audit"
        mkdir -p "$audit_dir" 2>/dev/null
        stamp_path="${audit_dir}/provenance-stamp.json"
        cat > "$stamp_path" <<STAMP_EOF
{
  "format": "ainish-coder/provenance-stamp/v1",
  "source_commit": "${src_commit}",
  "manifest_sha256": "${manifest_digest}",
  "signed_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
}
STAMP_EOF
        _ainish_rules_sign_manifest "$stamp_path"
        if [[ -f "${stamp_path%.json}.sig" ]]; then
            stamp_sig_status="SIGNED"
            fingerprint="$(sed -n 's/.*"public_key_fingerprint": *"\([^"]*\)".*/\1/p' "${stamp_path%.json}.sig" 2>/dev/null | head -1 || true)"
        fi
    fi

    if [[ "$want_json" == "true" ]]; then
        printf '{"format": "ainish-coder/rules-provenance/v1", "source_commit": "%s", "source_commit_short": "%s", "manifest_sha256": "%s", "manifest_sig": "%s", "stamp_path": "%s", "stamp_sig": "%s", "signer_fingerprint": "%s"}\n' \
            "$(_ainish_rules_json_escape "$src_commit")" \
            "${src_commit:0:12}" \
            "$manifest_digest" \
            "$manifest_sig_status" \
            "$(_ainish_rules_json_escape "$stamp_path")" \
            "$stamp_sig_status" \
            "$fingerprint"
        return 0
    fi

    printf 'source_commit=%s manifest_sha256=%s\n' "${src_commit:0:12}" "${manifest_digest:0:12}"
    if [[ "$do_sign" == "true" ]]; then
        echo -e "${GREEN}✓ Signed provenance stamp → ${stamp_path}${RESET}"
        echo -e "  Stamp signature: ${stamp_sig_status}${fingerprint:+ (signer ${fingerprint:0:16}...)}"
        echo -e "  Manifest sig:    ${manifest_sig_status}"
    fi
}

# Verifies every registered target's deployment manifest AND its dependency lockfile manifest,
# so supply-chain pinning is audited alongside the rules provenance.
# Usage: rules_verify [--json] [TARGET_DIR]
_ainish_rules_lockfile_state() {
    local target="$1"
    local lf="${target}/.agents/audit/lockfile-manifest.json"
    if [[ ! -f "$lf" ]]; then
        printf 'ABSENT\n'
        return 0
    fi
    local state
    state="$(_ainish_rules_verify_manifest_sig "$lf" 2>/dev/null || true)"
    printf '%s\n' "$state"
}

# Re-stamps every registered target's deployment manifest with the current source commit, so
# `--rules-verify` reflects the latest fleet state after a bulk sync.
# Usage: rules_rotate [--json]
rules_rotate() {
    local want_json=false a
    for a in "$@"; do [[ "$a" == "--json" ]] && want_json=true; done

    local src_commit src_sha registry
    _ainish_rules_migrate_legacy_registry >/dev/null 2>&1 || true
    src_commit="$(_ainish_rules_source_commit)"
    src_sha="$(_ainish_rules_source_agents_sha)"
    registry="$(_ainish_rules_registry_file)" || return 1

    local entries="" rotated=0 failed=0 total=0 target
    if [[ -f "$registry" ]]; then
        while IFS= read -r target <&3 || [[ -n "$target" ]]; do
            target="${target%$'\r'}"
            [[ -z "$target" ]] && continue
            total=$((total + 1))
            if [[ ! -d "$target" ]]; then
                failed=$((failed + 1))
                entries+="{\"path\": \"$(_ainish_rules_json_escape "$target")\", \"state\": \"missing\"},"
                continue
            fi
            _ainish_rules_manifest_write "$target" "${REPO_DIR}" "$src_commit" "$src_sha" </dev/null >/dev/null 2>&1 \
                && { _ainish_rules_sign_manifest "${target}/.agents/ainish-deploy.json" </dev/null; rotated=$((rotated + 1)); entries+="{\"path\": \"$(_ainish_rules_json_escape "$target")\", \"state\": \"rotated\"},"; } \
                || { failed=$((failed + 1)); entries+="{\"path\": \"$(_ainish_rules_json_escape "$target")\", \"state\": \"failed\"},"; }
        done 3< "$registry"
    fi
    entries="${entries%,}"

    if [[ "$want_json" == "true" ]]; then
        printf '{"format": "ainish-coder/rules-rotate/v1", "source_commit": "%s", "targets": [%s], "summary": {"total": %d, "rotated": %d, "failed": %d}}\n' \
            "$src_commit" "$entries" "$total" "$rotated" "$failed"
        return 0
    fi
    echo -e "${BRIGHT_GREEN}🔁 Rules rotate: ${rotated} target manifest(s) re-stamped at ${src_commit:0:12}, ${failed} failed${RESET}"
}

# Shows a target's deployment-manifest provenance history: current commit/digest, signature
# envelope metadata, and the git history of the manifest file itself.
# Usage: rules_history <TARGET_DIR>
rules_history() {
    local target="${1:-.}"
    local target_abs
    target_abs="$(cd -P "$target" 2>/dev/null && pwd)" || target_abs="$target"
    local manifest="${target_abs}/.agents/ainish-deploy.json"

    echo -e "${BRIGHT_BLUE}ainish-coder Rules Provenance History${RESET}"
    echo -e "  Target:   ${target_abs}"
    echo -e "  Manifest: ${manifest}"
    if [[ ! -f "$manifest" ]]; then
        echo -e "  ${YELLOW}No deployment manifest — target not enrolled via 'ainish-coder --rules'.${RESET}"
        return 1
    fi

    local src_commit deployed_at sig_status signed_at fingerprint
    src_commit="$(sed -n 's/.*"source_commit": *"\([^"]*\)".*/\1/p' "$manifest" 2>/dev/null | head -1 || true)"
    deployed_at="$(sed -n 's/.*"deployed_at": *"\([^"]*\)".*/\1/p' "$manifest" 2>/dev/null | head -1 || true)"
    sig_status="$(_ainish_rules_verify_manifest_sig "$manifest" 2>/dev/null || true)"
    signed_at="$(sed -n 's/.*"signed_at": *"\([^"]*\)".*/\1/p' "${manifest%.json}.sig" 2>/dev/null | head -1 || true)"
    fingerprint="$(sed -n 's/.*"public_key_fingerprint": *"\([^"]*\)".*/\1/p' "${manifest%.json}.sig" 2>/dev/null | head -1 || true)"

    echo -e "  Source:   ${src_commit:-unknown}"
    echo -e "  Deployed: ${deployed_at:-unknown}"
    echo -e "  Sig:      ${sig_status}$([[ -n "$signed_at" ]] && printf ' (signed %s)' "$signed_at")"
    [[ -n "$fingerprint" ]] && echo -e "  Signer:   ${fingerprint:0:16}..."
    echo -e "  Lockfile: $(_ainish_rules_lockfile_state "$target_abs")"

    if git -C "$target_abs" rev-parse --git-dir >/dev/null 2>&1; then
        echo -e "${BRIGHT_BLUE}  Manifest commits:${RESET}"
        git -C "$target_abs" log --format='    %h %ad %s' --date=short -5 -- .agents/ainish-deploy.json 2>/dev/null \
            || echo "    (no git history)"
    fi
    return 0
}
