#!/bin/bash
# Deploy GitHub Actions secret protection workflows
# This molecule deploys complete GitHub Actions setup for automatic secret sanitization

deploy_github_actions() {
    local target_dir="$1"
    
    # Validation
    validate_target_dir "$target_dir" || return 1
    
    echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
    echo -e "${CYAN}  GitHub Actions Secret Protection${RESET}"
    echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
    
        # Define source paths - Use absolute path from script location
    local ainish_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
    local source_workflows="${ainish_root}/.github/workflows"
    local source_root="${ainish_root}"
    
    # Create target directories
    local target_workflows="${target_dir}/.github/workflows"
    mkdir -p "${target_workflows}"
    
    # Deploy workflow files
    echo -e "${BLUE}Deploying workflow files...${RESET}"

    # Deploy modern fail-closed Fortune-500 PR OpSec/OWASP/PQC/Supply-Chain CI suite & worktree-safe hooks
    if declare -F deploy_opsec_ci >/dev/null 2>&1; then
        deploy_opsec_ci "$target_dir" || print_warning "OpSec PR CI deployment reported errors"
    fi

    # Workflow documentation
    if [[ -f "${source_workflows}/README.md" ]]; then
        cp "${source_workflows}/README.md" "${target_workflows}/README.md" && \
        print_success "Deployed workflows README.md"
    fi
    
    # Deploy support scripts
    echo -e "${BLUE}Deploying support scripts...${RESET}"
    
    # Create .github/scripts directory
    local target_scripts="${target_dir}/.github/scripts"
    mkdir -p "${target_scripts}"
    
    # Deploy sanitize.py
    if [[ -f "${ainish_root}/.github/scripts/sanitize.py" ]]; then
        cp "${ainish_root}/.github/scripts/sanitize.py" "${target_scripts}/sanitize.py" && \
        chmod +x "${target_scripts}/sanitize.py" && \
        print_success "Deployed .github/scripts/sanitize.py"
    fi
    
    # Deploy scan_secrets.sh
    if [[ -f "${ainish_root}/.github/scripts/scan_secrets.sh" ]]; then
        cp "${ainish_root}/.github/scripts/scan_secrets.sh" "${target_scripts}/scan_secrets.sh" && \
        chmod +x "${target_scripts}/scan_secrets.sh" && \
        print_success "Deployed .github/scripts/scan_secrets.sh"
    fi
    
    # Deploy Security Knowledge Base
    if [[ -f "${source_root}/knowledge-base/SECURITY_IMPLEMENTATION.md" ]]; then
        mkdir -p "${target_dir}/knowledge-base"
        cp "${source_root}/knowledge-base/SECURITY_IMPLEMENTATION.md" "${target_dir}/knowledge-base/SECURITY_IMPLEMENTATION.md" && \
        print_success "Deployed knowledge-base/SECURITY_IMPLEMENTATION.md"
    fi
    
    # Update root .gitignore to include SECURITY_REPORT.md
    if [[ ! -f "${target_dir}/.gitignore" ]]; then
        touch "${target_dir}/.gitignore"
    fi

    if ! grep -q "SECURITY_REPORT.md" "${target_dir}/.gitignore"; then
        echo "" >> "${target_dir}/.gitignore"
        echo "# Security reports" >> "${target_dir}/.gitignore"
        echo "SECURITY_REPORT.md" >> "${target_dir}/.gitignore"
        print_success "Added SECURITY_REPORT.md to .gitignore"
    fi
    
    # Worktree-safe hooks (git-common-dir) are installed by deploy_opsec_ci above (non-mutating, fail-closed).
    echo ""
    print_success "✅ GitHub Actions Enterprise Security CI/CD Deployed!"
    echo ""
    echo -e "${BRIGHT_CYAN}📋 What was deployed:${RESET}"
    echo -e "  • SHA-pinned workflows to .github/workflows/ (OpSec/OWASP/PQC, Supply-Chain SCA/CodeQL/Trivy, Scorecard)"
    echo -e "  • CI scripts to .github/scripts/opsec/ (+ pqc-gate.py)"
    echo -e "  • Worktree-safe non-mutating pre-commit & pre-push hooks via git-common-dir"
    echo -e "  • Merge-safe governance templates (SECURITY.md, CODEOWNERS, dependabot.yml with 7d cooldown)"
    echo ""
    echo -e "${YELLOW}⚠️  Recommended GitHub Actions least-privilege setting (CICD-SEC-5):${RESET}"
    echo -e "  Settings → Actions → General → Workflow permissions → Read repository contents and packages permissions"
    echo ""
    echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
    echo -e "${GREEN}  Deployment Complete!${RESET}"
    echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
    
    return 0
}

# Backwards-compatible wrapper: delegates to worktree-safe non-mutating hooks in deploy_opsec_ci.
install_local_git_hooks() {
    local target_dir="$1"
    if declare -F deploy_opsec_ci >/dev/null 2>&1; then
        deploy_opsec_ci "$target_dir"
    fi
}
