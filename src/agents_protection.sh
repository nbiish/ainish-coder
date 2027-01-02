#!/bin/bash
# MOLECULE: AGENTS.md Protection & Canonical Integrity
# Ensures the singular root AGENTS.md cannot be overwritten by downstream
# repositories or automated agents, while remaining easily editable at root.
# Supported platforms: Linux, macOS (Darwin), Windows (MSYS/Git Bash/WSL).

# Detect if the environment is Windows
_is_windows_env() {
    [[ "${OS:-}" == "Windows_NT" ]] || [[ "${OSTYPE:-}" == "msys" ]] || [[ "${OSTYPE:-}" == "cygwin" ]]
}

# Detect if the environment is macOS (Darwin)
_is_darwin() {
    [[ "$(uname -s 2>/dev/null)" == "Darwin" ]] || [[ "${OSTYPE:-}" == darwin* ]]
}

# Detect if the environment is Linux
_is_linux() {
    [[ "$(uname -s 2>/dev/null)" == "Linux" ]] || [[ "${OSTYPE:-}" == linux* ]]
}

# Convert path to Windows native format if on Windows
_to_native_path() {
    local p="$1"
    if _is_windows_env && command -v cygpath >/dev/null 2>&1; then
        cygpath -w "$p" 2>/dev/null || echo "$p"
    else
        echo "$p"
    fi
}

# Run attrib.exe on Windows safely
_run_attrib() {
    if command -v attrib.exe >/dev/null 2>&1; then
        attrib.exe "$@"
    elif [[ -x "/c/Windows/System32/attrib.exe" ]]; then
        /c/Windows/System32/attrib.exe "$@"
    elif [[ -x "$WINDIR/System32/attrib.exe" ]]; then
        "$WINDIR/System32/attrib.exe" "$@"
    fi
}

# Apply OS-level write-protection (read-only) to AGENTS.md
lock_agents_contract() {
    local target_file="${1:-${REPO_DIR}/AGENTS.md}"
    if [[ ! -e "$target_file" ]]; then
        echo -e "${YELLOW}Warning: Target file not found to lock: $target_file${RESET}" >&2
        return 1
    fi

    if _is_windows_env; then
        local win_path
        win_path="$(_to_native_path "$target_file")"
        _run_attrib +R "$win_path" >/dev/null 2>&1 || true
        chmod 444 "$target_file" 2>/dev/null || true
    elif _is_darwin; then
        # macOS: apply chmod 444 first, then BSD user immutable flag (uchg).
        # chmod must precede chflags because chmod fails with EPERM once uchg is active.
        chmod 444 "$target_file" 2>/dev/null || chmod a-w "$target_file" 2>/dev/null || true
        chflags uchg "$target_file" 2>/dev/null || true
    else
        # Linux / POSIX: revoke write bits for all users; set immutable flag if permitted.
        chmod 444 "$target_file" 2>/dev/null || chmod a-w "$target_file" 2>/dev/null || true
        chattr +i "$target_file" 2>/dev/null || true
    fi

    return 0
}

# Remove OS-level write-protection to allow editing in root repository
unlock_agents_contract() {
    local target_file="${1:-${REPO_DIR}/AGENTS.md}"
    if [[ ! -e "$target_file" ]]; then
        echo -e "${YELLOW}Warning: Target file not found to unlock: $target_file${RESET}" >&2
        return 1
    fi

    if _is_windows_env; then
        local win_path
        win_path="$(_to_native_path "$target_file")"
        _run_attrib -R "$win_path" >/dev/null 2>&1 || true
        chmod 644 "$target_file" 2>/dev/null || true
    elif _is_darwin; then
        # macOS: clear BSD user immutable flag FIRST so chmod and writes succeed
        chflags nouchg "$target_file" 2>/dev/null || true
        chmod 644 "$target_file" 2>/dev/null || chmod u+w "$target_file" 2>/dev/null || true
    else
        # Linux / POSIX: clear immutable attribute if set, then restore user write permission
        chattr -i "$target_file" 2>/dev/null || true
        chmod 644 "$target_file" 2>/dev/null || chmod u+w "$target_file" 2>/dev/null || true
    fi

    return 0
}

# Check if AGENTS.md is write-protected
is_agents_contract_locked() {
    local target_file="${1:-${REPO_DIR}/AGENTS.md}"
    if [[ ! -e "$target_file" ]]; then
        return 1
    fi

    # 1. Standard POSIX write test: if not writable, it is locked
    if [[ ! -w "$target_file" ]]; then
        return 0
    fi

    # 2. Darwin (macOS): check BSD user immutable flag (uchg)
    if _is_darwin; then
        if ls -lO "$target_file" 2>/dev/null | grep -qw "uchg"; then
            return 0
        fi
    fi

    # 3. Linux: check ext/xfs/btrfs immutable attribute
    if _is_linux && command -v lsattr >/dev/null 2>&1; then
        if lsattr -d "$target_file" 2>/dev/null | grep -q "^....i"; then
            return 0
        fi
    fi

    # 4. Windows: check Read-Only attribute
    if _is_windows_env; then
        local win_path
        win_path="$(_to_native_path "$target_file")"
        local attrib_out
        attrib_out="$(_run_attrib "$win_path" 2>/dev/null || true)"
        if [[ "$attrib_out" =~ [[:space:]]R[[:space:]] ]]; then
            return 0
        fi
    fi

    return 1
}

# Calculate SHA256 checksum portably across Linux, macOS, BSD, and Windows
_calc_sha256() {
    local target_file="$1"
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$target_file" | awk '{print $1}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$target_file" | awk '{print $1}'
    elif command -v openssl >/dev/null 2>&1; then
        openssl dgst -sha256 "$target_file" | awk '{print $NF}'
    elif command -v python3 >/dev/null 2>&1; then
        python3 -c "import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], 'rb').read()).hexdigest())" "$target_file" 2>/dev/null
    elif command -v python >/dev/null 2>&1; then
        python -c "import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], 'rb').read()).hexdigest())" "$target_file" 2>/dev/null
    elif command -v powershell.exe >/dev/null 2>&1; then
        powershell.exe -NoProfile -Command "(Get-FileHash -Path "$(_to_native_path "$target_file")" -Algorithm SHA256).Hash.ToLower()" 2>/dev/null | tr -d '\r\n'
    else
        cksum "$target_file" | awk '{print $1}'
    fi
}

# Create canonical snapshot and hash of the root AGENTS.md
snapshot_canonical_contract() {
    local source_file="${1:-${REPO_DIR}/AGENTS.md}"
    local snapshot_dir="${2:-${REPO_DIR}/.agents/canonical}"

    if [[ ! -f "$source_file" ]]; then
        echo -e "${BRIGHT_RED}Error: Source contract not found at $source_file${RESET}" >&2
        return 1
    fi

    mkdir -p "$snapshot_dir" || return 1
    local dest_copy="${snapshot_dir}/AGENTS.md"
    local dest_hash="${snapshot_dir}/AGENTS.md.sha256"

    local hash_val
    hash_val="$(_calc_sha256 "$source_file" | tr 'A-F' 'a-f' | tr -d '[:space:]')"
    local current_hash=""
    if [[ -f "$dest_hash" ]]; then
        # Standard sha256sum format is "<digest>  AGENTS.md"; extract column 1 only so the
        # trailing filename never causes a false mismatch and unnecessary re-signing.
        current_hash="$(awk 'NR==1 {print $1}' "$dest_hash" 2>/dev/null | tr 'A-F' 'a-f')"
    fi

    # Idempotent: an unchanged contract must not re-sign or append governance
    # history on every target refresh (which would dirty the root on each sync).
    if [[ -f "$dest_copy" ]] && cmp -s "$source_file" "$dest_copy" && [[ "$current_hash" == "$hash_val" ]]; then
        lock_agents_contract "$dest_copy" 2>/dev/null || true
        return 0
    fi

    # Unlock every canonical artifact before writing or signing. The signer replaces the
    # signature and SHA files, and a previous run leaves them 444 + uchg; leaving them locked
    # made `audit contract` fail with EPERM, which this helper used to suppress.
    local artifact
    for artifact in "$dest_copy" "$dest_hash" "${snapshot_dir}/AGENTS.sig" "${snapshot_dir}/AGENTS.threshold.sig"; do
        [[ -e "$artifact" ]] && unlock_agents_contract "$artifact" 2>/dev/null || true
    done

    cp "$source_file" "$dest_copy" || return 1
    echo "$hash_val" > "$dest_hash"

    # Re-sign the canonical contract with FIPS 204 ML-DSA-65.
    #
    # This looked for a COMPILED engine and silently skipped signing when it was absent, so after the
    # crate was deleted every contract sync would have left the canonical copy unsigned while
    # reporting success. The engine is Python and always present; a failed signature is reported.
    # stdin is detached: under WSL a Windows executable reads inherited stdin through /init, and a
    # non-foreground process group gets SIGTTIN — the process stops instead of failing, stalling the
    # caller indefinitely.
    if [[ -x "${REPO_DIR}/bin/ainish-context" ]]; then
        if ! (cd "${REPO_DIR}" && "${REPO_DIR}/bin/ainish-context" audit contract --threshold 1 </dev/null >/dev/null 2>&1); then
            echo "  [error] canonical AGENTS.md was copied but NOT re-signed (ainish-context audit contract failed)" >&2
            return 1
        fi
    else
        echo "  [error] canonical AGENTS.md was copied but NOT re-signed (bin/ainish-context missing)" >&2
        return 1
    fi

    # audit contract rewrites the SHA file; prove the digest it recorded is the one deployed.
    verify_canonical_contract "$source_file" "$snapshot_dir" || return 1
    for artifact in "$dest_copy" "$dest_hash" "${snapshot_dir}/AGENTS.sig" "${snapshot_dir}/AGENTS.threshold.sig"; do
        [[ -e "$artifact" ]] && lock_agents_contract "$artifact" 2>/dev/null || true
    done
    return 0
}

# Verify root AGENTS.md matches canonical snapshot
verify_canonical_contract() {
    local source_file="${1:-${REPO_DIR}/AGENTS.md}"
    local snapshot_dir="${2:-${REPO_DIR}/.agents/canonical}"
    local dest_hash="${snapshot_dir}/AGENTS.md.sha256"

    if [[ ! -f "$source_file" ]]; then
        echo -e "${BRIGHT_RED}Error: AGENTS.md not found at $source_file${RESET}" >&2
        return 1
    fi

    if [[ ! -f "$dest_hash" ]]; then
        # If no snapshot exists yet, generate one
        snapshot_canonical_contract "$source_file" "$snapshot_dir" || return 1
    fi

    local expected_hash actual_hash
    # Standard sha256sum format is "<digest>  AGENTS.md"; taking every non-whitespace
    # character kept the filename attached and produced a permanent false mismatch.
    expected_hash="$(awk 'NR==1 {print $1}' "$dest_hash" 2>/dev/null | tr 'A-F' 'a-f')"
    actual_hash="$(_calc_sha256 "$source_file" | tr -d '[:space:]')"

    if [[ "$expected_hash" != "$actual_hash" ]]; then
        echo -e "${BRIGHT_RED}❌ Integrity Mismatch: AGENTS.md differs from canonical snapshot!${RESET}" >&2
        echo -e "   Expected: $expected_hash" >&2
        echo -e "   Actual:   $actual_hash" >&2
        return 1
    fi

    return 0
}

# Restore AGENTS.md from canonical snapshot or git HEAD
restore_canonical_contract() {
    local target_file="${1:-${REPO_DIR}/AGENTS.md}"
    local snapshot_dir="${2:-${REPO_DIR}/.agents/canonical}"
    local canonical_copy="${snapshot_dir}/AGENTS.md"

    echo -e "${BRIGHT_BLUE}Restoring canonical AGENTS.md...${RESET}"
    unlock_agents_contract "$target_file" 2>/dev/null || true

    if [[ -f "$canonical_copy" ]]; then
        cp "$canonical_copy" "$target_file" || return 1
        echo -e "${GREEN}✓ Restored AGENTS.md from canonical snapshot (${canonical_copy})${RESET}"
    else
        # Fall back to git checkout
        if git -C "${REPO_DIR}" checkout -- AGENTS.md 2>/dev/null; then
            echo -e "${GREEN}✓ Restored AGENTS.md from git repository HEAD${RESET}"
            snapshot_canonical_contract "$target_file" "$snapshot_dir" || true
        else
            echo -e "${BRIGHT_RED}Error: Could not restore AGENTS.md (no snapshot or git history)${RESET}" >&2
            return 1
        fi
    fi

    lock_agents_contract "$target_file" || true
    echo -e "${BRIGHT_GREEN}🔒 AGENTS.md restored and write-protected${RESET}"
    return 0
}

# Install (or upgrade) the pre-commit guard in a target repository.
# Policy since copy-deployment: downstream repos own their AGENTS.md copy and
# may commit it freely. The guard is warn-only: it flags legacy symlink
# deployments and points to `ainish-coder --rules` for refreshes. Installing
# also REPLACES the historical blocking guard in place, so existing
# repositories self-heal on the next `ainish-coder --rules`.
install_agents_pre_commit_guard() {
    local target_dir="${1:-.}"
    local git_dir="${target_dir}/.git"

    # If target is not a git repo, skip hook installation
    if [[ ! -d "$git_dir" ]]; then
        return 0
    fi

    local hooks_dir="${git_dir}/hooks"
    mkdir -p "$hooks_dir" || return 1
    local pre_commit_hook="${hooks_dir}/pre-commit"

    local guard_start="# --- AINISH-CODER AGENTS.MD GUARD START ---"
    local guard_end="# --- AINISH-CODER AGENTS.MD GUARD END ---"

    local guard_code
    guard_code="$(cat << 'HOOK_BLOCK'
# --- AINISH-CODER AGENTS.MD GUARD START ---
# AGENTS.md here is a plain tracked COPY of the universal contract, owned by
# this repository (deployed by `ainish-coder --rules`; re-run that command to
# pull the latest from the ainish-coder root repo). Commits touching
# AGENTS.md are allowed. Repo-specific rules belong in llms.txt.
if [ -L "AGENTS.md" ]; then
    printf "[ainish-coder] WARNING: AGENTS.md is a legacy symlink. Convert it to a tracked copy: ainish-coder --rules\n" >&2
fi
# --- AINISH-CODER AGENTS.MD GUARD END ---
HOOK_BLOCK
)"

    # Already the new warn-only guard — nothing to do
    if [[ -f "$pre_commit_hook" ]] && grep -qF "plain tracked COPY" "$pre_commit_hook" 2>/dev/null; then
        return 0
    fi

    if [[ ! -f "$pre_commit_hook" ]]; then
        printf "#!/bin/sh\n\n%s\n" "$guard_code" > "$pre_commit_hook"
    elif grep -qF "$guard_start" "$pre_commit_hook" 2>/dev/null; then
        # Legacy blocking guard present — replace the guarded block in place
        local tmp_hook="${pre_commit_hook}.tmp.$$"
        GUARD_CODE="$guard_code" GUARD_START="$guard_start" GUARD_END="$guard_end" \
            awk '
                $0 == ENVIRON["GUARD_START"] { inblock=1; printf "%s\n", ENVIRON["GUARD_CODE"]; next }
                $0 == ENVIRON["GUARD_END"]   { inblock=0; next }
                !inblock
            ' "$pre_commit_hook" > "$tmp_hook"
        mv "$tmp_hook" "$pre_commit_hook"
    else
        # No guard yet — prepend right after the shebang so it runs before
        # any other hook logic (even if the existing hook exits 0 later)
        local tmp_hook="${pre_commit_hook}.tmp.$$"
        local first_line
        first_line="$(head -n 1 "$pre_commit_hook" 2>/dev/null || echo "#!/bin/sh")"
        if [[ "$first_line" =~ ^#! ]]; then
            {
                echo "$first_line"
                echo ""
                echo "$guard_code"
                echo ""
                tail -n +2 "$pre_commit_hook"
            } > "$tmp_hook"
        else
            {
                echo "#!/bin/sh"
                echo ""
                echo "$guard_code"
                echo ""
                cat "$pre_commit_hook"
            } > "$tmp_hook"
        fi
        mv "$tmp_hook" "$pre_commit_hook"
    fi

    chmod 755 "$pre_commit_hook" 2>/dev/null || chmod +x "$pre_commit_hook" 2>/dev/null || true
    echo -e "${GREEN}✓ Installed warn-only AGENTS.md pre-commit guard in ${target_dir}${RESET}"
    return 0
}
