#!/bin/bash
# MOLECULE: Distributable PR CI OpSec, Privacy, Code-Security & Past-PR Crawler
# Deploys the zero-dependency OpSec engine, merge-safe rulebook, fail-closed PR gate
# workflow, human-in-the-loop past-PR crawler workflow, gitleaks rules, and local
# staged pre-commit hook into any enrolled git repository.

_ainish_opsec_merge_rules() {
    local src_rules="$1"
    local dst_rules="$2"
    if [[ ! -f "$dst_rules" ]]; then
        cp "$src_rules" "$dst_rules"
        return $?
    fi
    if command -v node >/dev/null 2>&1; then
        node -e '
const fs = require("node:fs");
const [srcPath, dstPath] = process.argv.slice(1);
const src = JSON.parse(fs.readFileSync(srcPath, "utf8"));
let dst;
try { dst = JSON.parse(fs.readFileSync(dstPath, "utf8")); } catch { dst = null; }
if (!dst || !Array.isArray(dst.rules)) {
  fs.writeFileSync(dstPath, JSON.stringify(src, null, 2) + "\n", "utf8");
  process.exit(0);
}
const srcIds = new Set(src.rules.map((r) => r.id));
// Keep canonical rules fresh from ainish-coder while preserving target-repo crawler/local rules.
const localOnly = dst.rules.filter((r) => r && typeof r.id === "string" && !srcIds.has(r.id));
const merged = {
  schema: src.schema,
  updatedAt: src.updatedAt,
  rules: [...src.rules, ...localOnly]
};
fs.writeFileSync(dstPath, JSON.stringify(merged, null, 2) + "\n", "utf8");
' "$src_rules" "$dst_rules"
        return $?
    fi
    cp "$src_rules" "$dst_rules"
}

_ainish_opsec_copy_managed_file() {
    local src="$1"
    local dst="$2"
    local marker="$3"
    [[ -f "$src" ]] || return 1
    if [[ ! -f "$dst" ]] || grep -qF "$marker" "$dst" 2>/dev/null; then
        mkdir -p "$(dirname "$dst")" 2>/dev/null || return 1
        cp "$src" "$dst"
        return $?
    fi
    return 0
}

deploy_opsec_ci() {
    local target_dir="${1:-.}"
    validate_target_dir "$target_dir" || return 1

    # Only deploy GitHub PR CI / pre-commit tooling into git repositories
    # (never drop .github/workflows into ~ when `--rules ~` is run on a home dir).
    if [[ ! -d "${target_dir}/.git" && ! -f "${target_dir}/.git" ]]; then
        return 0
    fi

    local target_abs
    target_abs="$(cd -P "$target_dir" 2>/dev/null && pwd)" || target_abs="$target_dir"
    local ainish_root="${REPO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"

    # Never copy over ainish-coder's own source checkout.
    if [[ "$target_abs" == "$(cd -P "$ainish_root" 2>/dev/null && pwd)" ]]; then
        return 0
    fi

    # Reject symlinked .github targets (containment invariant).
    if [[ -L "${target_abs}/.github" || -L "${target_abs}/.github/workflows" || -L "${target_abs}/.github/scripts" ]]; then
        print_warning "Refusing symlinked .github path in ${target_abs}; skipping OpSec CI deploy"
        return 1
    fi

    local src_opsec="${ainish_root}/scripts/opsec"
    local src_rules="${ainish_root}/config/opsec-rules.json"
    local src_gitleaks="${ainish_root}/config/gitleaks.dist.toml"
    local src_wf="${ainish_root}/.github/workflows"

    if [[ ! -d "$src_opsec" || ! -f "$src_rules" ]]; then
        print_warning "OpSec CI payload missing in ${ainish_root}; skipping OpSec CI deploy"
        return 1
    fi

    local dst_opsec="${target_abs}/.github/scripts/opsec"
    local dst_wf="${target_abs}/.github/workflows"
    mkdir -p "$dst_opsec" "$dst_wf" || return 1

    local f
    for f in opsec-engine.mjs opsec-gate.mjs opsec-clean.mjs opsec-crawl-prs.mjs opsec-ci.test.mjs; do
        if [[ -f "${src_opsec}/${f}" ]]; then
            cp "${src_opsec}/${f}" "${dst_opsec}/${f}" || return 1
        fi
    done
    chmod 0755 "${dst_opsec}/opsec-gate.mjs" "${dst_opsec}/opsec-clean.mjs" "${dst_opsec}/opsec-crawl-prs.mjs" 2>/dev/null || true

    # Merge canonical rulebook while preserving any target-repo learned rules.
    _ainish_opsec_merge_rules "$src_rules" "${dst_opsec}/opsec-rules.json" || return 1

    # Deploy managed fail-closed PR gate and past-PR crawler workflows.
    _ainish_opsec_copy_managed_file \
        "${src_wf}/opsec-pr-gate.yml" \
        "${dst_wf}/opsec-pr-gate.yml" \
        "Managed by ainish-coder" || return 1
    _ainish_opsec_copy_managed_file \
        "${src_wf}/opsec-pr-crawler.yml" \
        "${dst_wf}/opsec-pr-crawler.yml" \
        "Managed by ainish-coder" || return 1

    # Seed managed .gitleaks.toml only when the repo has none (or already uses ours).
    if [[ -f "$src_gitleaks" && ! -f "${target_abs}/gitleaks.toml" ]]; then
        _ainish_opsec_copy_managed_file \
            "$src_gitleaks" \
            "${target_abs}/.gitleaks.toml" \
            "Managed by ainish-coder" || true
    fi

    # Install idempotent local staged pre-commit OpSec gate hook.
    if declare -F _ainish_rules_target_hooks_dir >/dev/null 2>&1 && declare -F _ainish_rules_install_hook_block >/dev/null 2>&1; then
        local hooks_dir
        hooks_dir="$(_ainish_rules_target_hooks_dir "$target_abs")"
        if [[ -n "$hooks_dir" && ! -L "$hooks_dir" ]]; then
            local opsec_hook_block
            opsec_hook_block="$(cat <<'OPSEC_HOOK_EOF'
# --- AINISH-CODER OPSEC PRE-COMMIT START ---
# Fail-closed local OpSec, privacy, and code-security gate on staged diff.
if [ "${AINISH_OPSEC_HOOK:-on}" != "off" ] && command -v node >/dev/null 2>&1 && [ -f ".github/scripts/opsec/opsec-gate.mjs" ]; then
    node ".github/scripts/opsec/opsec-gate.mjs" --staged || exit 1
fi
# --- AINISH-CODER OPSEC PRE-COMMIT END ---
OPSEC_HOOK_EOF
)"
            _ainish_rules_install_hook_block "${hooks_dir}/pre-commit" "$opsec_hook_block" || true
        fi
    fi

    print_success "Deployed PR CI OpSec/privacy/code-security suite (.github/workflows/opsec-pr-*.yml + .github/scripts/opsec/)"
    return 0
}
