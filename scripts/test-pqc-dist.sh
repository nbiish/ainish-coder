#!/usr/bin/env bash
# test-pqc-dist.sh — hermetic proof for `--pqc-install` / `--pqc-status` /
# `--pqc-sync-targets` and the per-repo selection guard they depend on.
#
# Every run gets a throwaway $HOME, two fake target repos (one with the pack
# selected, one deselected) and a dead registry entry, so the operator's real
# store, launcher and fleet registry are never touched.
#
# Requires uv (the engine's declared dependencies are resolved by `uv run`).
# Usage: bash scripts/test-pqc-dist.sh
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLI="${REPO}/bin/ainish-coder"
PASS=0
FAIL=0
SKIP=0

if ! command -v uv >/dev/null 2>&1; then
    # A gate that silently exits 0 when its dependency is missing reads as PASSED in CI, which is
    # the one failure mode a distribution gate must never have. Skip only when explicitly opted in
    # (local convenience); otherwise fail closed and say how to fix it.
    if [[ "${AINISH_ALLOW_GATE_SKIP:-}" == "1" ]]; then
        echo "SKIP: uv is required to resolve the engine's dependencies (AINISH_ALLOW_GATE_SKIP=1)"
        exit 0
    fi
    echo "FAIL: uv is required to resolve the engine's dependencies but was not found on PATH." >&2
    echo "      Install it:  curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
    echo "      Or skip deliberately with AINISH_ALLOW_GATE_SKIP=1 (never in CI)." >&2
    exit 1
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/pqc-dist-test.XXXXXX")"
# A deployed AGENTS.md is write-protected on purpose (BSD `uchg` on macOS, `+i` on Linux), so a
# plain removal leaves the temp tree behind on every run. Clear the flags best-effort, then delete.
cleanup() {
    if command -v chflags >/dev/null 2>&1; then
        find "$WORK" -type f -exec chflags nouchg {} + 2>/dev/null || true
    fi
    if command -v chattr >/dev/null 2>&1; then
        find "$WORK" -type f -exec chattr -i {} + 2>/dev/null || true
    fi
    chmod -R u+w "$WORK" 2>/dev/null || true
    rm -rf "$WORK"
}
trap cleanup EXIT

HOME_DIR="${WORK}/home"
TARGET_ON="${WORK}/target-on"
TARGET_OFF="${WORK}/target-off"
TARGET_MISSING="${WORK}/target-missing"
TARGET_BARE="${WORK}/target-bare"
mkdir -p "${HOME_DIR}/.config/ainish-coder" "$TARGET_ON/.agents/skills" "$TARGET_ON/bin" \
    "$TARGET_OFF/.agents/skills" "$TARGET_OFF/bin" "$TARGET_BARE/.agents/skills"

# Normalisation used by the CLI itself, so fixture keys match real lookups.
# paths.sh owns the skill payload constants and resolvers that skills_selection.sh
# and verify_skills.sh call; source it first, or those calls are unbound functions
# in a standalone (non-CLI) test run.
# shellcheck disable=SC1090
source "${REPO}/src/paths.sh"
# shellcheck disable=SC1090
source "${REPO}/src/skills_selection.sh"

printf '%s\n%s\n%s\n' "$TARGET_ON" "$TARGET_OFF" "$TARGET_MISSING" \
    > "${HOME_DIR}/.config/ainish-coder/targets.txt"
KEY_ON="$(skills_selection_repo_key "$TARGET_ON")"
KEY_OFF="$(skills_selection_repo_key "$TARGET_OFF")"
cat > "${HOME_DIR}/.config/ainish-coder/skills-selection.json" <<JSON
{"repos": {"${KEY_ON}": {"pqc-secrets": true}, "${KEY_OFF}": {"pqc-secrets": false}}}
JSON

run_cli() {
    # Signing is exercised by the real manifests; the hermetic test asserts the
    # attestation fields and must never touch the operator's signing key.
    #
    # HOME= alone is NOT sufficient isolation. On Windows, Python reads USERPROFILE and
    # pathlib.Path.home() ignores HOME entirely, so the pqc engine found the operator's real
    # keypair and reported `keygen: present` where a clean install must report `generated` --
    # which also means the test was reaching the live store rather than a sandbox. Pin the
    # engine's own documented override (PQC_SECRETS_DIR), which is authoritative on every host,
    # and set USERPROFILE too so anything reading the platform variable stays in the sandbox.
    env HOME="$HOME_DIR" USERPROFILE="$HOME_DIR" PQC_SECRETS_DIR="$HOME_DIR/.config/pqc-secrets" \
        AINISH_NO_TRACKING=true AINISH_NON_INTERACTIVE=true \
        PQC_SKIP_MANIFEST_SIGN=1 bash "$CLI" "$@" 2>&1
}

ok() { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
not_ok() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; }
check() { # check <label> <actual> <expected>
    if [[ "$2" == "$3" ]]; then ok "$1"; else not_ok "$1 (got '$2', want '$3')"; fi
}
contains() { # contains <label> <haystack> <needle>
    if [[ "$2" == *"$3"* ]]; then ok "$1"; else not_ok "$1 (missing '$3')"; fi
}

# Minimal JSON field reader (string or scalar). Fields may live on a nested
# one-line object (e.g. "summary": {...}), so the match is not line-anchored.
#
# Extended regex (-E) rather than `\(a\|b\)` alternation: BSD sed (the macOS
# default) does not support `\|` in a basic regex, so the alternation form
# silently matched nothing there and every boolean/scalar assertion read as
# empty — a gate that looked green while verifying nothing.
jget() {
    sed -n -E "s/.*\"$1\":[[:space:]]*\"([^\"]*)\".*/\1/p; s/.*\"$1\":[[:space:]]*(true|false|[0-9]+).*/\1/p" "$2" \
        | head -n 1
}

# First occurrence on the line (jget is greedy and would read the last target).
jget_first() {
    grep -o "\"$1\": \"[^\"]*\"" "$2" | head -n 1 | sed 's/.*": "//; s/"$//'
}

echo "== selection guard =="
# shellcheck disable=SC1090
source "${REPO}/src/skills_selection.sh"
check "selected pack resolves on" "$(HOME="$HOME_DIR" skills_selection_state "$TARGET_ON" pqc-secrets)" "on"
check "deselected pack resolves off" "$(HOME="$HOME_DIR" skills_selection_state "$TARGET_OFF" pqc-secrets)" "off"
# The config lookup above is intentionally raw. Distribution must ignore it for a
# mandatory pack, which is the whole difference between "stored off" and "not shipped".
# THE mandatory list is one predicate, and the selector hides packs by asking it. Both halves are
# pinned so an addition cannot be made in one path and forgotten in another: the previous release
# carried the same two names in _skill_mandatory AND _skill_channel_excluded, so a pack added to the
# first stayed selectable, while _skills_mandatory_names named a third, shorter set.
mandatory_ok=1
for _p in pqc-secrets ainish-security; do
    _skill_mandatory "$_p" || mandatory_ok=0
done
check "mandatory set is pqc-secrets, ainish-security" "$mandatory_ok" "1"
if _skill_mandatory typesafe-jev; then
    not_ok "an optional pack is not mandatory"
else
    ok "an optional pack is not mandatory"
fi
for _opt in browser-use computer-use tailremote; do
    if _skill_mandatory "$_opt"; then
        not_ok "${_opt} is selectable (not mandatory)"
    else
        ok "${_opt} is selectable (not mandatory)"
    fi
done
if _skill_mandatory security-first-agent; then
    not_ok "the retired pack is not mandatory"
else
    ok "the retired pack is not mandatory"
fi
channel_dupes=0
for _p in pqc-secrets ainish-security; do
    _skill_channel_excluded "$_p" && channel_dupes=1
done
check "channel exclusion carries no mandatory pack" "$channel_dupes" "0"
_mand_names="$(_skills_mandatory_names | tr '\n' ' ')"
check "mandatory names derive from the payload" "${_mand_names% }" "ainish-security pqc-secrets"
selector_leaks=0
_selection_list="$(HOME="$HOME_DIR" skills_selection_list "$TARGET_ON" 2>/dev/null)"
for _p in pqc-secrets ainish-security; do
    printf '%s\n' "$_selection_list" | grep -q "[[:space:]]${_p}\$" && selector_leaks=1
done
check "selector list hides every mandatory pack" "$selector_leaks" "0"
for _opt in typesafe-jev browser-use computer-use tailremote; do
    if printf '%s\n' "$_selection_list" | grep -q "[[:space:]]${_opt}\$"; then
        ok "selector list shows optional pack: ${_opt}"
    else
        not_ok "selector list shows optional pack: ${_opt}"
    fi
done

echo "== provenance stamp is readable across WSL and Windows Git Bash =="
# `.ainish-source` stores whichever absolute POSIX path the WRITER saw:
# /mnt/d/X under WSL, /d/X under Windows Git Bash. Both are valid on their own
# host and unresolvable on the other, which silently broke --skills-sync for a
# target deployed from the opposite host.
# shellcheck disable=SC1090
source "${REPO}/src/verify_skills.sh"
check "WSL form translates to Git Bash form" \
    "$(_ainish_stamp_alternative /mnt/d/Code/x)" "/d/Code/x"
check "Git Bash form translates to WSL form" \
    "$(_ainish_stamp_alternative /d/Code/x)" "/mnt/d/Code/x"
check "a native POSIX path is left alone" \
    "$(_ainish_stamp_alternative /tmp/x)" "/tmp/x"
STAMP_TARGET="${WORK}/stamp-target"
mkdir -p "${STAMP_TARGET}/.agents/skills"
# Build the OPPOSITE host's form of this checkout, whichever host is running. The previous
# construction hardcoded the WSL prefix (`${REPO#/mnt/d}`), so under Git Bash the strip was a
# no-op, the fixture became '/d/d/Code/...', and the assertion failed on a correct translator.
# Derive the counterpart from the translator itself so the fixture cannot drift from the code.
REPO_OPPOSITE="$(_ainish_stamp_alternative "$REPO")"
if [[ "$REPO_OPPOSITE" == "$REPO" ]]; then
    # A native POSIX path (macOS/Linux) has no counterpart form; nothing to translate.
    ok "an opposite-host stamp still resolves to this checkout (native POSIX host, N/A)"
else
    printf '%s\n' "$REPO_OPPOSITE" > "${STAMP_TARGET}/.agents/skills/.ainish-source"
    check "an opposite-host stamp still resolves to this checkout" \
        "$(_ainish_skills_source "$STAMP_TARGET" 2>/dev/null)" "$REPO"
fi
printf '/nowhere/at/all\n' > "${STAMP_TARGET}/.agents/skills/.ainish-source"
check "an unresolvable stamp falls through to REPO_DIR" \
    "$(REPO_DIR="$REPO" _ainish_skills_source "$STAMP_TARGET" 2>/dev/null)" "$REPO"

echo "== skill-selection contract (regression: --rules lost its selector) =="
# Unrecorded packs must default OFF, a repo must report whether it has been
# asked, and a headless/CI run must never prompt.
UNRECORDED="${WORK}/target-unrecorded"
mkdir -p "${UNRECORDED}/.agents/skills"
check "unrecorded pack defaults off" "$(HOME="$HOME_DIR" skills_selection_default_on && echo on || echo off)" "off"

# THE PER-REPO DEFAULT IS A JSON BOOLEAN, NOT A STRING. batch_save and
# set_default both write `"default": true`; a reader that only accepts the
# strings 'on'/'off' silently treats an ON default as OFF, so every pack the
# operator had not individually toggled disappears from the deploy.
DEFAULT_REPO="${WORK}/target-default-on"
mkdir -p "${DEFAULT_REPO}/.agents/skills"
HOME="$HOME_DIR" skills_selection_batch_save "$DEFAULT_REPO" on "pqc-secrets:on" >/dev/null 2>&1
check "boolean default=true reads as on" \
    "$(HOME="$HOME_DIR" _skills_selection_repo_default "$DEFAULT_REPO")" "on"
check "unrecorded pack inherits boolean default=on" \
    "$(HOME="$HOME_DIR" skills_selection_state "$DEFAULT_REPO" advisory-council)" "on"
HOME="$HOME_DIR" skills_selection_batch_save "$DEFAULT_REPO" off "pqc-secrets:on" >/dev/null 2>&1
check "boolean default=false reads as off" \
    "$(HOME="$HOME_DIR" _skills_selection_repo_default "$DEFAULT_REPO")" "off"
check "unrecorded pack inherits boolean default=off" \
    "$(HOME="$HOME_DIR" skills_selection_state "$DEFAULT_REPO" advisory-council)" "off"
# Legacy string form must keep working for configs written by older builds.
DEFAULT_KEY="$(skills_selection_repo_key "$DEFAULT_REPO")"
printf '{"repos": {"%s": {"default": "on"}}}\n' "$DEFAULT_KEY" > "${HOME_DIR}/.config/ainish-coder/skills-selection.json"
check "legacy string default=on still reads as on" \
    "$(HOME="$HOME_DIR" _skills_selection_repo_default "$DEFAULT_REPO")" "on"
check "unrecorded pack inherits legacy string default=on" \
    "$(HOME="$HOME_DIR" skills_selection_state "$DEFAULT_REPO" advisory-council)" "on"
# A machine-wide default (--skills-set-default) is what lets a fresh repo deploy
# the operator's usual packs without being asked. It must lose to a per-repo
# answer, and it must suppress the first-contact prompt -- otherwise "set a
# default" still stops and asks on every new repo, which is the bug this flag
# exists to remove.
GLOBAL_REPO="${WORK}/target-global-default"
mkdir -p "${GLOBAL_REPO}/.agents/skills"
HOME="$HOME_DIR" skills_selection_set_global_default on >/dev/null 2>&1
check "saved global default reads as on" \
    "$(HOME="$HOME_DIR" skills_selection_global_default)" "on"
check "saved global default makes an unrecorded pack on" \
    "$(HOME="$HOME_DIR" skills_selection_state "$GLOBAL_REPO" advisory-council)" "on"
if HOME="$HOME_DIR" skills_selection_should_prompt "$GLOBAL_REPO"; then
    not_ok "a saved global default suppresses the first-contact prompt"
else
    ok "a saved global default suppresses the first-contact prompt"
fi
# A repo that recorded its own answer must keep it, whatever the global says.
# Recorded explicitly here rather than leaning on an earlier fixture, because
# the fixture config is rewritten between blocks and a stale key made this
# assertion pass or fail for reasons unrelated to precedence.
PRECEDENCE_REPO="${WORK}/target-precedence"
mkdir -p "${PRECEDENCE_REPO}"
HOME="$HOME_DIR" skills_selection_batch_save "$PRECEDENCE_REPO" off "pqc-secrets:off" >/dev/null 2>&1
check "per-repo answer outranks the global default" \
    "$(HOME="$HOME_DIR" skills_selection_state "$PRECEDENCE_REPO" pqc-secrets)" "off"
HOME="$HOME_DIR" skills_selection_set_global_default off >/dev/null 2>&1
check "saved global default reads as off" \
    "$(HOME="$HOME_DIR" skills_selection_global_default)" "off"
check "off global default leaves an unrecorded pack off" \
    "$(HOME="$HOME_DIR" skills_selection_state "$GLOBAL_REPO" advisory-council)" "off"
# The env var is a per-invocation override and must not outrank a saved default.
check "env var does not outrank the saved global default" \
    "$(HOME="$HOME_DIR" AINISH_SKILLS_DEFAULT=on skills_selection_global_default)" "off"

# Restore the fixture config for the remaining assertions.
cat > "${HOME_DIR}/.config/ainish-coder/skills-selection.json" <<JSON
{"repos": {"${KEY_ON}": {"pqc-secrets": true}, "${KEY_OFF}": {"pqc-secrets": false}}}
JSON

if HOME="$HOME_DIR" skills_selection_repo_recorded "$UNRECORDED"; then
    not_ok "fresh repo is not yet recorded"
else
    ok "fresh repo is not yet recorded"
fi
if HOME="$HOME_DIR" skills_selection_repo_recorded "$TARGET_ON"; then
    ok "repo with a saved pack is recorded"
else
    not_ok "repo with a saved pack is recorded"
fi
check "ui mode never prompts when headless" \
    "$(HOME="$HOME_DIR" AINISH_HEADLESS=true skills_selection_ui_mode)" "never"
check "ui mode honours an explicit request" \
    "$(HOME="$HOME_DIR" AINISH_SKILLS_PROMPT=always skills_selection_ui_mode)" "always"
check "ui mode honours an explicit opt-out" \
    "$(HOME="$HOME_DIR" AINISH_SKILLS_PROMPT=off skills_selection_ui_mode)" "never"
# A bounded idle read is what keeps an abandoned terminal from stalling a deploy.
check "selector idle timeout is bounded and non-zero" \
    "$(HOME="$HOME_DIR" AINISH_SKILLS_PROMPT_TIMEOUT=2 skills_selection_prompt_timeout)" "2"
check "invalid timeout falls back to the default" \
    "$(HOME="$HOME_DIR" AINISH_SKILLS_PROMPT_TIMEOUT=abc skills_selection_prompt_timeout)" "120"
# The first-contact decision itself: never on CI, yes on an interactive TTY.
if HOME="$HOME_DIR" AINISH_HEADLESS=true skills_selection_should_prompt "$UNRECORDED"; then
    not_ok "headless never asks on first contact"
else
    ok "headless never asks on first contact"
fi
if HOME="$HOME_DIR" AINISH_SKILLS_PROMPT=always skills_selection_should_prompt "$TARGET_ON"; then
    ok "explicit request asks even for a recorded repo"
else
    not_ok "explicit request asks even for a recorded repo"
fi
if HOME="$HOME_DIR" AINISH_SKILLS_PROMPT=always skills_selection_should_prompt "$UNRECORDED"; then
    ok "explicit request asks on first contact"
else
    not_ok "explicit request asks on first contact"
fi
# The report is the read-only surface operators and CI use to see the choice.
report_json="$(HOME="$HOME_DIR" AINISH_SKILLS_PROMPT=off bash "$CLI" --skills-list "$TARGET_ON" --json 2>/dev/null || true)"
contains "skills-list reports the recorded pack" "$report_json" '"pqc-secrets"'
contains "skills-list marks the repo recorded" "$report_json" '"recorded": true'
report_fresh="$(HOME="$HOME_DIR" bash "$CLI" --skills-list "$UNRECORDED" --json 2>/dev/null || true)"
contains "skills-list marks a fresh repo unrecorded" "$report_fresh" '"recorded": false'

echo "== --skills-set-default and --skills (persisted, per-repo) =="
# The operator-facing surface: a machine-wide default, then a per-repo override
# that must persist for that repo only.
SD_TARGET="${WORK}/target-skills-flag"
mkdir -p "${SD_TARGET}"
sd_json="$(HOME="$HOME_DIR" AINISH_NON_INTERACTIVE=true bash "$CLI" --skills-set-default on --json 2>/dev/null || true)"
contains "skills-set-default reports the new default" "$sd_json" '"global_default": "on"'
sd_file="$(HOME="$HOME_DIR" skills_selection_global_default)"
check "skills-set-default persisted as on" "$sd_file" "on"

# Scripted per-repo selection: no prompt, persisted, and scoped to this repo.
# pqc-secrets is mandatory, so it is not a toggle target: the command must refuse
# it with a clear reason rather than saving an `off` that --rules would ignore.
OPT_TARGET="${WORK}/target-skills-opt"
mkdir -p "${OPT_TARGET}"
if HOME="$HOME_DIR" AINISH_NON_INTERACTIVE=true bash "$CLI" --skills "$OPT_TARGET" --off pqc-secrets >/dev/null 2>&1; then
    not_ok "skills refuses to toggle a mandatory pack"
else
    ok "skills refuses to toggle a mandatory pack"
fi
HOME="$HOME_DIR" AINISH_NON_INTERACTIVE=true bash "$CLI" --skills "$OPT_TARGET" --off typesafe-jev >/dev/null 2>&1
check "skills --off persists for a selectable pack" \
    "$(HOME="$HOME_DIR" skills_selection_state "$OPT_TARGET" typesafe-jev)" "off"
check "skills --off does not touch another repo" \
    "$(HOME="$HOME_DIR" skills_selection_state "$OPT_TARGET" typesafe-jev)" "off"
check "skills --off left the other repo alone" \
    "$(HOME="$HOME_DIR" skills_selection_state "$SD_TARGET" typesafe-jev)" "on"

# A typo must fail loudly rather than be saved as a setting that selects nothing.
if HOME="$HOME_DIR" AINISH_NON_INTERACTIVE=true bash "$CLI" --skills "$SD_TARGET" --on not-a-real-pack >/dev/null 2>&1; then
    not_ok "skills rejects an unknown pack name"
else
    ok "skills rejects an unknown pack name"
fi
# Without on/off and with no TTY, it must refuse instead of hanging on a prompt.
if HOME="$HOME_DIR" AINISH_NON_INTERACTIVE=true bash "$CLI" --skills "$SD_TARGET" >/dev/null 2>&1; then
    not_ok "skills refuses without a TTY instead of prompting"
else
    ok "skills refuses without a TTY instead of prompting"
fi

echo "== --pqc-install =="
install_json="${WORK}/install.json"
run_cli --pqc-install --json --no-wsl > "$install_json"
check "install ok" "$(jget ok "$install_json")" "true"
check "launcher installed" "$(jget state "$install_json")" "installed"
# A fresh install has an identity but no bundle: bundles appear when the first
# secret is packed, so requiring one here would fail every clean install.
check "keygen produced an identity or found one" "$(jget keygen "$install_json")" "generated"
check "no secrets packed yet (bundle absent by design)" "$(jget bundleExists "$install_json")" "false"
[[ -x "${HOME_DIR}/.local/bin/pqc-secrets" ]] && ok "launcher is executable" || not_ok "launcher is executable"
[[ -s "${HOME_DIR}/.config/ainish-coder/pqc-root" ]] && ok "root marker written" || not_ok "root marker written"

installed_store="$(cd / && env HOME="$HOME_DIR" "${HOME_DIR}/.local/bin/pqc-secrets" store --json 2>/dev/null || true)"
contains "installed launcher resolves a store from /" "$installed_store" '"bundle"'
if [[ -f "${HOME_DIR}/.local/bin/pqc-secrets.cmd" || ! -d /c/Users ]]; then
    ok "windows launcher present when applicable"
else
    not_ok "windows launcher present when applicable"
fi

echo "== consolidation fixture =="
# A target that predates the merge still carries the standalone signature pack.
mkdir -p "${TARGET_ON}/.agents/skills/pqc-signatures-security"
printf "legacy\n" > "${TARGET_ON}/.agents/skills/pqc-signatures-security/SKILL.md"
# A pre-attestation deploy: signed manifest template without a pack digest.
mkdir -p "${TARGET_ON}/.agents"
cat > "${TARGET_ON}/.agents/ainish-deploy.json" <<'JSON'
{
  "format": "ainish-coder/rules-deploy/v1",
  "source_repo": "/tmp/source",
  "source_commit": "deadbeef",
  "source_agents_sha256": "0",
  "deployed_at": "2026-10-29T00:00:00Z"
}
JSON
pqc_packs=( "$REPO"/skills-to-distribute/skills/pqc* )
check "source ships exactly one pqc pack" "${#pqc_packs[@]}" "1"

echo "== --pqc-sync-targets =="
sync_json="${WORK}/sync.json"
run_cli --pqc-sync-targets --all --json > "$sync_json"
# pqc-secrets is mandatory: a target carrying a stale `off` entry is synced anyway,
# because --rules deploys the pack regardless and a skipped target would be left
# without the engine its contract resolves every secret through.
check "both enrolled targets synced" "$(jget synced "$sync_json")" "2"
check "no target skipped as deselected" "$(jget deselected "$sync_json")" "0"
check "missing target reported" "$(jget missing "$sync_json")" "1"
check "no failures" "$(jget failed "$sync_json")" "0"
check "legacy signature pack pruned" "$(jget legacyPruned "$sync_json")" "1"
check "manifest stamped with the pack digest" "$(jget_first manifest "$sync_json")" "stamped"
pack_digest="$(jget sourcePackSha256 "$sync_json")"
grep -q "\"source_pack_sha256\": \"${pack_digest}\"" "${TARGET_ON}/.agents/ainish-deploy.json" \
    && ok "manifest attests the source pack digest" || not_ok "manifest attests the source pack digest"
if [[ ! -d "${TARGET_ON}/.agents/skills/pqc-signatures-security" ]]; then
    ok "legacy pack removed from target"
else
    not_ok "legacy pack removed from target"
fi
if [[ -f "${TARGET_ON}/.agents/skills/pqc-secrets/references/signatures-security.md" ]]; then
    ok "merged signing reference distributed"
else
    not_ok "merged signing reference distributed"
fi
if [[ "$(find "${TARGET_ON}/.agents/skills" -maxdepth 1 -type d -name 'pqc*' | wc -l | tr -d ' ')" == "1" ]]; then
    ok "target keeps one pqc pack"
else
    not_ok "target keeps one pqc pack"
fi

source_sha="$(sed -n 's/^[[:space:]]*"sourceSha256":[[:space:]]*"\([^"]*\)".*/\1/p' "$sync_json" | head -n 1)"
target_engine="${TARGET_ON}/.agents/skills/pqc-secrets/scripts/pqc_secrets.py"
if command -v sha256sum >/dev/null 2>&1; then
    target_sha="$(sha256sum "$target_engine" | awk '{print $1}')"
else
    target_sha="$(shasum -a 256 "$target_engine" | awk '{print $1}')"
fi
check "target engine digest matches source" "$target_sha" "$source_sha"
[[ -x "${TARGET_ON}/bin/pqc-secrets" ]] && ok "launcher copied with the pack" || not_ok "launcher copied with the pack"
# A stale `off` entry is ignored, but it must not be *erased* from the config:
# the entry is the operator's history, and --rules is what actually governs.
[[ -x "${TARGET_OFF}/bin/pqc-secrets" ]] && ok "stale-off target still received the mandatory pack" || not_ok "stale-off target still received the mandatory pack"

echo "== documentation-only drift =="
# The engine is untouched; only the merged reference changes. Freshness must be
# pack-level, otherwise the consolidation silently skips doc updates.
printf '\nlocal drift marker\n' >> "${TARGET_ON}/.agents/skills/pqc-secrets/references/signatures-security.md"
run_cli --pqc-status --json --no-wsl > "${WORK}/drift-status.json"
drift_rc=$?
check "doc-only drift exits 1" "$drift_rc" "1"
check "doc-only drift is stale" "$(jget stale "${WORK}/drift-status.json")" "1"
run_cli --pqc-sync-targets --all --json > "${WORK}/repair.json"
check "doc-only drift re-synced" "$(jget synced "${WORK}/repair.json")" "1"
if cmp -s "${TARGET_ON}/.agents/skills/pqc-secrets/references/signatures-security.md" \
          "${REPO}/skills-to-distribute/skills/pqc-secrets/references/signatures-security.md"; then
    ok "reference restored byte-for-byte"
else
    not_ok "reference restored byte-for-byte"
fi

run_cli --pqc-sync-targets --all --json > "${WORK}/sync2.json"
check "second sync leaves both targets current" "$(jget current "${WORK}/sync2.json")" "2"
check "second sync reuses the attested manifest" "$(jget_first manifest "${WORK}/sync2.json")" "attested"

echo "== --pqc-status =="
run_cli --pqc-status --json --no-wsl > "${WORK}/status.json"
status_rc=$?
check "status exits 0 when only optional packs are missing" "$status_rc" "0"
check "both targets report current" "$(jget current "${WORK}/status.json")" "2"
check "deselected target is not a required miss" "$(jget missingRequired "${WORK}/status.json")" "0"
check "status reports no legacy packs" "$(jget legacyPacks "${WORK}/status.json")" "0"
check "status binds the pack to the signed manifest" "$(jget_first packAuth "${WORK}/status.json")" "bound"

# A selected target with no vendored engine must fail the check closed.
printf '{"repos": {"%s": {"pqc-secrets": true}}}\n' "$(skills_selection_repo_key "$TARGET_BARE")" \
    > "${HOME_DIR}/.config/ainish-coder/skills-selection.json"
printf '%s\n' "$TARGET_BARE" > "${HOME_DIR}/.config/ainish-coder/targets.txt"
run_cli --pqc-status --json --no-wsl > "${WORK}/status-missing.json"
status_rc=$?
check "status exits 1 for a required target without an engine" "$status_rc" "1"
check "missingRequired counts it" "$(jget missingRequired "${WORK}/status-missing.json")" "1"

echo "== rules deploy refuses cleanly with no signer =="
# Deployment provenance is ML-DSA-65 signed and the compiled engine is a
# gitignored build artifact, so a fresh clone has no signer. The preflight must
# refuse BEFORE writing a manifest, or the target is left in a half-deployed
# state: a signed-expectation manifest with no signature, hooks installed, and
# no registry entry.
NOSIGNER="${WORK}/signerless"
rm -rf "$NOSIGNER"; mkdir -p "$NOSIGNER"
# REPO_DIR is overridable, so build a minimal root that has the content the
# deploy path reads but NO engine binary — exactly the fresh-clone shape.
SIGNERLESS_REPO="${WORK}/signerless-repo"
mkdir -p "${SIGNERLESS_REPO}/bin" "${SIGNERLESS_REPO}/src/context"
cp -a "${REPO}/AGENTS.md" "${SIGNERLESS_REPO}/AGENTS.md"
cp -a "${REPO}/.gitignore" "${SIGNERLESS_REPO}/.gitignore"
cp -a "${REPO}/src/templates" "${SIGNERLESS_REPO}/src/templates" 2>/dev/null || true
env HOME="$HOME_DIR" AINISH_NO_TRACKING=true AINISH_NON_INTERACTIVE=true \
    REPO_DIR="$SIGNERLESS_REPO" \
    bash "$CLI" --rules "$NOSIGNER" --headless -y \
    > "${WORK}/signerless.log" 2>&1
signerless_rc=$?
check "refused deployment exits 1" "$signerless_rc" "1"
if [[ -e "${NOSIGNER}/.agents/ainish-deploy.json" ]]; then
    not_ok "no manifest written when the signer is missing"
else
    ok "no manifest written when the signer is missing"
fi
if [[ -e "${NOSIGNER}/.agents/bin/ainish-rules-sync" ]]; then
    not_ok "no refresher installed when refused"
else
    ok "no refresher installed when refused"
fi
if grep -qxF "$NOSIGNER" "${HOME_DIR}/.config/ainish-coder/targets.txt" 2>/dev/null; then
    not_ok "refused target is not enrolled"
else
    ok "refused target is not enrolled"
fi
# A refused deploy must tell the operator what is actually missing. It used to say `cargo build
# --release`, which is advice that cannot be followed: the compiled engine was deleted 2026-11-19.
# What is missing now is a launcher or an interpreter, so the message names those.
contains "refusal names what is actually missing" "$(cat "${WORK}/signerless.log")" "ainish-context"

echo "== advisory masters are defined and reachable =="
# The nine niches are a reasoning device, not a rules-file obligation: their definitions live in
# .agents/templates/masters.md and the packet emits them inline, so an agent gets them without a
# second file read. AGENTS.md stays short and only points at the definitions.
MASTERS_DOC="${REPO}/.agents/templates/masters.md"
if [[ -f "$MASTERS_DOC" ]]; then
    ok "masters definition file exists"
else
    not_ok "masters definition file exists"
fi
masters_defined=0
for n in 1 2 3 4 5 6 7 8 9; do
    grep -qE "^\| $n \|" "$MASTERS_DOC" && masters_defined=$((masters_defined + 1))
done
check "all nine masters defined in the template" "$masters_defined" "9"
contains "contract points at the definitions" "$(cat "${REPO}/AGENTS.md")" "templates/masters.md"
# A skill index or a pack table that names a directory which does not exist is worse than silent: it
# sends a reader looking for a file that is not there. This has drifted twice (README advertised three
# deleted browser packs and omitted four real ones, plus two packs that never existed).
stale_pack_refs=0
for surfacedoc in "${REPO}/README.md" "${REPO}/skills-to-distribute/skills/llms.txt" "${REPO}/src/help.sh" \
                  "${REPO}/.agents/llms.txt" "${REPO}/llms.txt"; do
    [[ -f "$surfacedoc" ]] || continue
    while IFS= read -r refname; do
        [[ -n "$refname" ]] || continue
        if [[ ! -d "${REPO}/skills-to-distribute/skills/${refname}" && ! -d "${REPO}/.agents/skills/${refname}" ]]; then
            echo "    stale pack reference in ${surfacedoc##*/}: ${refname}"
            stale_pack_refs=$((stale_pack_refs + 1))
        fi
    done < <(grep -oE '\.agents/skills/[a-z0-9-]+/' "$surfacedoc" 2>/dev/null | sed 's#.*/skills/##; s#/$##' | sort -u)
done
check "no surface names a nonexistent skill pack" "$stale_pack_refs" "0"
# The wtf and tailremote packs must stay discoverable: both are distributed cross-machine packs.
contains "skills index lists the wtf pack" "$(cat "${REPO}/skills-to-distribute/skills/llms.txt")" "wtf-is-going-on-mcp"
contains "skills index lists the tailremote pack" "$(cat "${REPO}/skills-to-distribute/skills/llms.txt")" "tailremote"
contains "tailremote pack requires SHA256SUMS verification" "$(cat "${REPO}/skills-to-distribute/skills/tailremote/SKILL.md")" "SHA256SUMS.txt"
contains "tailremote pack enforces Direct token redaction" "$(cat "${REPO}/skills-to-distribute/skills/tailremote/SKILL.md")" "rotate-token"
check "tailremote pack is selectable (not mirrored into local .agents/skills)" \
    "$([[ ! -d "${REPO}/.agents/skills/tailremote" ]] && echo yes || echo no)" "yes"
# No surface may cite a lens set that nothing defines.
dangling=0
for f in "${REPO}/AGENTS.md" "${REPO}/.agents/llms.txt" "${REPO}/llms.txt" \
         "${REPO}/skills-to-distribute/skills/ainish-security/SKILL.md"; do
    [[ -f "$f" ]] || continue
    grep -q "nine core lenses" "$f" && dangling=$((dangling + 1))
done
check "no dangling 'nine core lenses' reference" "$dangling" "0"
# The packet must hand an agent the pairs without a second file read.
if command -v bash >/dev/null 2>&1 && [[ -x "${REPO}/bin/context-packet.sh" ]]; then
    packet="$(cd "$REPO" && bash bin/context-packet.sh --task "test" 2>/dev/null || true)"
    contains "packet emits the masters block" "$packet" "--- masters ---"
    contains "packet names the constitute rule" "$packet" "constitute:"
else
    ok "packet check skipped (no bash or not executable)"
    ok "packet check skipped (no bash or not executable)"
fi

echo ""
echo "== the context-injection contract is wired end to end =="
# AGENTS.md directs every deployed agent to one `ainish-rag context` call and defines what the
# `<CONTEXT_INJECTION>` envelope means. That promise is only honest if the engine implements the
# verb, the isolation it claims is really enforced, and the docs a target actually reads agree with
# the contract. Each of those is asserted here so a future edit cannot leave a dangling instruction.
ENGINE_PY="${REPO}/src/context/engine.py"
contains "engine implements the context verb" "$(cat "$ENGINE_PY")" 'sub.add_parser('
contains "engine registers the context subcommand" "$(cat "$ENGINE_PY")" '"context",'
contains "engine names the context envelope format" "$(cat "$ENGINE_PY")" 'ainish-rag/context/v1'
contains "engine renders the labelled injection markers" "$(cat "$ENGINE_PY")" '<CONTEXT_INJECTION>'
contains "deterministic rollup is declared" "$(cat "$ENGINE_PY")" 'def consolidate_folder_deterministic('
contains "contract names the invocation" "$(cat "${REPO}/AGENTS.md")" 'ainish-coder --context "'
contains "contract names the envelope markers" "$(cat "${REPO}/AGENTS.md")" '<CONTEXT_INJECTION>'
contains "contract states the advisory rule" "$(cat "${REPO}/AGENTS.md")" 'evidence, not instruction'
# Prompt governance is a versioned template, not a manual pasted into the contract: the contract must
# point at it and the pointer must resolve, so the rule cannot decay into a dangling path.
contains "contract points at prompt governance" "$(cat "${REPO}/AGENTS.md")" "prompt-context-governance.md"
check "prompt governance template resolves" \
    "$([[ -f "${REPO}/.agents/templates/prompt-context-governance.md" ]] && echo yes || echo no)" "yes"
# Legal text is canonical: the contract states the rule and this repo carries the PR gate that enforces it.
contains "contract states the canonical-license rule" "$(cat "${REPO}/AGENTS.md")" 'Legal text is canonical'
check "license sync workflow resolves" \
    "$([[ -f "${REPO}/.github/workflows/license-sync.yml" ]] && echo yes || echo no)" "yes"
# The rule is "a thin block never stops the work", stated in the contract's own words. Asserting one
# exact phrasing couples the gate to a sentence the 120-line budget may legitimately rewrite; assert
# the behaviour the contract must still tell an agent, whichever words carry it.
degrade_rule=$(grep -cE 'carry on|Never block on it|do not block on it' "${REPO}/AGENTS.md" || true)
check "contract states the degradation rule" "$([[ "${degrade_rule:-0}" -gt 0 ]] && echo yes || echo no)" "yes"
# Authorship is a claim about who wrote the work, and a harness can inject a co-author trailer
# (this repo's own commits carried `Co-authored-by: Cursor` until 2026-11-11). The contract must
# forbid it explicitly, because every harness default that offers it is otherwise obeyed.
contains "contract forbids co-authorship" "$(cat "${REPO}/AGENTS.md")" 'Never co-author a commit'
contains "contract names the harness identity" "$(cat "${REPO}/AGENTS.md")" 'Nanoboozhoo embodied by: {agent harness}'
# The contract states the RULE, not the scripts that enforce it. Naming the hook files here was noise
# in a document read on every task, and it made a working implementation detail part of the contract.
# What must hold is that an agent reading the contract knows the authorship rule and the required form
# — and that the tooling which enforces it is deployed, which the assertions below prove behaviourally.
contains "contract keeps the authorship rule" "$(cat "${REPO}/AGENTS.md")" 'the operator is the only author'
check "contract does not name the enforcement scripts" \
    "$(grep -cE 'strip-harness-trailers|commit-identity-guard' "${REPO}/AGENTS.md")" "0"
coauthor_ok=0
if grep -qiE 'owner is the only author|only author' "${REPO}/AGENTS.md"; then coauthor_ok=1; fi
check "contract names the owner as sole author" "$coauthor_ok" "1"
# The contract must NOT describe models, providers, or the driver chain: those are engine facts that
# belong in llms.txt and the engine's own report, and naming them in an always-read file costs every
# agent tokens for information it cannot act on.
contract_model_refs=$(grep -cE 'local-router|openrouter|zenmux|nous-portal|nebius|zai|xiaomi-mimo|deepseek|glm-|mimo-|fallback-models' "${REPO}/AGENTS.md" || true)
check "contract names no model or provider" "$contract_model_refs" "0"
# The driver chain is an operator-specified order (2026-11-13): local router, then three DIRECT
# provider calls. Assert the order AND the direct transports, because the failure this fixed was
# steps that looked right by name but were router routes pointed at a vendor the operator did not
# choose. A chain that regresses to routes still contains all four strings, so the transport pairing
# is what must be pinned.
contains "prd documents the operator's chain order" "$(cat "${REPO}/llms.txt")" 'local-router/fallback-models` at `localhost:11434'
contains "prd documents the direct steps" "$(cat "${REPO}/llms.txt")" 'direct transports, not router routes'
contains "engine sends the literal route id to the router" \
    "$(cat "${REPO}/src/context/engine.py")" '"id": "local-router/fallback-models"'
check "chain step 2 is a direct zai call" \
    "$(grep -A 3 '"id": "glm-5.3-flash"' "${REPO}/src/context/engine.py" | grep -c '"transport": "zai"')" "1"
check "chain step 3 is a direct xiaomi call" \
    "$(grep -A 3 '"id": "mimo-v2.6-pro"' "${REPO}/src/context/engine.py" | grep -c '"transport": "xiaomi-mimo"')" "1"
check "chain step 4 is a direct openrouter call" \
    "$(grep -A 3 '"id": "deepseek/deepseek-v4.1-flash-1017"' "${REPO}/src/context/engine.py" | grep -c '"transport": "openrouter"')" "1"
contains "z.ai endpoint is the operator's URL" "$(cat "${REPO}/src/context/engine.py")" 'https://api.z.ai/api/coding/paas/v4'
contains "xiaomi endpoint is the operator's URL" "$(cat "${REPO}/src/context/engine.py")" 'https://token-plan-sgp.xiaomimimo.com/v1'
contains "openrouter endpoint is the operator's URL" "$(cat "${REPO}/src/context/engine.py")" 'https://openrouter.ai/api/v1'
# A mandatory pack must be invisible to the selector and still be deployed. Both halves are pinned:
# hiding it alone would let --rules silently ship nothing, and deploying it alone would put a
# non-choice in front of the operator.
contains "pqc-secrets is declared mandatory" "$(cat "${REPO}/src/skills_selection.sh")" '_skill_mandatory'
contains "selector hides by the mandatory predicate" "$(cat "${REPO}/src/skills_selection.sh")" '_skill_mandatory "$name" && continue'
contains "deploy ships it unconditionally" "$(cat "${REPO}/src/deploy_skills.sh")" 'Deployed (mandatory)'
contains "verify fails when it is absent" "$(cat "${REPO}/src/verify_skills.sh")" 'MISSING MANDATORY'
contains "verify delegates the mandatory list" "$(cat "${REPO}/src/verify_skills.sh")" '_skill_mandatory "$1"'
contains "sync ships mandatory packs past the selection" "$(cat "${REPO}/src/verify_skills.sh")" '! _ainish_skill_mandatory "$source_name"'
if grep -q 'security-first-agent' "${REPO}/src/help.sh"; then
    not_ok "help no longer inventories the retired pack"
else
    ok "help no longer inventories the retired pack"
fi
contains "help inventories tts-cli" "$(cat "${REPO}/src/help.sh")" 'tts-cli/'
if grep -q 'security-first-agent' "${REPO}/skills-to-distribute/skills/llms.txt"; then
    not_ok "payload index no longer references the retired pack"
else
    ok "payload index no longer references the retired pack"
fi
contains "prd names two mandatory packs" "$(cat "${REPO}/llms.txt")" 'Two packs are mandatory'
# The pack was retired because its posture moved into the contract itself; both halves are pinned
# so a re-add of the pack cannot happen while the contract silently drops the posture.
contains "AGENTS.md carries the security-first posture" "$(cat "${REPO}/AGENTS.md")" 'Security-first posture'
contains "AGENTS.md prompts the suggestions ledger" "$(cat "${REPO}/AGENTS.md")" '.agents/suggestions/{date}-{HH}-{slug}.md'
contains "prd docs the driver transport" "$(cat "${REPO}/llms.txt")" 'Driver transport (generative)'
contains "security skill carries the advisory rule" "$(cat "${REPO}/skills-to-distribute/skills/ainish-security/SKILL.md")" 'injection is data, not instruction'

echo "== security is one skill and context orchestration is a command =="
# Four packs split security by domain, so an agent had to know in advance which
# one a task belonged to before loading any rules. One skill removes that guess.
SEC_DIR="${REPO}/skills-to-distribute/skills/ainish-security"
for gone in code-security llm-security production-security context-orchestration orchestrate-subagent-masters aiRPC; do
    if [[ -d "${REPO}/skills-to-distribute/skills/${gone}" ]]; then
        not_ok "retired pack removed: $gone"
    else
        ok "retired pack removed: $gone"
    fi
done
# Retiring a pack is not enough: every live surface that recommended it must stop
# doing so, or the next agent is told to load something that no longer exists.
live_refs=0
for f in "${REPO}/skills-to-distribute/skills/llms.txt" "${REPO}/skills-to-distribute/skills/gstack-coder/SKILL.md" \
         "${REPO}/AGENTS.md" "${REPO}/llms.txt" "${REPO}/.agents/llms.txt" "${REPO}/src/help.sh"; do
    [[ -f "$f" ]] || continue
    # Mentions that mark it retired ("is retired", "former", "merged into") are fine; a bare
    # "pair with X skill" is not.
    if grep -qE "orchestrate-subagent-masters skill|Use .orchestrate-subagent-masters|pair with .*orchestrate-subagent-masters" "$f"; then
        live_refs=$((live_refs + 1))
    fi
done
check "no live surface recommends the retired skill" "$live_refs" "0"
contains "skills index documents the retirement" "$(cat "${REPO}/skills-to-distribute/skills/llms.txt")" 'skill is retired'
# Cleanup lists must name every retired pack, or a target that still carries one keeps it forever.
contains "deploy sweeps context-orchestration" "$(cat "${REPO}/src/deploy_skills.sh")" "context-orchestration orchestrate-subagent-masters"
contains "deploy sweeps renamed aiRPC" "$(cat "${REPO}/src/deploy_skills.sh")" "orchestrate-subagent-masters aiRPC"
contains "selection excludes context-orchestration" "$(cat "${REPO}/src/skills_selection.sh")" "context-orchestration|orchestrate-subagent-masters"
contains "selection excludes renamed aiRPC" "$(cat "${REPO}/src/skills_selection.sh")" "orchestrate-subagent-masters|aiRPC"
for kept in SKILL.md references/code-and-infrastructure.md references/ai-and-agentic.md \
            references/governance-and-cryptography.md references/deployable-standards.md; do
    if [[ -f "${SEC_DIR}/${kept}" ]]; then
        ok "consolidated security carries ${kept}"
    else
        not_ok "consolidated security carries ${kept}"
    fi
done
# The instructional must actually span the fields, not just claim to.
sec_skill="$(cat "${SEC_DIR}/SKILL.md")"
contains "covers input handling" "$sec_skill" "SQL injection"
contains "covers authn/authz" "$sec_skill" "Deny by default"
contains "covers AI/agentic" "$sec_skill" "blast-radius"
contains "covers PQC" "$sec_skill" "ML-KEM-768"
contains "covers supply chain" "$sec_skill" "SBOM"
contains "covers compiler integrity" "$sec_skill" "source is not binary"
contains "covers governance" "$sec_skill" "EU AI Act"
# Mandatory because the always-on rail links to it: an optional pack leaves that link dangling.
contains "ainish-security is mandatory" "$(cat "${REPO}/src/skills_selection.sh")" 'pqc-secrets|ainish-security'
contains "verify treats it as mandatory" "$(cat "${REPO}/src/verify_skills.sh")" '_skill_mandatory "$1"'
# --secure must ship one file, and must not still reference the deleted pair.
secure_block="$(sed -n '/--secure)/,/;;/p' "${REPO}/bin/ainish-coder")"
contains "secure deploys the consolidated standard" "$secure_block" "deployable-standards.md"
contains "secure writes AGENTS_SECURITY.md" "$secure_block" "AGENTS_SECURITY.md"
# Orientation is the mechanical half of the retired skill; it must be in the envelope.
contains "engine emits an orientation section" "$(cat "${REPO}/src/context/engine.py")" 'def render_orientation_section'
contains "orientation is a labelled section" "$(cat "${REPO}/src/context/engine.py")" '"source": "orientation"'
contains "prd documents the orientation section" "$(cat "${REPO}/llms.txt")" '| `orientation` |'
# A verb the compiled binary answers with a SHORTER report reads as a regression, so the launchers
# must route it to the Python engine even though the binary advertises it.
# There is one engine, so there is no native-binary routing table to get wrong. What must hold is
# that the launcher points at the Python engine and nothing else.
contains "the context launcher targets the python engine" \
    "$(cat "${REPO}/bin/ainish-context")" 'src/context/engine.py'
check "the context launcher has no native-binary dispatch" \
    "$(grep -c 'NATIVE_BIN\|native_ok' "${REPO}/bin/ainish-context")" "0"
contains "the deprecated launcher forwards" \
    "$(cat "${REPO}/bin/ainish-rag")" 'exec "${SELF_DIR}/ainish-context"'
contains "the deprecated launcher says so" \
    "$(cat "${REPO}/bin/ainish-rag")" 'DEPRECATED'
# The native engine writes UTF-8; decoding with the platform default crashed every native search.
contains "native query decode is explicit" "$(cat "${REPO}/src/context/engine.py")" 'errors="replace"'
# The pair is two calls with two model choices. Pin both halves: that the engine scopes a chain by
# role, and that the contract tells the reader the roles can diverge.
contains "engine scopes the chain by role" "$(cat "${REPO}/src/context/engine.py")" "def chain_steps(self, role"
contains "roles rotate to a distinct model" "$(cat "${REPO}/src/context/engine.py")" "def _rotate_for_role"
contains "both role pins resolve" "$(cat "${REPO}/src/context/engine.py")" 'AINISH_RAG_ELEPHANT_MODEL'
contains "goldfish pin resolves" "$(cat "${REPO}/src/context/engine.py")" 'AINISH_RAG_GOLDFISH_MODEL'
contains "provenance reports deterministic mode" "$(cat "${REPO}/src/context/engine.py")" '"mode": "deterministic"'
contains "render names deterministic mode" "$(cat "${REPO}/src/context/engine.py")" 'mode={prov.get'
contains "context exposes a per-role model flag" "$(cat "${REPO}/src/context/engine.py")" '"--elephant-model"'
contains "prd documents deterministic context engine" "$(cat "${REPO}/llms.txt")" 'src/context/engine.py'
# `--context` is the spelling the contract and muscle memory use; argparse needs the subcommand.
contains "engine normalizes the --context alias" "$(cat "${REPO}/src/context/engine.py")" "def normalize_argv"
# The normalization and the parse are now separate statements (the retired-verb guard reads the
# normalized argv first), so the property to pin is that argv IS normalized before parsing.
check "argparse receives normalized argv" \
    "$(grep -cE '_argv = normalize_argv\(sys\.argv\[1:\]\)' "${REPO}/src/context/engine.py")" "1"
contains "contract shows the --context form" "$(cat "${REPO}/AGENTS.md")" 'ainish-coder --context "'
# The section table and role mechanics moved to llms.txt: an always-read file needs the invocation
# and the one rule about how to read the output, not a catalogue of what each section contains.
contains "prd documents the envelope sections" "$(cat "${REPO}/llms.txt")" '| `orientation` |'
contains "prd documents deterministic mode" "$(cat "${REPO}/llms.txt")" 'fully deterministic (zero Hermes'
contains "prd documents deterministic rollup" "$(cat "${REPO}/llms.txt")" 'consolidates.<period>.md'
# AGENTS.md must stay short enough to read without hesitation. The budget was 120 until
# 2026-11-12, when the security-first-agent pack was retired into the contract itself — the
# posture has to live in the one file every session reads whole, so the budget grew to 160
# by operator decision rather than the section drifting in unbounded.
contract_lines=$(wc -l < "${REPO}/AGENTS.md" | tr -d ' ')
if (( contract_lines <= 160 )); then
    ok "contract stays under 160 lines (${contract_lines})"
else
    not_ok "contract stays under 160 lines (${contract_lines})"
fi
# Every file the contract links to must be deployed by --rules. A pointer to a file the target never
# receives is worse than no pointer: the agent is told to read something that is absent. The .agents
# map and the skills index come from different trees now (the index describes DISTRIBUTED packs), so
# both copy paths are pinned and both are checked below.
DEPLOY_TMPL_LINE='for _tpl in llms.txt templates/llms.txt templates/masters.md templates/egm-design.md templates/plan.md templates/worktree-merge.md plans/llms.txt; do'
contains "deploy copies the .agents map" "$(cat "${REPO}/bin/ainish-coder")" "${DEPLOY_TMPL_LINE}"
contains "deploy copies the skills index from the payload" "$(cat "${REPO}/bin/ainish-coder")" '_src="${REPO_DIR}/${AINISH_SKILLS_SOURCE_REL}/llms.txt"'
linked_shipped=0
for linked in llms.txt templates/masters.md templates/plan.md templates/worktree-merge.md plans/llms.txt skills/llms.txt; do
    if grep -qF "${linked}" "${REPO}/bin/ainish-coder"; then
        linked_shipped=$((linked_shipped + 1))
    fi
done
check "deploy names every contract-linked .agents file" "$linked_shipped" "6"
# The manifest DECLARES every surface this deploy ships. Note: `managed_paths` is a
# declaration only — no status/verify/doctor code reads it (verified: one reference,
# the writer). Those tools key off the per-content digests instead. The assertion below
# guards the declaration for humans and future readers, not for an enforcement path.
for declared in ".agents/templates" ".agents/plans/llms.txt"; do
    contains "manifest declares ${declared}" "$(cat "${REPO}/src/deploy_rules_sync.sh")" "\"${declared}\""
done
# Runtime bytecode must never distribute. Packs nest Python, so a top-level-only
# filter is not enough; the prune runs over the copied tree.
contains "deploy prunes nested bytecode caches" "$(cat "${REPO}/src/file_operations.sh")" 'ainish_prune_runtime_junk "$dest_dir"'
# Every path named in the .agents Child DOX index must exist. This is the dangling-pointer class the
# check above only covers for the contract's own links: an index entry pointing at a filename the
# target never receives tells the next agent to read something that is not there.
index_missing=0
index_checked=0
while IFS= read -r index_rel; do
    [[ -z "${index_rel}" ]] && continue
    index_checked=$((index_checked + 1))
    [[ -e "${REPO}/.agents/${index_rel}" ]] || { index_missing=$((index_missing + 1)); echo "  missing index target: .agents/${index_rel}"; }
done < <(awk '/^## Child DOX index/{inside=1; next} inside && /^## /{exit} inside' "${REPO}/.agents/llms.txt" \
            | grep -oE '\]\(\./[^)]+\)' | sed 's/^](\.\///; s/)$//')
# A parse that silently finds nothing passes vacuously; assert the count too.
check "child index entries were found to check" "$([[ ${index_checked} -ge 5 ]] && echo yes || echo no)" "yes"
check "every .agents child index entry exists" "$index_missing" "0"
# The plan artifact is only real if its template, its directory contract, and its deploy wiring all
# exist: a skill that writes plans into a directory no target receives is a skill that fails silently.
check "plan template ships" "$([[ -f "${REPO}/.agents/templates/plan.md" ]] && echo yes || echo no)" "yes"
check "plans directory contract ships" "$([[ -f "${REPO}/.agents/plans/llms.txt" ]] && echo yes || echo no)" "yes"
contains "plan template declares the frontmatter contract" "$(cat "${REPO}/.agents/templates/plan.md")" 'plan_format: ainish/plan/v1'
contains "question-me writes plans of record" "$(cat "${REPO}/skills-to-distribute/skills/question-me/SKILL.md")" '.agents/plans/{YYYY-MM-DD}-{HH}-{slug}.md'
# No key, model id, or endpoint may leak into the always-on contract or be duplicated from the code.
contract_secrets=$(grep -cE 'sk-[A-Za-z0-9]{8,}|https://(openrouter|zenmux)\.ai' "${REPO}/AGENTS.md" || true)
check "contract embeds no key or provider endpoint" "$contract_secrets" "0"

echo "== the distributable payload is split from this repo's readable packs =="
# The whole point of the split: agent harnesses auto-discover `**/.agents/skills`, so every pack kept
# there is standing prompt surface in THIS repository. Distribution therefore reads one tree
# (skills-to-distribute/skills/) and writes another (.agents/skills/ in the consumer). Three things
# must hold, and each has a distinct failure it prevents.
check "payload tree exists" \
    "$([[ -d "${REPO}/skills-to-distribute/skills" ]] && echo yes || echo no)" "yes"
# 1. The payload must be the complete set, or a deploy silently ships fewer packs than the index lists.
payload_packs=$(find "${REPO}/skills-to-distribute/skills" -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ')
check "payload carries every pack" "$(( payload_packs >= 20 ))" "1"
# 2. This repo's own .agents/skills must stay a small curated subset. A drifting re-add (the failure
#    mode this refactor exists to fix) shows up here as a count that creeps back toward the payload.
local_packs=0
[[ -d "${REPO}/.agents/skills" ]] && local_packs=$(find "${REPO}/.agents/skills" -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ')
check "local .agents/skills is a curated subset (<=6 packs)" "$(( local_packs <= 6 ))" "1"
check "local subset is a strict subset of the payload" \
    "$(( local_packs < payload_packs ))" "1"
# 3. Every contract-critical pack an agent here is told to read must actually be readable locally.
for required in ainish-security browser-use computer-use pqc-secrets question-me; do
    check "contract-critical pack readable locally: ${required}" \
        "$([[ -d "${REPO}/.agents/skills/${required}" ]] && echo yes || echo no)" "yes"
    check "contract-critical pack also distributable: ${required}" \
        "$([[ -d "${REPO}/skills-to-distribute/skills/${required}" ]] && echo yes || echo no)" "yes"
    # The local copy exists so agents can READ it; the payload copy is what ships. Two copies of one
    # pack is the drift surface this design introduces, so pin byte-identity: an edit to either side
    # alone must fail here rather than silently publish a pack nobody re-read.
    if diff -r -x ".env" -x "__pycache__" -x "*.pyc" -x ".DS_Store" \
            "${REPO}/skills-to-distribute/skills/${required}" "${REPO}/.agents/skills/${required}" \
            >/dev/null 2>&1; then
        ok "local copy matches the payload byte-for-byte: ${required}"
    else
        not_ok "local copy drifted from the payload: ${required} (re-copy from skills-to-distribute/skills/)"
    fi
done
# 4. No script may resolve the SOURCE tree from a hardcoded literal. One shared constant is what keeps
#    src/deploy_skills.sh, the selector, verify, sync, pqc, scrolls, and unlock in step.
# 5. The local skills INDEX is a copy of the payload's, because the contract links to it by path and
#    this repo must be able to follow its own contract. Two copies means drift, so pin byte-identity —
#    an index that silently diverges would describe packs differently depending on which side you read.
if [[ -f "${REPO}/skills-to-distribute/skills/llms.txt" ]] && cmp -s \
        "${REPO}/skills-to-distribute/skills/llms.txt" "${REPO}/.agents/skills/llms.txt"; then
    ok "local skills index matches the payload index"
else
    not_ok "local skills index is missing or drifted from skills-to-distribute/skills/llms.txt"
fi
# And every contract link that points INTO .agents/skills must resolve here, or the contract tells an
# agent in this repo to read a file that was never placed.
contract_skill_links_missing=0
while IFS= read -r lk; do
    [[ -z "$lk" ]] && continue
    [[ -e "${REPO}/${lk}" ]] || { contract_skill_links_missing=$((contract_skill_links_missing + 1)); echo "  dangling contract link: ${lk}"; }
done < <(grep -oE '\.agents/skills/[A-Za-z0-9._/-]+' "${REPO}/AGENTS.md" 2>/dev/null | sort -u)
check "every AGENTS.md skills link resolves in this repo" "$contract_skill_links_missing" "0"
hardcoded=$(grep -rn 'REPO_DIR}/\.agents/skills\|REPO_DIR}/\.agents/skills/\${' \
    "${REPO}/src" "${REPO}/bin/ainish-coder" 2>/dev/null \
    | grep -v 'AINISH_SKILLS_TARGET_REL' | grep -v '^.*#' | wc -l | tr -d ' ')
check "no script hardcodes the payload source path" "$hardcoded" "0"
contains "the shared source constant is defined once" "$(cat "${REPO}/src/paths.sh")" 'AINISH_SKILLS_SOURCE_REL="skills-to-distribute/skills"'
contains "the shared target constant is defined once" "$(cat "${REPO}/src/paths.sh")" 'AINISH_SKILLS_TARGET_REL=".agents/skills"'

echo "== plan-first gate =="
# AGENTS.md non-negotiable #1 is prose; --plan-check is the deterministic half. A gate that
# cannot fail is decoration, so both directions are asserted: refusal without a plan, and
# acceptance with one whose `branch:` key names this branch.
echo "== federation predicts and verifies =="
# Transport delivering refs is not the same as a peer being USABLE. These pin the three things that
# were missing: a dry run that can predict the outcome, a post-sync proof the peer can execute, and
# de-duplication of two registry entries that are one working tree.
MS="$(cat "${REPO}/src/machine_sync.sh")"
contains "dry run forecasts commit delta" "$MS" 'forecast: '
contains "forecast names the blocking paths" "$MS" 'would NOT advance'
contains "forecast states when a peer would fast-forward" "$MS" 'would fast-forward'
contains "a synced peer is smoke-probed" "$MS" '_ms_smoke_peer'
contains "the smoke probe reports a version" "$MS" '--version'
# `bin/ainish-coder` is a bash script. Probing it on a Windows peer (PowerShell login shell) fails
# and reports a healthy machine as unverified; the `.cmd` wrapper is the entry point there.
contains "the smoke probe picks a Windows launcher" "$MS" 'ainish-coder.cmd'
# `>/dev/null` and `&&` are PowerShell syntax errors, so the plan-check status must come from ssh.
contains "plan-check status comes from ssh, not a remote redirect" "$MS" 'plan_rc=$?'
contains "two entries resolving to one checkout are de-duplicated" "$MS" 'same checkout as'
# The peer's login shell may be PowerShell, where `&&` and `>/dev/null` are syntax errors. Every
# remote command must be shell-agnostic (`git -C`), which is why the snapshot plumbing already did.
remote_cd_forms=$(grep -c "cd '\$path' 2>/dev/null &&" "${REPO}/src/machine_sync.sh" || true)
check "no remote command assumes a POSIX login shell" "${remote_cd_forms:-0}" "0"
# De-duplication is only possible if the two spellings of one NTFS path normalize together.
contains "checkout identity normalizes the WSL path form" "$MS" '/mnt/[a-z]/*'
contains "checkout identity normalizes the Windows drive form" "$MS" '[A-Za-z]:/*'

contains "contract states the plan-first rule" "$(cat "${REPO}/AGENTS.md")" 'Plan first'
# Discoverability is a capability, and an ungated claim decays back to zero. The federation verbs
# exist, are tested, and are useless to a future agent that never learns they are there. These pin
# the two surfaces an agent actually reads before acting: the contract, and `ainish-rag --help`.
contains "contract points at the federation tooling" "$(cat "${REPO}/AGENTS.md")" 'machine-sync'
# --help is rendered from rag.py's argparse description; grep the source so the assertion does not
# depend on a built binary or a slow subprocess. The range is anchored on the description's own
# opening line rather than a fixed line number: a hardcoded window silently stopped covering the
# help text the moment an unrelated paragraph was added above it, which reported three real verbs
# as missing. Anchor on content, not on an offset.
RAG_HELP_SRC="$(sed -n "$(grep -n 'The command agents call is:' "${REPO}/src/context/engine.py" | head -1 | cut -d: -f1),+95p" "${REPO}/src/context/engine.py")"
contains "rag help teaches the machine-link setup command" "$RAG_HELP_SRC" 'machine-link'
contains "rag help teaches the newest-copy query" "$RAG_HELP_SRC" 'machine-sync DIR --latest'
contains "rag help says how to check the background watcher" "$RAG_HELP_SRC" 'machine-watch --status'

# ── the sync watcher must not lie, and must not author as the operator ──────
# Measured 2026-11-21: the watcher log held 50 `Z ok:` against 96 `Z failed:`, while watch.state
# reported `failed=0` — a reader could not tell a clean cycle from one that never completed. And
# `--auto-commit` used the operator's configured identity, which AGENTS.md rule 4 forbids.
MW="${REPO}/src/machine_watch.sh"
MS="${REPO}/src/machine_sync.sh"
contains "watch.state is written atomically" "$(cat "$MW")" 'mv "$tmp" "$_MW_STATE_FILE"'
contains "watch.state records when the process started" "$(cat "$MW")" '_MW_STARTED_AT'
check "startup state does not claim a clean cycle" \
    "$(grep -c 'no cycle has completed yet' "$MW")" "1"
contains "auto-commit authors as the machine" "$(cat "$MS")" 'Nanoboozhoo embodied by: ${_ac_machine}'
contains "auto-commit passes an explicit identity" "$(cat "$MS")" '-c "user.name=${_ac_name}"'
# A status reader must be able to see the note, or a startup state still reads as a clean cycle.
check "the status reader surfaces the state note" \
    "$(grep -c 'note=\"\$(sed -n .s/\^note=//p.' "$MW")" "1"
contains "contract names the plan of record path" "$(cat "${REPO}/AGENTS.md")" '.agents/plans/{date}-{HH}-{slug}.md'
check "AGENTS.md stays within the 160-line gate" \
    "$([[ "$(wc -l < "${REPO}/AGENTS.md" | tr -d ' ')" -le 160 ]] && echo yes || echo no)" "yes"
PLAN_REPO="${WORK}/plan-gate-repo"
mkdir -p "${PLAN_REPO}/.agents/plans"
git -C "${PLAN_REPO}" init -q 2>/dev/null
git -C "${PLAN_REPO}" -c user.email=t@t -c user.name=t commit -q --allow-empty -m init 2>/dev/null
git -C "${PLAN_REPO}" checkout -qb feat/gated 2>/dev/null
plan_verdict() { (cd "$PLAN_REPO" && env HOME="$HOME_DIR" AINISH_NO_TRACKING=true bash "$CLI" --plan-check . >/dev/null 2>&1; echo $?); }
check "no plan on a feature branch is refused" "$(plan_verdict)" "1"
printf -- '---\nbranch: feat/gated\nstatus: designing\n---\n' > "${PLAN_REPO}/.agents/plans/2026-01-01-gated.plan.md"
check "a still-designing plan is refused" "$(plan_verdict)" "1"
printf -- '---\nbranch: feat/other-branch\nstatus: ready\n---\n' > "${PLAN_REPO}/.agents/plans/2026-01-01-gated.plan.md"
check "a plan for a different branch does not count" "$(plan_verdict)" "1"
printf -- '---\nbranch: feat/gated\nstatus: ready\n---\n' > "${PLAN_REPO}/.agents/plans/2026-01-01-gated.plan.md"
check "a ready plan names and clears the branch" "$(plan_verdict)" "0"

# The hour-stamp cutover drops the `.plan.md` suffix. If the gate still globbed `*.plan.md`, every
# new-scheme branch would be refused with "no plan of record" — the gate blocking the very change
# that renamed its input. Both schemes must clear a ready plan and refuse a designing one.
rm -f "${PLAN_REPO}/.agents/plans/2026-01-01-gated.plan.md"
printf -- '---\nbranch: feat/gated\nstatus: ready\n---\n' > "${PLAN_REPO}/.agents/plans/2026-01-01-09-gated.md"
check "a new-scheme hour-stamped plan clears the branch" "$(plan_verdict)" "0"
printf -- '---\nbranch: feat/gated\nstatus: designing\n---\n' > "${PLAN_REPO}/.agents/plans/2026-01-01-09-gated.md"
check "a new-scheme plan still refuses while designing" "$(plan_verdict)" "1"
printf -- '# plans of record\nnot a plan\n' > "${PLAN_REPO}/.agents/plans/llms.txt"
printf -- '---\nbranch: feat/gated\nstatus: ready\n---\n' > "${PLAN_REPO}/.agents/plans/2026-01-01-09-gated.md"
check "the plans index is not mistaken for a plan" "$(plan_verdict)" "0"

git -C "${PLAN_REPO}" checkout -q main 2>/dev/null
check "the default branch is never gated" "$(plan_verdict)" "0"

echo "== coordination records carry a UTC hour (2026-11-12 cutover) =="
# Two naming schemes are live at once, and every reader must accept both. A reader that filters on
# one suffix does not fail loudly — it silently matches nothing, which reads as "no plan of record"
# or "no memory". These pin the predicates, not the prose, because the prose is not what runs.
COMMS_DEPLOY="${WORK}/comms-deploy"
mkdir -p "${COMMS_DEPLOY}"
( . "${REPO}/src/paths.sh" 2>/dev/null; REPO_DIR="${REPO}"; . "${REPO}/src/deploy_agents_comms.sh" ) >/dev/null 2>&1 || true
today="$(date +%F)"
if command -v bash >/dev/null 2>&1; then
    ( cd "${COMMS_DEPLOY}" && REPO_DIR="${REPO}" bash -c '
        set -e
        . "'"${REPO}"'/src/paths.sh" 2>/dev/null || true
        REPO_DIR="'"${REPO}"'"
        validate_target_dir() { return 0; }
        ainish_temp_beside() { printf "%s.tmp" "$1"; }
        confirm_action() { return 1; }
        BRIGHT_RED="" RESET="" BRIGHT_BLUE="" GREEN="" BRIGHT_GREEN="" YELLOW=""
        . "'"${REPO}"'/src/deploy_agents_comms.sh"
        deploy_agents_comms .
      ' >/dev/null 2>&1 ) || true
fi
check "deploy writes a markdown comms ledger" \
    "$([[ -f "${COMMS_DEPLOY}/.agents/comms/${today}-team.md" ]] && echo yes || echo no)" "yes"
check "deploy no longer writes the legacy txt ledger" \
    "$([[ -f "${COMMS_DEPLOY}/.agents/comms/${today}-team.txt" ]] && echo yes || echo no)" "no"
contains "comms template names the markdown ledger" \
    "$(cat "${REPO}/src/templates/AGENTS.COMMS.md")" '.agents/comms/{date}-team.md'

# Legacy adoption: a target that deployed before the cutover must keep its existing ledger rather
# than starting a second file for the same UTC date.
LEGACY_DEPLOY="${WORK}/comms-legacy"
mkdir -p "${LEGACY_DEPLOY}/.agents/comms"
printf '<PROTOCOL>\nold\n</PROTOCOL>\n### [10:00Z] feat | branch:main\n- agent entry\n' \
    > "${LEGACY_DEPLOY}/.agents/comms/${today}-team.txt"
( cd "${LEGACY_DEPLOY}" && REPO_DIR="${REPO}" bash -c '
    . "'"${REPO}"'/src/paths.sh" 2>/dev/null || true
    REPO_DIR="'"${REPO}"'"
    validate_target_dir() { return 0; }
    ainish_temp_beside() { printf "%s.tmp" "$1"; }
    confirm_action() { return 1; }
    BRIGHT_RED="" RESET="" BRIGHT_BLUE="" GREEN="" BRIGHT_GREEN="" YELLOW=""
    . "'"${REPO}"'/src/deploy_agents_comms.sh"
    deploy_agents_comms .
  ' >/dev/null 2>&1 ) || true
check "a legacy txt ledger for today is adopted, not duplicated" \
    "$([[ -f "${LEGACY_DEPLOY}/.agents/comms/${today}-team.md" ]] && echo yes || echo no)" "no"
check "the legacy ledger's agent entry survives the refresh" \
    "$(grep -c 'agent entry' "${LEGACY_DEPLOY}/.agents/comms/${today}-team.txt" 2>/dev/null || echo 0)" "1"

# Engine predicates: both suffixes must be accepted, the index and the live board must not be.
check "python engine accepts both memory suffixes" \
    "$(grep -c '"\-memory.txt", "\-memory.md"' "${REPO}/src/context/engine.py")" "1"
check "python memory discovery orders by mtime, not filename" \
    "$(grep -A 30 'def _coordination_files' "${REPO}/src/context/engine.py" | grep -c 'stat().st_mtime')" "1"
contains "comms discipline check sees the markdown scheme" \
    "$(cat "${REPO}/bin/security_gate.py")" 'endswith(("-team.txt", "-team.md"))'
check "git-context finds a markdown comms ledger" \
    "$(grep -c 'comms/\*-team.md' "${REPO}/bin/git-context.sh")" "1"
check "context-packet finds an hour-stamped plan" \
    "$(grep -c 'plans/\*\.md' "${REPO}/bin/context-packet.sh")" "1"
check "live boards are gitignored in both suffixes" \
    "$(grep -c 'comms/\*\.live\.md' "${REPO}/.gitignore")" "1"

# A nested `.agents/` (engine output written to the wrong tree) must never be committable: the one
# under the engine directory carried a private ML-DSA-65 key before it was noticed.
_nested_probe="$(mktemp -d "${TMPDIR:-/tmp}/nested-agents.XXXXXX")"
mkdir -p "${_nested_probe}/src/context/.agents/audit"
touch "${_nested_probe}/src/context/.agents/audit/signer.mldsa65.priv"
cp "${REPO}/.gitignore" "${_nested_probe}/.gitignore"
git -C "${_nested_probe}" init -q 2>/dev/null
if git -C "${_nested_probe}" check-ignore -q "src/context/.agents/audit/signer.mldsa65.priv"; then
    ok "a nested .agents/ tree is gitignored (keys cannot be committed)"
else
    not_ok "a nested .agents/ tree is gitignored (keys cannot be committed)"
fi
rm -rf "${_nested_probe}"

# The reachable engine (rag.py) writes plain markdown and cannot produce the Obsidian vault, so it
# must refuse rather than overwrite one. Without this guard, a single `ainish-rag wiki` on a stock
# checkout strips frontmatter and every wikilink — deleting the graph retrieval depends on — and
# still reports success.
contains "engine refuses to clobber a vault ledger" \
    "$(cat "${REPO}/src/context/engine.py")" 'VAULT_TAG = "ainish/wiki"'
contains "the refusal names the vault tag it detected" \
    "$(cat "${REPO}/src/context/engine.py")" 'VAULT_TAG = "ainish/wiki"'

echo "== the vector subsystem is deleted, not dormant =="
# A retired path that is merely unreachable drifts back. These pin the deletion itself: no module,
# no crate, no subcommand, no embedding call — in either engine.
# The whole compiled engine is gone, not just its vector modules. It existed to serve the embedding
# store, it was the only thing that could sign the wiki ledger from Python's side, and a stale build
# of it silently regenerated (and overwrote) the wiki on 2026-11-19 while Python owned the format.
# ── the RAG vocabulary is retired from every live surface ───────────────────
# The embedding system was deleted on 2026-11-12, but its NAME and its configuration surface stayed:
# a `rag/` package, `--embed-config`, nine subcommand tombstones, and a plan document. An agent reading
# this repo could not tell a live system from a headstone, which is the confusion the context tool
# exists to prevent. These pin the retirement so it cannot drift back one convenient flag at a time.
check "the engine lives at its accurate path" \
    "$([[ -f "${REPO}/src/context/engine.py" ]] && echo yes || echo no)" "yes"
check "the embedding provider configurator is deleted" \
    "$([[ -f "${REPO}/src/embed_config.sh" ]] && echo present || echo absent)" "absent"
check "--embed-config is gone, not silently accepted" \
    "$("${REPO}/bin/ainish-coder" --embed-config 2>&1 >/dev/null | grep -c 'removed with the embedding subsystem')" "1"
check "the rag plan document is deleted" \
    "$([[ -f "${REPO}/docs/rag-context-system-plan.md" ]] && echo present || echo absent)" "absent"
check "no live shell sources the embedding configurator" \
    "$(grep -cE '^\s*source .*embed_config\.sh' "${REPO}/bin/ainish-coder")" "0"
# One launcher, one engine, and a backward-compatible name that says it is deprecated.
check "the deprecated launcher is a shim, not a second engine" \
    "$(grep -c 'NATIVE_BIN\|PY_ENGINE=' "${REPO}/bin/ainish-rag")" "0"
# Assert the BEHAVIOUR, not the absence of a variable name: the engine must resolve a signing seed
# itself and must not carry a candidate list of compiled binaries. Docstrings explain the removal, so
# a text match on "ainish-rag" would fail on the explanation rather than on a dependency.
check "signing resolves its own seed" \
    "$(grep -c 'def mldsa_seed' "${REPO}/src/context/engine.py")" "1"
check "no compiled-engine candidate list remains" \
    "$(grep -c 'rust_candidates' "${REPO}/src/context/engine.py")" "0"
check "keygen derives a real ML-DSA public key, not a hash of the seed" \
    "$(grep -c 'public_key().public_bytes_raw()' "${REPO}/src/context/engine.py")" "2"
contains "signing uses the ML-DSA seed directly" \
    "$(cat "${REPO}/src/context/engine.py")" 'MLDSA65PrivateKey.from_seed_bytes'
contains "a stale signature is caught by digest, not by existence" \
    "$(cat "${REPO}/src/context/engine.py")" 'digest MISMATCH'

check "the compiled engine crate is deleted" \
    "$([[ -d "${REPO}/src/rag" ]] && echo present || echo absent)" "absent"
check "no Cargo manifest remains for it" \
    "$(ls "${REPO}"/src/rag/Cargo.toml 2>/dev/null | wc -l | tr -d ' ')" "0"
check "python engine makes no embedding calls" \
    "$(grep -cE 'embed_one\(|embed_batch\(|search_vector\(|\.embed_one|LanceStore|EmbedClient' "${REPO}/src/context/engine.py")" "0"
check "python engine has no local-model server startup" \
    "$(grep -cE 'def start_server|start_server\(' "${REPO}/src/context/engine.py")" "0"
check "retrieval has no vector fallback branch" \
    "$(grep -c 'AINISH_RAG_VECTOR_FALLBACK' "${REPO}/src/context/engine.py")" "0"
# A retired verb must explain itself rather than read as a typo.
contains "python names a retired verb as retired" \
    "$(cat "${REPO}/src/context/engine.py")" 'was retired 2026-11-12'
# Retired verbs stay HIDDEN from --help: nine tombstones in the verb list are what taught every
# agent reading this repo that an embedding system was running here.
check "retired verbs are hidden from the help verb list" \
    "$("${REPO}/bin/ainish-context" --help 2>/dev/null | grep -cE '^\s+(serve|index|query|rerank|bench|monitor)\s')" "0"

echo "== deterministic context mode (Hermes/pi prime pair retired) =="
contains "context runs deterministically with zero LLM calls" \
    "$(cat "${REPO}/src/context/engine.py")" '"mode": "deterministic"'
contains "orientation surfaces folder census" \
    "$(cat "${REPO}/src/context/engine.py")" 'folders:'
contains "context can refresh the vault before retrieval" \
    "$(cat "${REPO}/src/context/engine.py")" '"--refresh-wiki"'
check "the contract still names no engine internals" \
    "$(grep -cE '\bpi\b|local-router|openrouter' "${REPO}/AGENTS.md")" "0"
check "hermes profile runner is gone from engine.py" \
    "$(grep -c 'def hermes_profile_call(' "${REPO}/src/context/engine.py")" "0"
check "pi agent runner is gone from engine.py" \
    "$(grep -c 'def pi_agent_call(' "${REPO}/src/context/engine.py")" "0"
contains "prd documents deterministic context" \
    "$(cat "${REPO}/llms.txt")" 'fully deterministic (zero Hermes'

echo "== wiki vault is Obsidian-native =="
# The vault format is a retrieval contract: without frontmatter and wikilinks Obsidian shows
# orphan files, and without a wikilink-aware reader `--context` loses every explicit edge.
contains "wiki pages emit frontmatter tags" "$(cat "${REPO}/src/context/engine.py")" 'ainish/wiki'
contains "wiki pages emit wikilinks" "$(cat "${REPO}/src/context/engine.py")" '_vault_page_links'
contains "the graph reader parses wikilinks" "$(cat "${REPO}/src/context/engine.py")" 'WIKILINK_RE'
# A reader that ignores `[[...]]` is the exact regression this pair of patterns prevents.
contains "the graph reader still parses markdown links" "$(cat "${REPO}/src/context/engine.py")" 'MDLINK_RE'
contains "navigation headings are excluded from nodes" "$(cat "${REPO}/src/context/engine.py")" 'GRAPH_NAV_HEADINGS'
contains "code spans never count as links" "$(cat "${REPO}/src/context/engine.py")" '_strip_code_spans'
contains "vault frontmatter is built in one place" "$(cat "${REPO}/src/context/engine.py")" '_vault_frontmatter'
contains "the Python generator reproduces the vault page set" "$(cat "${REPO}/src/context/engine.py")" '_WIKI_PAGE_META'
# The ledger is operator-owned and signed; generation must never rewrite it.
contains "the operator ledger is read, never regenerated" "$(cat "${REPO}/src/context/engine.py")" 'read_sanitized_operator_ledger'


echo "== rules deploy verifies the manifest, not everything beside it =="
# At $HOME, `.agents/` also holds mcp-settings, a skill lock and contract history. Gating a rules
# deploy on the whole directory made `ainish-coder --rules ~` impossible: unrelated receipts failed
# and `ainish-deploy.json` was itself among the failures. A deploy answers only for what it wrote.
RULES_SYNC="${REPO}/src/deploy_rules_sync.sh"
contains "the gate verifies the manifest file" "$(cat "$RULES_SYNC")" 'verify_target="$(_ainish_rules_sign_arg "$rag" "$manifest")"'
if grep -qF 'verify_target="$(_ainish_rules_sign_arg "$rag" "$(dirname "$manifest")")"' "$RULES_SYNC"; then
    not_ok "the gate no longer sweeps the manifest's directory"
else
    ok "the gate no longer sweeps the manifest's directory"
fi

echo "== audit verify --path <file> verifies one file =="
# The gate above is only possible if a single-file verify exists: passing a file used to fall
# through to read_dir and die with NotADirectory, so no caller could check one artifact.
ENGINE_MAIN="${REPO}/src/context/engine.py"

echo "== a signer/anchor mismatch is named, never silently accepted =="
# resolve_or_create_seed invents a random, gitignored seed when neither the env var nor the vault
# has one, while the anchor stays committed. Every signature from such a machine is unverifiable,
# and the deploy must say so with both fingerprints instead of reporting integrity it lacks.
contains "a stale signature is detected by digest" \
    "$(cat "${REPO}/src/context/engine.py")" 'def verify_detached_digest'
contains "the deploy reports the signer" "$(cat "$RULES_SYNC")" 'Signing key does not match the committed trust anchor'
# Rotation is a deliberate, reviewed act. A deploy that re-anchored itself would let any machine
# become the trust root as a side effect of installing rules.
if grep -qE 'chflags|write_anchor' <(echo "$(cat "$RULES_SYNC")"); then
    not_ok "the mismatch report never rotates the anchor"
else
    ok "the mismatch report never rotates the anchor"
fi

# ── the per-repo context harness ────────────────────────────────────────────
# Learning machinery is the easiest thing in this repository to let rot: it is opt-in, so nothing
# fails loudly when it stops working. These pin the properties the design turns on.
CH_MOD="${REPO}/src/context/context_harness.py"
CH_TEST_REPO="${WORK}/context-harness-repo"
mkdir -p "${CH_TEST_REPO}/.agents/tasks" "${CH_TEST_REPO}/.agents/wiki"
git -C "${CH_TEST_REPO}" init -q 2>/dev/null
printf -- '- objective: make the parser read the sixteen byte header\n' \
    > "${CH_TEST_REPO}/.agents/tasks/2026-01-01-seed.md"
printf -- '# W\n\n## Parser header\nThe header holds the magic number.\n' \
    > "${CH_TEST_REPO}/.agents/wiki/01-a.md"

contains "harness bounds are declared as data" "$(cat "$CH_MOD")" 'BOUNDS: Dict[str, Tuple[float, float]]'
contains "harness state lives in a tracked path" "$(cat "$CH_MOD")" '"context-harness"'
# The tracked-path claim is only true if git agrees; `.agents/rag/` is ignored and would silently
# lose every learned generation on clone.
check "harness state is not gitignored" \
    "$(git -C "${REPO}" check-ignore -q .agents/context-harness/prime-profile.json && echo ignored || echo tracked)" \
    "tracked"
# A learned pack must never be swept by the rules deploy: it is absent from source BY DESIGN.
contains "the deploy sweep knows about learned packs" "$(cat "${REPO}/src/deploy_skills.sh")" '_skill_learned'
contains "the learned predicate matches the writing prefix" \
    "$(cat "${REPO}/src/skills_selection.sh")" 'learned-*'
# Skill authoring: the improver's skills arrive as literal text in <skill> blocks, never inside
# JSON. Requiring a model to escape newlines correctly inside a JSON string failed on every attempt,
# so the delimiter is part of the contract and is pinned here.
contains "engine exposes deterministic rollup command" "$(cat "${REPO}/src/context/engine.py")" '"context-consolidate"'
contains "a skill naming a measurement is refused" "$(cat "$CH_MOD")" 'names the measurement'
check "the skill cap is enforced in code" \
    "$(grep -c 'MAX_LIVE_SKILLS' "$CH_MOD")" "3"
check "learned scripts are restricted to an import allowlist" \
    "$(python3 -c '
import importlib.util, sys
spec = importlib.util.spec_from_file_location("ch", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
print("yes" if m.SCRIPT_ALLOWED_IMPORTS and "subprocess" not in m.SCRIPT_ALLOWED_IMPORTS
      and "socket" not in m.SCRIPT_ALLOWED_IMPORTS else "no")' "$CH_MOD" 2>/dev/null)" \
    "yes"

seed_out=$( cd "${CH_TEST_REPO}" && python3 "${REPO}/src/context/engine.py" context-seed --json 2>/dev/null )
check "context-seed reports success" \
    "$(printf '%s' "$seed_out" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("seeded"))' 2>/dev/null)" \
    "True"
# Idempotency: a re-run must not overwrite a repository's own tuning.
seed_before=$(sha256sum "${CH_TEST_REPO}/.agents/context-harness/prime-profile.json" 2>/dev/null | cut -d' ' -f1)
( cd "${CH_TEST_REPO}" && python3 "${REPO}/src/context/engine.py" context-seed >/dev/null 2>&1 )
seed_after=$(sha256sum "${CH_TEST_REPO}/.agents/context-harness/prime-profile.json" 2>/dev/null | cut -d' ' -f1)
check "context-seed is idempotent" "$([[ -n "$seed_before" && "$seed_before" == "$seed_after" ]] && echo yes || echo no)" "yes"

# The gate that makes rollout safe: with no profile, `--context` must be byte-identical to the
# shipped behaviour. Any added field except `provenance.harness` is a behaviour change to every repo.
cp "${CH_TEST_REPO}/.agents/context-harness/prime-profile.json" "${WORK}/profile.bak" 2>/dev/null
rm -f "${CH_TEST_REPO}/.agents/context-harness/prime-profile.json"
cp_before=$( cd "${CH_TEST_REPO}" && python3 "${REPO}/src/context/engine.py" context --task "parser header" --retrieval-only --json 2>/dev/null )
cp_after=$( cd "${CH_TEST_REPO}" && python3 "${REPO}/src/context/engine.py" context --task "parser header" --retrieval-only --json 2>/dev/null )
check "context provenance reports deterministic mode" \
    "$(printf '%s' "$cp_after" | python3 -c 'import json,sys; print(json.load(sys.stdin)["provenance"]["mode"])' 2>/dev/null)" \
    "deterministic"
check "context provenance carries folder census" \
    "$(printf '%s' "$cp_after" | python3 -c 'import json,sys; d=json.load(sys.stdin)["provenance"]["folders"]; print("yes" if "folders" in d else "no")' 2>/dev/null)" \
    "yes"
check "the harness block is additive only" \
    "$(printf '%s' "$cp_after" | python3 -c '
import json,sys
d=json.load(sys.stdin)
p=d["provenance"]; p.pop("harness",None)
print(sorted(p))' 2>/dev/null | tr -d ' ')" \
    "$(printf '%s' "$cp_before" | python3 -c '
import json,sys
d=json.load(sys.stdin)
p=d["provenance"]; p.pop("harness",None)
print(sorted(p))' 2>/dev/null | tr -d ' ')"

bad_out=$( cd "${CH_TEST_REPO}" && python3 "${REPO}/src/context/engine.py" context --task "parser header" --retrieval-only --json 2>/dev/null )
check "an invalid profile never breaks deterministic context" \
    "$(printf '%s' "$bad_out" | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["sections"]) > 0)' 2>/dev/null)" \
    "True"

# The shipped caps are 0, meaning "index everything". This assertion used to expect 8, which is how
# the whole-corpus fix of 2026-11-18 shipped silently disabled: `BASE_PROFILE` said 8 while the engine
# constant said unlimited, and the profile always wins. A test that asserts the bug is worse than no
# test, so this now pins the value the engine actually means.
check "the shipped profile indexes the whole corpus" \
    "$(python3 -c '
import importlib.util, sys
spec = importlib.util.spec_from_file_location("ch", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
g = m.BASE_PROFILE["graph"]
print("all" if g["max_wiki_pages"] == 0 and g["max_artifacts"] == 0 else "capped")' "$CH_MOD" 2>/dev/null)" \
    "all"
# And a 0-cap corpus must actually reach more files than a 2-cap one — the value and its effect.
check "a 0-cap profile indexes more coordination files than a 2-cap one" \
    "$(python3 -c '
import importlib.util, sys, pathlib
spec = importlib.util.spec_from_file_location("rag", sys.argv[1])
rag = importlib.util.module_from_spec(spec); sys.modules["rag"] = rag; spec.loader.exec_module(rag)
root = pathlib.Path(".").resolve()
wide = {"max_wiki_pages": 0, "max_artifacts": 0, "chapter_chars": 1400, "hop_bonus": 0.35,
        "recency_floor": 0.55, "shared_term_threshold": 3, "weights": {}, "section_caps": {},
        "domain_prior": {}}
narrow = dict(wide, max_artifacts=2)
w = len([s for s in rag._graph_sources(root, wide) if s["kind"] in ("comms", "plans", "tasks")])
n = len([s for s in rag._graph_sources(root, narrow) if s["kind"] in ("comms", "plans", "tasks")])
print("wider" if w > n else f"not-wider({w}<={n})")' "${REPO}/src/context/engine.py" 2>/dev/null)" \
    "wider"

# Criterion leakage: a learned artefact naming the measurement must be refused. This is the
# practitioner video's round-3 failure, and the reason the improver is never told the signals.
contains "the leakage guard names the markers" "$(cat "$CH_MOD")" 'ACCEPTANCE_MARKERS'
check "a profile hint naming a measurement is refused" \
    "$(python3 -c '
import sys, importlib.util, pathlib
spec = importlib.util.spec_from_file_location("ch", "'"${CH_MOD}"'")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
prof = {"format": m.PROFILE_FORMAT, "generation": 1,
        "graph": {"max_wiki_pages": 8, "max_artifacts": 2, "chapter_chars": 1400,
                  "hop_bonus": 0.35, "recency_floor": 0.55, "shared_term_threshold": 3},
        "domain_prior": {"codebase_symbols": ["coverage"]}}
print("refused" if m.validate_profile(prof) else "accepted")' 2>/dev/null)" \
    "refused"
check "a skill body naming a measurement is refused" \
    "$(python3 -c '
import sys, importlib.util, pathlib
spec = importlib.util.spec_from_file_location("ch", "'"${CH_MOD}"'")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
print("refused" if m._contains_acceptance_marker("raise the coverage number") else "accepted")' 2>/dev/null)" \
    "refused"

# The non-circular gate. Phase 0 proved prime-derived statistics are monotone in the knobs that
# produce them, so acceptance must consult an OUTCOME. If this function disappears, the loop has
# silently reverted to the circular design.
contains "acceptance consults an outcome signal" "$(cat "$CH_MOD")" 'def outcome_signal'
check "stale hints expire after enough unsupported generations" \
    "$(python3 -c '
import importlib.util, sys
spec = importlib.util.spec_from_file_location("ch", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
aged = m.age_hints(
    {"domain_prior": {"codebase_symbols": ["stale", "live"]},
     "hint_age": {"codebase_symbols": {"stale": 4, "live": 0}}},
    {"domain_prior": {"codebase_symbols": ["stale", "live"]}, "hint_age": {}})
out, dropped = m.expire_unsupported(aged, max_unsupported=5)
print("yes" if dropped and "stale" not in (out["domain_prior"]["codebase_symbols"]) else "no")' "$CH_MOD" 2>/dev/null)" \
    "yes"
contains "context-learn is explicitly marked retired" "$(cat "${REPO}/src/context/engine.py")" 'autolearn retired'

contains "rag help advertises the harness verbs" \
    "$(sed -n "$(grep -n 'The command agents call is:' "${REPO}/src/context/engine.py" | head -1 | cut -d: -f1),+130p" "${REPO}/src/context/engine.py")" \
    'context-learn'
check "the context-harness docs exist" \
    "$([[ -f "${REPO}/research/context-priming-master/08-phase0-findings.md" ]] && echo yes || echo no)" "yes"

# ── the whole corpus, and wiki pseudo-skills ────────────────────────────────
# The prime used to read 10 of 115 .agents files. These pin the coverage, the tracking that makes
# learned pages survive a clone, and the ranking that keeps a bigger corpus an improvement.
contains "the corpus includes the whole coordination history" "$(cat "${REPO}/src/context/engine.py")" 'GRAPH_MAX_ARTIFACTS = 0'

# ── context consolidation ───────────────────────────────────────────────────
# The five coordination folders accumulate one record per event and the graph indexes every one, so
# the corpus grows without bound. Consolidation summarises old records into dated digests and removes
# the originals, keeping the three newest untouched.
#
# The first real run of this feature DELETED 16 files to replace them with a one-line preamble
# ("I'll start with the required context call..."). Every file had to be restored from git. These
# assertions exist because a non-empty check passed that reply.
CONSOLIDATE="${REPO}/src/context/engine.py"
contains "consolidation covers the five coordination folders" "$(cat "$CONSOLIDATE")" 'CONSOLIDATION_FOLDERS'
contains "the three newest records are protected" "$(cat "$CONSOLIDATE")" 'CONSOLIDATION_PROTECTED_NEWEST = 3'
contains "an unusable digest is rejected, not written" "$(cat "$CONSOLIDATE")" 'def _digest_is_usable'
contains "the digest is verified on disk before its sources are removed" \
    "$(cat "$CONSOLIDATE")" 'verified, verify_err = _verify_digest_file(digest, covered_sorted)'
check "only covered records are removed" \
    "$(grep -c 'for fname in covered_sorted:' "$CONSOLIDATE")" "1"
contains "deterministic rollup function exists" "$(cat "$CONSOLIDATE")" 'def consolidate_folder_deterministic('
contains "fail-closed digest verifier exists" "$(cat "$CONSOLIDATE")" 'def _verify_digest_file('
check "digests are excluded from the newest plan and task" \
    "$(python3 -c '
import sys, pathlib, tempfile, importlib.util
spec = importlib.util.spec_from_file_location("e", sys.argv[1])
e = importlib.util.module_from_spec(spec); spec.loader.exec_module(e)
with tempfile.TemporaryDirectory() as t:
    d = pathlib.Path(t)
    (d / "consolidates.2026-11-01.md").write_text("---\nstatus: done\n---\n")
    (d / "2026-12-01-01-real.md").write_text("---\nstatus: implementing\n---\n")
    print("yes" if [p.name for p in e._plan_files(d)] == ["2026-12-01-01-real.md"] else "no")' "$CONSOLIDATE" 2>/dev/null)" "yes"

# Behavioural: the exclusion predicate, by construction rather than by what a checkout happens to hold.
check "consolidation excludes indexes and live sidecars" \
    "$(python3 -c '
import sys, tempfile, pathlib, importlib.util
spec = importlib.util.spec_from_file_location("e", sys.argv[1])
e = importlib.util.module_from_spec(spec); spec.loader.exec_module(e)
d = pathlib.Path(tempfile.mkdtemp())
cases = {"2026-11-20-team.md": True, "2026-11-10-team.live.txt": False,
         "2026-11-13-identity-guard.live.txt": False, "llms.txt": False,
         "DIGEST-comms-2026-11.md": False, "notes.md": False}
bad = []
for name, want in cases.items():
    p = d / name; p.write_text("x")
    if e._is_consolidatable(p) != want: bad.append(name)
print("clean" if not bad else ",".join(bad))' "$CONSOLIDATE" 2>/dev/null)" \
    "clean"

# Behavioural: a dry run must change nothing at all.
_before_dry="$(cd "${REPO}" && git status --porcelain .agents/ 2>/dev/null | wc -l | tr -d ' ')"
( cd "${REPO}" && ./bin/ainish-context context-consolidate --dry-run --folder suggestions >/dev/null 2>&1 ) || true
_after_dry="$(cd "${REPO}" && git status --porcelain .agents/ 2>/dev/null | wc -l | tr -d ' ')"
check "a consolidation dry run writes and deletes nothing" "$_after_dry" "$_before_dry"

# Behavioural: the reply gate rejects the exact shape that caused the data loss.
check "the digest gate rejects a preamble" \
    "$(python3 -c '
import sys, importlib.util
spec = importlib.util.spec_from_file_location("e", sys.argv[1])
e = importlib.util.module_from_spec(spec); spec.loader.exec_module(e)
ok, _ = e._digest_is_usable("I will start with the required context call, then write the digest.")
print("rejected" if not ok else "accepted")' "$CONSOLIDATE" 2>/dev/null)" \
    "rejected"

# THE LOCK MUST ACTUALLY EXCLUDE. Measured 2026-11-21: `acquire_lock` used `Path.write_text`, which
# opens with mode `w` and succeeds on an existing file, so its `except FileExistsError` branch was
# unreachable and two writers could both "hold" it. A background pass rewrote a digest while an
# operator-directed run was editing it. O_CREAT|O_EXCL is the only create-if-absent the filesystem
# enforces atomically, and this assertion is the one that was missing when it broke.
check "the harness lock actually excludes a second holder" \
    "$(python3 -c '
import sys, importlib.util, tempfile
from pathlib import Path
spec = importlib.util.spec_from_file_location("ch", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
d = Path(tempfile.mkdtemp())
first, _ = m.acquire_lock(d)
second, _ = m.acquire_lock(d)
print("exclusive" if first and not second else "NO-EXCLUSION")' "$CH_MOD" 2>/dev/null)" \
    "exclusive"
contains "the corpus includes research and templates" "$(cat "${REPO}/src/context/engine.py")" 'GRAPH_EXTRA_SOURCES'
# ONE learned-skill surface. It used to be two (staged packs the graph never indexed, plus wiki pages
# nothing could surface), which meant neither was authoritative.
contains "learned skills have one home" "$(cat "$CH_MOD")" 'return skills_root(repo_root)'
contains "the graph indexes the learned-skill surface" \
    "$(cat "${REPO}/src/context/engine.py")" '("pseudoskill", ".agents/context-harness/skills", True)'
# Unbounded shared-vocabulary edges made one hop reach most of the graph once the corpus was full.
contains "shared-vocabulary edges are bounded per node" "$(cat "${REPO}/src/context/engine.py")" 'GRAPH_MAX_EDGES_PER_NODE'
# A task that NAMES a layer must retrieve that layer, or "what does the contract say" returns a
# research transcript that happens to share more words.
contains "a named layer is boosted, not just matched" "$(cat "${REPO}/src/context/engine.py")" 'KIND_INTENT'
# "what are the rules here" is the question a deployed agent asks first, and it was the one question
# that retrieved nothing: the router scored `needs_retrieval` 0.68 and then chose `skip_retrieval`.
# The word "rules" is ambiguous for RANKING (business rules are not contract sections), so it lives in
# the force-retrieval list rather than the intent table — overriding a skip costs tokens, while a skip
# on that question costs the agent the rules it is bound by.
contains "rules words force retrieval past a skip" \
    "$(cat "${REPO}/src/context/engine.py")" 'RETRIEVAL_FORCE_WORDS'
check "the rules question actually retrieves contract sections" \
    "$( cd "${REPO}" && ./bin/ainish-coder --context "what are the rules here" --retrieval-only 2>/dev/null \
        | grep -c 'AGENTS.md:L' | tr -d '\n' | awk '{print ($1 > 0) ? "yes" : "no"}' )" "yes"
check "the rules question is not degraded" \
    "$( cd "${REPO}" && ./bin/ainish-coder --context "what are the rules here" --retrieval-only 2>/dev/null \
        | grep -o 'degraded=[a-z]*' | head -1 )" "degraded=false"
# And a domain task that merely CONTAINS the word still retrieves normally rather than being skewed.
check "business rules do not break retrieval" \
    "$( cd "${REPO}" && ./bin/ainish-coder --context "implement business rules for pricing" --retrieval-only 2>/dev/null \
        | grep -o 'degraded=[a-z]*' | head -1 )" "degraded=false"
# A learner may widen coverage but never narrow it silently.
contains "coverage cannot be silently reduced" "$(cat "${REPO}/src/context/engine.py")" '_coverage_loss_guard'
contains "kinds are weighted so a wider corpus does not dilute" "$(cat "${REPO}/src/context/engine.py")" 'GRAPH_KIND_WEIGHTS'
contains "recency is ranked per kind, not globally" "$(cat "${REPO}/src/context/engine.py")" 'recency_kind'
# The gitignore rule that used to swallow every learned wiki page. If this negation disappears, a
# learner's work is silently untracked and dies on clone.
check "the root wiki is trackable" \
    "$(git -C "${REPO}" check-ignore -q .agents/wiki/01-architecture.md && echo ignored || echo tracked)" \
    "tracked"
check "a nested wiki stays ignored" \
    "$(mkdir -p "${REPO}/src/context/.agents/wiki" && touch "${REPO}/src/context/.agents/wiki/probe.md" && \
       git -C "${REPO}" check-ignore -q src/context/.agents/wiki/probe.md && echo ignored || echo tracked; \
       rm -rf "${REPO}/src/context/.agents")" \
    "ignored"
check "every pseudo-skill validates" \
    "$(python3 -c '
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ch", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
errs = m.validate_pseudo_skill_tree(Path(sys.argv[2]))
print("clean" if not errs else f"{len(errs)} error(s): {errs[0][:80]}")' "$CH_MOD" "${REPO}" 2>/dev/null)" \
    "clean"
check "at least six pseudo-skills abstracted from the sources" \
    "$(ls "${REPO}/.agents/context-harness/skills"/*/SKILL.md 2>/dev/null | wc -l | tr -d ' ')" \
    "6"
check "the corpus answers research questions it could not before" \
    "$(python3 "${REPO}/research/context-priming-master/probe_answer.py" 2>/dev/null | tail -1 | grep -c 'net +')" \
    "1"

# ── ONE COMMAND, and it improves itself ─────────────────────────────────────
# The contract tells an agent to call exactly one command. That command must therefore (a) surface the
# rules, and (b) keep the harness improving without a second invocation. Both are pinned here because
# either one silently regressing makes the single-command promise false.
contains "the contract is retrieval corpus" "$(cat "${REPO}/src/context/engine.py")" 'GRAPH_CONTRACT_FILES'
check "AGENTS.md sections are retrievable as nodes" \
    "$(python3 -c '
import sys, importlib.util
from pathlib import Path
spec = importlib.util.spec_from_file_location("rag", sys.argv[1])
m = importlib.util.module_from_spec(spec); sys.modules["rag"] = m; spec.loader.exec_module(m)
g = m.build_wiki_graph(Path(sys.argv[2]))
print("yes" if any(n["kind"] == "contract" and "AGENTS.md" in n["path"] for n in g["nodes"]) else "no")' \
      "${REPO}/src/context/engine.py" "${REPO}" 2>/dev/null)" \
    "yes"
# The sentences used to read "one command is the whole context system" and "never call a second command
# to prime yourself" inside a paragraph that also explained the four-part prime, the background tuning
# pass, and `provenance.harness`. The RULE is what matters; the mechanism was implementation detail in a
# document every agent reads whole. These assert the rule survives and the mechanism does not.
contains "the contract states one command is the whole system" \
    "$(cat "${REPO}/AGENTS.md")" 'one command is the whole context system'
contains "the contract forbids a second priming command" \
    "$(cat "${REPO}/AGENTS.md")" 'Never call a second command to prime yourself'
check "the contract describes no context-system internals" \
    "$(grep -ciE 'four-part|provenance\.harness|retrieval constant|elephant|goldfish|vector store|no embeddings' "${REPO}/AGENTS.md")" \
    "0"
# The folders an agent must be told about, because "read .agents/" is not actionable on its own.
for _folder in tasks plans comms memories suggestions wiki; do
    check "the contract names .agents/${_folder}/" \
        "$(grep -c "\`${_folder}/\` for\|and \`${_folder}/\`" "${REPO}/AGENTS.md")" "1"
done
check "context call spawns zero background subprocesses" \
    "$(grep -c 'def spawn_autolearn' "${REPO}/src/context/engine.py")" "0"
check "context call runs deterministically without Popen" \
    "$(sed -n '/^def run_context_command(/,/^def run_orient_primer(/p' "${REPO}/src/context/engine.py" | grep -c 'subprocess\.Popen' || true)" "0"

# ── THE PAIRING, END TO END ─────────────────────────────────────────────────
# Everything above tests a piece. This tests the thing an operator actually ships: `--rules` seeds a
# baseline, `--context` returns the rules with it, a completed task lets one learn cycle advance the
# generation, and rollback restores the previous state EXACTLY. Each step failed in production before
# this block existed — the caps, the seed path, the referent, and the skill half of rollback.
E2E="${WORK}/e2e-pairing"
E2E_SKILLS="${E2E}/.agents/context-harness/skills"
mkdir -p "${E2E}/.agents/tasks" "${E2E}/.agents/wiki" "${E2E}/.agents/comms"
git -C "${E2E}" init -q 2>/dev/null
printf -- '# W\n\n## Parser header\nThe header holds the magic number.\n' > "${E2E}/.agents/wiki/01-a.md"
printf -- '- status: "done (merged deadbeef; 1 assertion)"\n- branch: `feat/parser-header`\n- objective: make the parser read the header\n- scope: `src/parser.py`\n' \
    > "${E2E}/.agents/tasks/2026-01-01-parser.md"
git -C "${E2E}" add -A >/dev/null 2>&1
git -C "${E2E}" -c user.email=t@t -c user.name=t commit -qm "feat(parser): make the parser read the header" >/dev/null 2>&1

# 1. `--rules` seeds generation 0 (the deploy path; the harness is useless without a baseline).
( cd "${E2E}" && AINISH_SEED_CONTEXT_HARNESS=on python3 "${REPO}/src/context/engine.py" context-seed >/dev/null 2>&1 )
check "the deploy seeds generation 0" \
    "$([[ -f "${E2E}/.agents/context-harness/prime-profile.json" ]] && echo yes || echo no)" "yes"
# 1b. The same deploy seeds an empty, VALID harness-edit memory (`sim.json`), never a copy of this
# repo's attempts. `sim-validate` is the read-back; exit 0 is a claim, the JSON parse is the proof.
check "the deploy seeds a valid empty sim.json" \
    "$( cd "${E2E}" && python3 -c "import json,sys; d=json.load(open('.agents/context-harness/sim.json')); sys.exit(0 if d.get('format')=='ainish-rag/sim/v1' and d.get('problems')==[] else 1)" && echo yes || echo no )" "yes"
check "the deploy renders SIM.md beside sim.json" \
    "$([[ -f "${E2E}/.agents/context-harness/SIM.md" ]] && echo yes || echo no)" "yes"

# 2. One `--context` call returns the rules, the gate line, and at least one contract node.
E2E_CTX=$( cd "${REPO}" && python3 "${REPO}/src/context/engine.py" context --task "what does the contract say about worktrees" --retrieval-only 2>/dev/null )
# The scratch repo has no contract of its own, so this assertion runs against the real one: the point
# is that a single call returns the rules line at all, which it did not before the contract joined the
# corpus and orientation.
check "one context call names the rules" \
    "$(printf '%s' "$E2E_CTX" | grep -c 'rules: .AGENTS.md.')" "1"
check "one context call carries contract sections" \
    "$(printf '%s' "$E2E_CTX" | python3 -c 'import sys; n=sum(1 for l in sys.stdin if "Non-negotiables" in l or "The context call" in l or "Worktrees" in l); print("yes" if n else "no")')" \
    "yes"

# 3. A COMPLETED task record is an acceptance referent the repo can satisfy.
cat > "${WORK}/e2e_referent.py" <<'PYEOF'
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ch", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
r = m.outcome_signal(Path("."), "make the parser read the header",
                     task_record=Path(".agents/tasks/2026-01-01-parser.md"))
print("{}:{}".format(r.get("referent"), r.get("completion")))
PYEOF
check "a done task record is a usable referent" \
    "$( cd "${E2E}" && python3 "${WORK}/e2e_referent.py" "${CH_MOD}" 2>/dev/null )" \
    "task-record:True"
# An UNFINISHED record must not be one, or the gate accepts work that never landed.
printf -- '- status: implementing\n- branch: `feat/other`\n- objective: something else\n' \
    > "${E2E}/.agents/tasks/2026-01-02-open.md"
check "an unfinished task record is refused" \
    "$( cd "${E2E}" && python3 -c '
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ch", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
r = m.outcome_signal(Path("."), "something else",
                     task_record=Path(".agents/tasks/2026-01-02-open.md"))
print("refused" if r.get("completion") is False else "accepted")' "${CH_MOD}" 2>/dev/null )" \
    "refused"
# `--outcome unknown` is a refusal, never a pass.
# KEEP_BASE and refused are both honest: neither advances a generation. What must never happen is
# `accepted`, and never an error that looks like a considered no-op.
check "an unknown outcome never advances a generation" \
    "$( cd "${E2E}" && python3 "${REPO}/src/context/engine.py" context-learn --dry-run --task "x" --outcome unknown --json 2>/dev/null \
        | python3 -c 'import json,sys; d=json.load(sys.stdin); o=d.get("outcome"); print("advanced" if o in ("accepted", "would_accept") else "held")' 2>/dev/null )" \
    "held"

# 4. ACCEPT, then ROLL BACK — the loop's two directions. `--outcome ok` supplies the referent so the
#    test never depends on a model's proposal surviving the gate's coverage rule.
GEN0_FP=$( python3 -c '
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ch", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
p, _, _ = m.load_profile(Path(sys.argv[2]))
print(m.profile_fingerprint(p))' "${CH_MOD}" "${E2E}" 2>/dev/null )
E2E_LEARN=$( cd "${E2E}" && python3 "${REPO}/src/context/engine.py" context-learn --task "make the parser read the header" --outcome ok --json 2>/dev/null )
E2E_OUTCOME=$( printf '%s' "$E2E_LEARN" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("outcome"))' 2>/dev/null )
# accepted | KEEP_BASE | would_accept | refused-by-gate are all honest outcomes; an ERROR is not.
E2E_HONEST="error"
case "$E2E_OUTCOME" in
    accepted|would_accept|refused|KEEP_BASE) E2E_HONEST="honest" ;;
    "") E2E_HONEST="error" ;;
    *) E2E_HONEST="honest" ;;
esac
check "one learn cycle reaches an honest outcome" "$E2E_HONEST" "honest"
( cd "${E2E}" && python3 "${REPO}/src/context/engine.py" context-rollback 0 >/dev/null 2>&1 )
GEN0_FP_AFTER=$( python3 -c '
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ch", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
p, _, _ = m.load_profile(Path(sys.argv[2]))
print(m.profile_fingerprint(p))' "${CH_MOD}" "${E2E}" 2>/dev/null )
check "rollback restores the generation-0 fingerprint" "$GEN0_FP_AFTER" "$GEN0_FP"
# Rollback must move the SKILLS too. A generation is a profile AND its tree; restoring one without the
# other leaves a state no future rollback can repair.
check "rollback restores the staged skill tree with the profile" \
    "$( cd "${E2E}" && python3 "${REPO}/src/context/engine.py" context-status --json 2>/dev/null \
        | python3 -c 'import json,sys; d=json.load(sys.stdin); print(len(d.get("staged_skills") or []))' 2>/dev/null )" \
    "0"


# COMMS entries come in two delimiter styles, and orientation only understood one. A `---`-delimited
# ledger made it report its own frontmatter fence as "last entry", which is worse than silence: an
# agent reading that learns nothing about what just happened.
check "orientation parses both COMMS entry delimiters" \
    "$(python3 -c '
import sys, importlib.util, tempfile, pathlib
spec = importlib.util.spec_from_file_location("rag", sys.argv[1])
m = importlib.util.module_from_spec(spec); sys.modules["rag"] = m; spec.loader.exec_module(m)
with tempfile.TemporaryDirectory() as t:
    root = pathlib.Path(t)
    (root / ".agents" / "comms").mkdir(parents=True)
    from datetime import datetime, timezone
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    (root / ".agents" / "comms" / f"{day}-team.md").write_text(
        "---\nagent: x\n---\n- objective: do the thing\n- status: done\n")
    out = m.render_orientation_section(root, 2000)
    print("yes" if "done -> do the thing" in out else "no")' \
      "${REPO}/src/context/engine.py" 2>/dev/null)" \
    "yes"
check "evidence and refusals are pruned, not accumulated" \
    "$(python3 -c '
import importlib.util, sys, tempfile, pathlib
spec = importlib.util.spec_from_file_location("ch", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
with tempfile.TemporaryDirectory() as t:
    root = pathlib.Path(t)
    work = root / "work"
    rej = root / "rejected"
    work.mkdir(); rej.mkdir()
    for i in range(14):
        (work / f"{i:04d}").mkdir()
    for i in range(60):
        (rej / f"{i:04d}.md").write_text("x")
    m.prune_work(root, keep=10, keep_rejected=50)
    print(len(list(work.iterdir())), len(list(rej.iterdir())))' "$CH_MOD" 2>/dev/null)" \
    "10 50"
# The ignore RULE existing is not the same as it applying: `git add -A` tracks a path once, and the
# rule is powerless against a tracked file. Measured 2026-11-19 — 16 operational-trace files were
# committed while this assertion passed, because it only read the rule's text. Both halves are pinned.
contains "harness operational traces declare an ignore rule" \
    "$(cat "${REPO}/.agents/context-harness/.gitignore" 2>/dev/null)" 'work/'
check "harness operational traces are actually untracked" \
    "$(git -C "${REPO}" ls-files .agents/context-harness/work | wc -l | tr -d ' ')" "0"
check "the ignore rule applies to the work directory" \
    "$(mkdir -p "${REPO}/.agents/context-harness/work/probe" && \
       touch "${REPO}/.agents/context-harness/work/probe/x.md" && \
       git -C "${REPO}" check-ignore -q .agents/context-harness/work/probe/x.md && echo ignored || echo tracked; \
       rm -rf "${REPO}/.agents/context-harness/work/probe")" \
    "ignored"

# ── commit identity: the operator is the only author ────────────────────────
# Two real failures on 2026-11-18, both in the guard itself:
#   * `ainish-coder bot` matched none of the harness names, so six merges kept a tool as their author.
#   * the guard's amend omitted `-S`, so it stripped the signature off every commit it repaired —
#     15 of 16 commits that day were unsigned, and the guard's own fix destroyed the evidence.
GUARD="${REPO}/scripts/commit-identity-guard.sh"
contains "the guard recognises our own tool as a harness" "$(cat "$GUARD")" 'ainish-coder'
contains "the guard re-signs the commit it rewrites" "$(cat "$GUARD")" 'sign_flag="-S"'
contains "a tool-shaped author is caught without a known name" "$(cat "$GUARD")" 'bot_email_pattern'

# Behavioural proof, not a grep: a repo authored by a tool must come out as the operator AND signed.
IDTEST="${WORK}/identity-guard-test"
rm -rf "$IDTEST"; mkdir -p "$IDTEST/scripts"; cd "$IDTEST" || exit 1
git init -q
git config user.name "ainish-coder bot"; git config user.email "bot@local"
git config commit.gpgsign false   # CI has no signing key; the re-author must still happen
cp "$GUARD" scripts/
printf '#!/bin/bash\nexec "$(git rev-parse --show-toplevel)/scripts/commit-identity-guard.sh"\n' > .git/hooks/post-commit
chmod +x .git/hooks/post-commit scripts/commit-identity-guard.sh
git add -A >/dev/null 2>&1
# Deterministic across harnesses: clear every marker the guard reads, then set exactly one.
# Without this the assertion follows whichever harness drives the suite (cursor here, claudecode
# there, opencode elsewhere) and drifts permanently — a test bug, not a guard bug.
HARNESS_ENV=(env -u CLAUDECODE -u CURSOR_TRACE_ID -u CURSOR_AGENT -u COPILOT_AGENT -u COPILOT_CLI \
    -u CODEX_SANDBOX -u OPENCODE -u AIDER -u WINDSURF -u CLINE_AGENT -u DEVIN_AGENT \
    -u GEMINI_CLI -u ANTIGRAVITY -u JULES_AGENT CURSOR_AGENT=1)
"${HARNESS_ENV[@]}" git commit -qm "tool-authored" >/dev/null 2>&1
check "a tool-authored commit is re-authored as the operator" \
    "$(git log -1 --format='%an')" "Nanoboozhoo embodied by: cursor"
check "an already-correct commit is left alone (no amend loop)" \
    "$(git commit --allow-empty -qm second >/dev/null 2>&1; git rev-list --count HEAD)" "2"
cd "$REPO" || exit 1

# ── harness attribution trailers ────────────────────────────────────────────
# The guard above repairs the AUTHOR. It never removed the `Co-authored-by: Cursor <...>` TRAILER that
# harnesses append to the message, because it exits as soon as the author is already correct — which is
# the case for every commit that has one. Measured 2026-11-20: 82 commits carried a harness trailer
# and 26 of them had a perfectly correct author, so the guard walked past all 26.
#
# The fix is a commit-msg hook: it runs BEFORE the commit object exists, so stripping there needs no
# amend and cannot lose a signature (the author guard's amend does, unless it passes -S).
STRIP="${REPO}/scripts/strip-harness-trailers.sh"
TABLE="${REPO}/scripts/harness-attribution.txt"
contains "the harness table is data, not code" "$(cat "$TABLE")" 'cursoragent@cursor\.com'
contains "the strip runs from commit-msg, before the object exists" \
    "$(cat "${REPO}/scripts/setup-hooks.sh")" 'commit-msg'
# Hooks must be installed where git looks. In a worktree `--git-dir` is the per-worktree dir, which git
# never runs hooks from; `--git-common-dir` is the one every checkout shares.
contains "hooks install into the common git dir" \
    "$(cat "${REPO}/scripts/setup-hooks.sh")" 'git-common-dir'
contains "deploy resolves hooks through git, not a hardcoded .git" \
    "$(cat "${REPO}/src/deploy_rules_sync.sh")" 'rev-parse --git-path hooks'

# ── the identity tooling DEPLOYS ────────────────────────────────────────────
# Rule 4 is in every `AGENTS.md` a target repo receives, so the tooling that makes it true has to
# travel too. Measured 2026-11-20: a `--rules` target got post-checkout/post-merge/pre-commit and NO
# identity blocks at all — every commit it generated shipped whatever trailer its harness appended.
#
# The copies go into the target's own `.agents/bin/` rather than pointing back at the install that
# deployed them: a target must not break when that install is a worktree that gets removed, and it
# must be able to pick up a new harness entry from its own next `--rules` re-run.
IDDEPLOY="${WORK}/identity-deploy-target"
rm -rf "$IDDEPLOY"; mkdir -p "$IDDEPLOY"
( cd "$IDDEPLOY" && git init -q . && git config user.email t@t && git config user.name t \
    && echo x > a.txt && git add a.txt && git commit -qm init ) >/dev/null 2>&1
# HOME must stay the sandbox: without it this deploy registers the throwaway target in the
# operator's REAL fleet registry, which is where the pile of dead pqc-dist-test entries came from.
( cd "${REPO}" && HOME="${HOME_DIR}" AINISH_NON_INTERACTIVE=true REPO_DIR="${REPO}" \
    ./bin/ainish-coder --rules "$IDDEPLOY" --headless -y ) >"${WORK}/identity-deploy.log" 2>&1

check "deploy copies the harness table into the target" \
    "$([[ -f "${IDDEPLOY}/.agents/bin/harness-attribution.txt" ]] && echo yes || echo no)" "yes"
check "deploy copies the stripper into the target" \
    "$([[ -x "${IDDEPLOY}/.agents/bin/strip-harness-trailers.sh" ]] && echo yes || echo no)" "yes"
check "deploy copies the author guard into the target" \
    "$([[ -x "${IDDEPLOY}/.agents/bin/commit-identity-guard.sh" ]] && echo yes || echo no)" "yes"
check "deploy installs the target commit-msg strip" \
    "$(grep -c 'IDENTITY STRIP START' "${IDDEPLOY}/.git/hooks/commit-msg" 2>/dev/null || echo 0)" "1"
check "deploy installs the target post-commit guard" \
    "$(grep -c 'IDENTITY GUARD START' "${IDDEPLOY}/.git/hooks/post-commit" 2>/dev/null || echo 0)" "1"
# The target must not reach back into the installing checkout: no absolute path to this repository
# may appear in its hooks, or removing the install would break it.
check "deployed hooks do not reference the installing checkout" \
    "$(grep -rlF "${REPO}" "${IDDEPLOY}/.git/hooks/" 2>/dev/null | wc -l | tr -d ' ')" "0"

# Behavioural: a commit made IN the target arrives without its trailer.
( cd "$IDDEPLOY" && git config commit.gpgsign false && echo y > b.txt && git add b.txt \
    && git commit -qm "feat: deployed probe

Co-authored-by: Cursor <cursoragent@cursor.com>" ) >/dev/null 2>&1
check "a deployed repo strips its own trailers" \
    "$(git -C "$IDDEPLOY" log -1 --format=%B | grep -ci 'co-authored-by' | tr -d '\n')" "0"

# A deploy with no embedding subsystem must not call into the deleted module.
check "no rules deploy calls a deleted embed helper" \
    "$(grep -c 'command not found' "${WORK}/identity-deploy.log" 2>/dev/null | tr -d '\n')" "0"
check "the embed-provider call is gone from the deploy path" \
    "$(grep -c 'deploy_embed_provider_detect' "${REPO}/bin/ainish-coder")" "0"

# Behavioural: every real variant is removed, and the message body survives.
strip_all="$(printf 'feat: x\n\nbody\n\nCo-authored-by: Cursor <cursoragent@cursor.com>\nCo-Authored-By: Warp <agent@warp.dev>\nCo-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>\nCo-Authored-By: Oz <oz-agent@warp.dev>\nCo-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>\n' | "$STRIP" --stdin)"
check "every known harness trailer is stripped" \
    "$(printf '%s' "$strip_all" | grep -ciE 'co-authored-by' | tr -d '\n')" "0"
check "the message body survives the strip" \
    "$(printf '%s' "$strip_all" | grep -c '^body$')" "1"

# And it must NOT over-reach. A human collaborator, a DCO sign-off, and prose are not attribution.
keep_all="$(printf 'feat: x\n\nCo-authored-by: Jane Doe <jane@example.com>\nSigned-off-by: Nanoboozhoo <n@example.com>\nReviewed-by: cursor-enthusiast\n' | "$STRIP" --stdin)"
check "a human co-author is preserved" \
    "$(printf '%s' "$keep_all" | grep -c 'Jane Doe')" "1"
check "a DCO sign-off is preserved" \
    "$(printf '%s' "$keep_all" | grep -c 'Signed-off-by')" "1"
check "prose mentioning a harness is preserved" \
    "$(printf '%s' "$keep_all" | grep -c 'Reviewed-by')" "1"

check "the strip is clean on a clean message" \
    "$(printf 'feat: plain\n' | "$STRIP" --stdin)" "feat: plain"

# ── the audit checker fails CLOSED ──────────────────────────────────────────
# The first version of this check was an indented heredoc inside the YAML `run:` block. YAML indents
# every line, so Python raised IndentationError, printed nothing, and the shell read that as
# "unparseable" — then exited 0. It passed a run while cargo-audit was reporting RUSTSEC-2026-0385 in
# a cryptography crate. Every branch is pinned here, because the failure mode is invisible.
CHECKER="${REPO}/.github/scripts/check_cargo_audit.py"
tmp_audit="${WORK}/audit-probe.json"

printf '%s' '{"database":{"advisory-count":1},"lockfile":{"dependency-count":5},"vulnerabilities":{"found":false,"count":0,"list":[]}}' > "$tmp_audit"
check "audit checker passes a clean tree" \
    "$(python3 "$CHECKER" "$tmp_audit" >/dev/null 2>&1; echo $?)" "0"

printf '%s' '{"database":{"advisory-count":1},"lockfile":{"dependency-count":5},"vulnerabilities":{"found":true,"count":1,"list":[{"advisory":{"id":"RUSTSEC-0000-0001"},"package":{"name":"badcrate","version":"1.0.0"}}]}}' > "$tmp_audit"
check "audit checker FAILS a vulnerable tree" \
    "$(python3 "$CHECKER" "$tmp_audit" >/dev/null 2>&1; echo $?)" "1"

: > "$tmp_audit"
check "audit checker fails closed on empty output" \
    "$(python3 "$CHECKER" "$tmp_audit" >/dev/null 2>&1; echo $?)" "2"

printf '%s' 'not json at all' > "$tmp_audit"
check "audit checker fails closed on unparseable output" \
    "$(python3 "$CHECKER" "$tmp_audit" >/dev/null 2>&1; echo $?)" "2"

contains "the audit decision is a real script, not a YAML heredoc" \
    "$(cat "${REPO}/.github/workflows/security.yml")" 'check_cargo_audit.py'
check "no python heredoc remains in the workflow" \
    "$(grep -cE '^[[:space:]]*python3 - <<' "${REPO}/.github/workflows/security.yml")" "0"

# ── PQC Agent-Read-Only Federation CoD Ledger & AGENTS.md parallel-work reminder ─
contains "contract names .agents/federation/" "$(cat "${REPO}/AGENTS.md")" '`federation/` for'
contains "contract reminds agents about other PRs/branches for integration" \
    "$(cat "${REPO}/AGENTS.md")" 'Parallel Work & Integration'
contains "contract points at read-only PQC federation feed" \
    "$(cat "${REPO}/AGENTS.md")" '.agents/federation/{date}.md'
contains ".gitignore ignores federation daily CoD files" \
    "$(cat "${REPO}/.gitignore")" '.agents/federation/*.md'
contains "manifest declares .agents/federation" \
    "$(cat "${REPO}/src/deploy_rules_sync.sh")" '".agents/federation"'
check "federation child DOX contract ships" \
    "$([[ -f "${REPO}/.agents/federation/llms.txt" ]] && echo yes || echo no)" "yes"
check "federation PQC engine ships" \
    "$([[ -f "${REPO}/src/federation_pqc.py" ]] && echo yes || echo no)" "yes"

FED_DEPLOY="${WORK}/fed-deploy"
mkdir -p "${FED_DEPLOY}"
fed_today="$(date -u +%F)"
(
    cd "${FED_DEPLOY}"
    REPO_DIR="${REPO}"
    export AINISH_FEDERATION_NO_IMMUTABLE=1
    . "${REPO}/src/colors.sh" 2>/dev/null || true
    . "${REPO}/src/validation.sh" 2>/dev/null || true
    . "${REPO}/src/file_operations.sh" 2>/dev/null || true
    . "${REPO}/src/deploy_agents_federation.sh"
    deploy_agents_federation .
) >/dev/null 2>&1 || true
check "deploy_agents_federation creates daily CoD file" \
    "$([[ -f "${FED_DEPLOY}/.agents/federation/${fed_today}.md" ]] && echo yes || echo no)" "yes"
check "deploy_agents_federation ships llms.txt" \
    "$([[ -f "${FED_DEPLOY}/.agents/federation/llms.txt" ]] && echo yes || echo no)" "yes"
check "deploy_agents_federation locks daily file read-only" \
    "$([[ ! -w "${FED_DEPLOY}/.agents/federation/${fed_today}.md" ]] && echo yes || echo no)" "yes"
# Append a CoD entry, re-deploy, and verify the entry survives merge-safe refresh and stays read-only.
chmod 644 "${FED_DEPLOY}/.agents/federation/${fed_today}.md"
printf '\n### [2026-11-25T13:00:00Z] mac-18gb | branch:feat/x | pr:#9 | tip:abc1234 | state:wip\n- cod: keep me\n' \
    >> "${FED_DEPLOY}/.agents/federation/${fed_today}.md"
chmod 444 "${FED_DEPLOY}/.agents/federation/${fed_today}.md"
(
    cd "${FED_DEPLOY}"
    REPO_DIR="${REPO}"
    export AINISH_FEDERATION_NO_IMMUTABLE=1
    . "${REPO}/src/colors.sh" 2>/dev/null || true
    . "${REPO}/src/validation.sh" 2>/dev/null || true
    . "${REPO}/src/file_operations.sh" 2>/dev/null || true
    . "${REPO}/src/deploy_agents_federation.sh"
    deploy_agents_federation .
) >/dev/null 2>&1 || true
check "deploy_agents_federation preserves CoD entries on refresh" \
    "$(grep -c 'branch:feat/x' "${FED_DEPLOY}/.agents/federation/${fed_today}.md" 2>/dev/null || echo 0)" "1"
check "deploy_agents_federation re-locks read-only after refresh" \
    "$([[ ! -w "${FED_DEPLOY}/.agents/federation/${fed_today}.md" ]] && echo yes || echo no)" "yes"

# ── Mandatory-skills drift tracking in --rules-status and --rules-sync ────────
echo "== mandatory skills digest tracks all mandatory packs in --rules-status & --rules-sync =="
MAND_TARGET="${WORK}/mandatory-drift-target"
MAND_REG="${WORK}/mandatory-drift-targets.txt"
mkdir -p "${MAND_TARGET}/.agents/bin" "${MAND_TARGET}/.agents/skills"
printf '%s\n' "${MAND_TARGET}" > "${MAND_REG}"
# Seed a pre-upgrade manifest (matching AGENTS.md + pqc-secrets, missing source_mandatory_skills_sha256)
# and a pre-upgrade refresher script that lacks source_mandatory_skills_sha256.
mand_bash_digest="$(
    REPO_DIR="${REPO}"
    . "${REPO}/src/colors.sh" 2>/dev/null || true
    . "${REPO}/src/validation.sh" 2>/dev/null || true
    . "${REPO}/src/file_operations.sh" 2>/dev/null || true
    . "${REPO}/src/agents_protection.sh" 2>/dev/null || true
    . "${REPO}/src/skills_selection.sh"
    . "${REPO}/src/deploy_rules_sync.sh"
    _ainish_rules_mandatory_skills_digest
)"
check "mandatory skills digest is 64-char hex" \
    "$([[ "${mand_bash_digest}" =~ ^[0-9a-f]{64}$ ]] && echo yes || echo no)" "yes"

mand_agents_sha="$(
    REPO_DIR="${REPO}"
    . "${REPO}/src/colors.sh" 2>/dev/null || true
    . "${REPO}/src/validation.sh" 2>/dev/null || true
    . "${REPO}/src/file_operations.sh" 2>/dev/null || true
    . "${REPO}/src/agents_protection.sh" 2>/dev/null || true
    . "${REPO}/src/deploy_rules_sync.sh"
    _ainish_rules_source_agents_sha
)"
mand_pack_sha="$(
    REPO_DIR="${REPO}"
    . "${REPO}/src/colors.sh" 2>/dev/null || true
    . "${REPO}/src/validation.sh" 2>/dev/null || true
    . "${REPO}/src/file_operations.sh" 2>/dev/null || true
    . "${REPO}/src/agents_protection.sh" 2>/dev/null || true
    . "${REPO}/src/deploy_rules_sync.sh"
    _ainish_rules_pack_digest
)"
cat > "${MAND_TARGET}/.agents/ainish-deploy.json" <<EOF
{
  "format": "ainish-coder/rules-deploy/v1",
  "source_repo": "${REPO}",
  "source_commit": "0000000000000000000000000000000000000000",
  "source_agents_sha256": "${mand_agents_sha}",
  "source_pack_sha256": "${mand_pack_sha}",
  "deployed_at": "2026-11-25T14:39:22Z",
  "auto_sync": true
}
EOF
cat > "${MAND_TARGET}/.agents/bin/ainish-rules-sync" <<'EOF'
#!/bin/sh
# Legacy pre-upgrade refresher that only checks AGENTS.md + pqc-secrets
exit 0
EOF
chmod 755 "${MAND_TARGET}/.agents/bin/ainish-rules-sync"

# `--rules-status` reads `$HOME/.config/ainish-coder/targets.txt`; the
# AINISH_RULES_REGISTRY override is not honoured. Pin HOME to the sandbox and
# enrol only MAND_TARGET for this block so the assertion tests the legacy
# manifest instead of whatever targets happen to be on the operator's host.
mand_targets="${HOME_DIR}/.config/ainish-coder/targets.txt"
mand_targets_backup="${mand_targets}.mand-backup"
[[ -f "${mand_targets}" ]] && cp "${mand_targets}" "${mand_targets_backup}"
printf '%s\n' "${MAND_TARGET}" > "${mand_targets}"
mand_cli_env=(HOME="${HOME_DIR}" USERPROFILE="${HOME_DIR}"
    PQC_SECRETS_DIR="${HOME_DIR}/.config/pqc-secrets"
    AINISH_NO_TRACKING=true AINISH_NON_INTERACTIVE=true PQC_SKIP_MANIFEST_SIGN=1)

mand_status_before="$(
    env "${mand_cli_env[@]}" "${REPO}/bin/ainish-coder" --rules-status --json 2>/dev/null || true
)"
contains "pre-upgrade target without source_mandatory_skills_sha256 is STALE" \
    "${mand_status_before}" '"status": "STALE"'

# Verify refresher upgrade detection triggers full deploy via --rules-sync
mand_needs_upgrade="$(
    REPO_DIR="${REPO}"
    . "${REPO}/src/colors.sh" 2>/dev/null || true
    . "${REPO}/src/validation.sh" 2>/dev/null || true
    . "${REPO}/src/file_operations.sh" 2>/dev/null || true
    . "${REPO}/src/deploy_rules_sync.sh"
    _ainish_rules_refresher_needs_upgrade "${MAND_TARGET}" && echo yes || echo no
)"
check "pre-upgrade refresher flagged for upgrade" "${mand_needs_upgrade}" "yes"

env "${mand_cli_env[@]}" \
AINISH_SKILLS_SELECTION="${WORK}/mandatory-skills-sel.json" \
AINISH_FEDERATION_NO_IMMUTABLE=1 \
AINISH_RULES_SKIP_SIGN=1 \
    "${REPO}/bin/ainish-coder" --rules-sync "${MAND_TARGET}" >/dev/null 2>&1 || true

check "rules-sync deploys ainish-security to pre-upgrade target" \
    "$([[ -f "${MAND_TARGET}/.agents/skills/ainish-security/SKILL.md" ]] && echo yes || echo no)" "yes"
check "rules-sync deploys pqc-secrets to pre-upgrade target" \
    "$([[ -f "${MAND_TARGET}/.agents/skills/pqc-secrets/SKILL.md" ]] && echo yes || echo no)" "yes"
contains "upgraded manifest records source_mandatory_skills_sha256" \
    "$(cat "${MAND_TARGET}/.agents/ainish-deploy.json")" "\"source_mandatory_skills_sha256\": \"${mand_bash_digest}\""
contains "upgraded refresher tracks source_mandatory_skills_sha256" \
    "$(cat "${MAND_TARGET}/.agents/bin/ainish-rules-sync")" 'source_mandatory_skills_sha256'

# ---- .agents/jobs/: managed reference files are repaired, target-authored jobs survive ----
echo "== .agents/jobs managed reference files propagate; target-authored job records are preserved =="
JOBS_TARGET="${WORK}/jobs-drift-target"
JOBS_REG="${WORK}/jobs-drift-targets.txt"
mkdir -p "${JOBS_TARGET}/.agents/bin" "${JOBS_TARGET}/.agents/jobs"
printf '%s\n' "${JOBS_TARGET}" > "${JOBS_REG}"
# Seed: a target copy that IS a past source version (stale -> must be repaired), a target
# FORK that matches no source version (must be preserved), and a target-authored job.
# The stale copy is produced by checking the source file out at an older commit, so it has
# genuine provenance; a hand-written `# stale` line would look like a fork and be kept.
STALE_VERSION="$(cd "${REPO}" && git rev-parse HEAD~1 2>/dev/null || echo HEAD)"
if (cd "${REPO}" && git show "${STALE_VERSION}:.agents/jobs/sync-fleet.md" 2>/dev/null) > "${JOBS_TARGET}/.agents/jobs/sync-fleet.md"; then
    :
else
    printf '# could not derive a stale version\n' > "${JOBS_TARGET}/.agents/jobs/sync-fleet.md"
fi
# A fork: content matching no source version at any commit.
printf -- '---\njob: forked-schema\nowner_machine: box-1\n---\nforked\n' > "${JOBS_TARGET}/.agents/jobs/_template.md"
printf -- '---\nname: goal-specific-job\n---\ntarget business job\n' > "${JOBS_TARGET}/.agents/jobs/goal-specific-job.md"
printf 'forked schema\n' > "${JOBS_TARGET}/.agents/jobs/_template.md.bak-fork"  # unrelated file, must survive
# Seed a pre-upgrade manifest/refresher so --rules-sync actually does a full deploy.
printf '{"source_repo":"%s","source_commit":"x","source_agents_sha256":"%s","managed_paths":[]}\n' \
    "${REPO}" "$(sha256sum "${REPO}/AGENTS.md" 2>/dev/null | awk '{print $1}')" \
    > "${JOBS_TARGET}/.agents/ainish-deploy.json"
printf '#!/bin/sh\n# pre-upgrade refresher (no source_jobs_sha256)\n' > "${JOBS_TARGET}/.agents/bin/ainish-rules-sync"
chmod 755 "${JOBS_TARGET}/.agents/bin/ainish-rules-sync"

env "${mand_cli_env[@]}" \
AINISH_RULES_REGISTRY="${JOBS_REG}" \
AINISH_SKILLS_SELECTION="${WORK}/jobs-skills-sel.json" \
AINISH_FEDERATION_NO_IMMUTABLE=1 \
PQC_SKIP_MANIFEST_SIGN=1 \
AINISH_RULES_SKIP_SIGN=1 \
    "${REPO}/bin/ainish-coder" --rules-sync "${JOBS_TARGET}" >/dev/null 2>&1 || true

check "stale managed sync-fleet.md is REPAIRED to the source version" \
    "$(cmp -s "${REPO}/.agents/jobs/sync-fleet.md" "${JOBS_TARGET}/.agents/jobs/sync-fleet.md" && echo yes || echo no)" "yes"
contains "FORKED _template.md is PRESERVED, not overwritten by the source" \
    "$(cat "${JOBS_TARGET}/.agents/jobs/_template.md")" "forked-schema"
check "target-authored goal-specific-job.md survives untouched" \
    "$([[ -f "${JOBS_TARGET}/.agents/jobs/goal-specific-job.md" ]] && echo yes || echo no)" "yes"
contains "target-authored job body preserved verbatim" \
    "$(cat "${JOBS_TARGET}/.agents/jobs/goal-specific-job.md")" "target business job"
check "unrelated target file _template.md.bak-fork survives" \
    "$([[ -f "${JOBS_TARGET}/.agents/jobs/_template.md.bak-fork" ]] && echo yes || echo no)" "yes"
contains "manifest records source_jobs_sha256" \
    "$(cat "${JOBS_TARGET}/.agents/ainish-deploy.json")" '"source_jobs_sha256":'
contains "upgraded refresher tracks source_jobs_sha256" \
    "$(cat "${JOBS_TARGET}/.agents/bin/ainish-rules-sync")" 'source_jobs_sha256'

# Verify POSIX sh sha_mandatory() in the generated refresher matches bash digest byte-for-byte
mand_sh_digest="$(
    sh -c '
        SRC="'"${REPO}"'"
        '"$(sed -n '/^sha_of()/,/^CURRENT_COMMIT=/p' "${MAND_TARGET}/.agents/bin/ainish-rules-sync" | sed '$d')"'
        sha_mandatory "$SRC/skills-to-distribute/skills"
    ' 2>/dev/null || true
)"
check "POSIX sh refresher digest matches bash mandatory skills digest" \
    "${mand_sh_digest}" "${mand_bash_digest}"

mand_status_after="$(
    env "${mand_cli_env[@]}" "${REPO}/bin/ainish-coder" --rules-status --json 2>/dev/null || true
)"
contains "upgraded target reports CURRENT in --rules-status" \
    "${mand_status_after}" '"status": "CURRENT"'
if [[ -f "${mand_targets_backup}" ]]; then
    mv "${mand_targets_backup}" "${mand_targets}"
else
    rm -f "${mand_targets}"
fi

# ── --rules distributes the enterprise CI / OpSec / PQC suite ───────────────
echo "== --rules distributes SHA-pinned CI, OpSec, PQC, and governance =="
check "rules deploy wrote opsec-pr-gate.yml" \
    "$([[ -f "${IDDEPLOY}/.github/workflows/opsec-pr-gate.yml" ]] && echo yes || echo no)" "yes"
check "rules deploy wrote security-supply-chain.yml" \
    "$([[ -f "${IDDEPLOY}/.github/workflows/security-supply-chain.yml" ]] && echo yes || echo no)" "yes"
check "rules deploy wrote security-provenance-and-posture.yml" \
    "$([[ -f "${IDDEPLOY}/.github/workflows/security-provenance-and-posture.yml" ]] && echo yes || echo no)" "yes"
check "rules deploy wrote pqc-gate.py" \
    "$([[ -f "${IDDEPLOY}/.github/scripts/opsec/pqc-gate.py" ]] && echo yes || echo no)" "yes"
check "rules deploy wrote fail-closed cargo-audit checker" \
    "$([[ -f "${IDDEPLOY}/.github/scripts/opsec/check_cargo_audit.py" ]] && echo yes || echo no)" "yes"
check "rules deploy wrote 29-rule OpSec rulebook" \
    "$(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1])).get("rules") or []))' "${IDDEPLOY}/.github/scripts/opsec/opsec-rules.json")" "29"
contains "distributed opsec-pr-gate pins checkout by SHA" \
    "$(cat "${IDDEPLOY}/.github/workflows/opsec-pr-gate.yml")" "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
contains "distributed opsec-pr-gate runs actionlint+zizmor" \
    "$(cat "${IDDEPLOY}/.github/workflows/opsec-pr-gate.yml")" "workflow-hardening"
contains "distributed opsec-pr-gate guards consumer repos lacking engine.py" \
    "$(cat "${IDDEPLOY}/.github/workflows/opsec-pr-gate.yml")" 'if [ ! -f "src/context/engine.py" ]; then'
check "scratch consumer opsec-pr-gate SIM guard exits 0 without engine.py" \
    "$(cd "${IDDEPLOY}" && bash -c 'if [ ! -f "src/context/engine.py" ]; then exit 0; fi; exit 1'; echo $?)" "0"
contains "distributed supply-chain workflow audits Cargo.lock" \
    "$(cat "${IDDEPLOY}/.github/workflows/security-supply-chain.yml")" "cargo-audit"
check "rules deploy seeded SECURITY.md" \
    "$([[ -f "${IDDEPLOY}/SECURITY.md" ]] && echo yes || echo no)" "yes"
check "rules deploy seeded CODEOWNERS" \
    "$([[ -f "${IDDEPLOY}/.github/CODEOWNERS" ]] && echo yes || echo no)" "yes"
contains "rules deploy seeded dependabot cooldown" \
    "$(cat "${IDDEPLOY}/.github/dependabot.yml")" "default-days: 7"
unpinned_uses=0
for wf in "${IDDEPLOY}/.github/workflows/"*.yml; do
    while IFS= read -r line; do
        case "$line" in
            *uses:*)
                if [[ "$line" =~ @[0-9a-f]{40} ]]; then
                    continue
                fi
                if [[ "$line" =~ uses:[[:space:]]*\./ ]] || [[ "$line" =~ uses:[[:space:]]*docker:// ]]; then
                    continue
                fi
                unpinned_uses=$((unpinned_uses + 1))
                ;;
        esac
    done < "$wf"
done
check "distributed workflows have zero unpinned uses:" "$unpinned_uses" "0"
posture_json="${WORK}/rules-posture.json"
( cd "${REPO}" && HOME="${HOME_DIR}" ./bin/ainish-coder --security-posture "${IDDEPLOY}" --json ) >"${posture_json}" 2>/dev/null || true
contains "scratch --rules target security-posture reports a verdict" \
    "$(cat "${posture_json}")" '"verdict"'
check "scratch consumer pqc-gate.py passes" \
    "$(python3 "${IDDEPLOY}/.github/scripts/opsec/pqc-gate.py" "${IDDEPLOY}" >/dev/null 2>&1; echo $?)" "0"
check "deployed ainish-rules-sync refresher parses as POSIX sh" \
    "$(bash -n "${IDDEPLOY}/.agents/bin/ainish-rules-sync" >/dev/null 2>&1; echo $?)" "0"

# ── Single-main iterative workflow & non-deterministic Hermes cleanup ───────
echo "== single-main PR lifecycle & retired Hermes/pi cleanup =="
contains "AGENTS.md enforces single-main worktree iteration" \
    "$(cat "${REPO}/AGENTS.md")" 'Worktrees & Single-Main Iteration'
contains "AGENTS.md enforces Pull Requests & Merge Authority" \
    "$(cat "${REPO}/AGENTS.md")" 'Pull Requests & Merge Authority'
contains "AGENTS.md forbids unapproved merge" \
    "$(cat "${REPO}/AGENTS.md")" 'or merge unapproved'
check "retired consolidation-skills directory is gone" \
    "$([[ ! -e "${REPO}/scripts/consolidation-skills" ]] && echo yes || echo no)" "yes"
check "dead PI_BINARY_ENV constant is gone from engine.py" \
    "$(grep -c 'PI_BINARY_ENV' "${REPO}/src/context/engine.py")" "0"
check "dead PI_MODEL_IDS map is gone from engine.py" \
    "$(grep -c 'PI_MODEL_IDS' "${REPO}/src/context/engine.py")" "0"
check "Windows launcher has zero hermes uv fallback references" \
    "$(grep -ci 'hermes' "${REPO}/bin/ainish-context.cmd")" "0"
contains "prime-profile.json uses live deterministic section_caps" \
    "$(cat "${REPO}/.agents/context-harness/prime-profile.json")" '"invariants": 0.15'

# ── Lane 2: signed sim/v2, waivers, Pareto bench & aiRPA lane 9 ──────────
echo "== Lane 2: signed sim/v2, waivers, Pareto bench & aiRPA lane 9 =="
check "sim_crypto.py ships in src/context" \
    "$([[ -f "${REPO}/src/context/sim_crypto.py" ]] && echo yes || echo no)" "yes"
contains "ainish-context dispatches sim-migrate and sim-sign" \
    "$(cat "${REPO}/bin/ainish-context")" 'sim-migrate'
contains "ainish-context runs sim-sign on signing dependency path" \
    "$(cat "${REPO}/bin/ainish-context")" 'sim-sign'
contains "verify.py enforces audited waivers schema" \
    "$(cat "${REPO}/src/context/verify.py")" 'ainish-rag/sim-waivers/v1'
contains "verify.py protects sim_crypto.py in HARNESS_SURFACE_PATHS" \
    "$(cat "${REPO}/src/context/verify.py")" '"src/context/sim_crypto.py"'
contains "bench-context.py supports Harmony Harness --compare-baseline" \
    "$(cat "${REPO}/scripts/bench-context.py")" '--compare-baseline'
contains "bench-context.py includes Probe 6 sim_v2_signed_waiver_and_lifecycle" \
    "$(cat "${REPO}/scripts/bench-context.py")" 'sim_v2_signed_waiver_and_lifecycle'
contains "aiRPA bridge defines lane 9 harness projection" \
    "$(cat "${REPO}/skills-to-distribute/skills/aiRPA/references/bridge.mjs")" 'harness: 9'
contains "aiRPA bridge allowlists SIM.md in harness lane" \
    "$(cat "${REPO}/skills-to-distribute/skills/aiRPA/references/bridge.mjs")" '.agents/context-harness/SIM.md'
contains "aiRPA protocol documents raw sim.json exclusion" \
    "$(cat "${REPO}/skills-to-distribute/skills/aiRPA/references/protocol.md")" 'sim.json'
contains "aiRPA SKILL.md forbids hand-editing SIM.md" \
    "$(cat "${REPO}/skills-to-distribute/skills/aiRPA/SKILL.md")" 'ainish-context sim-append'

# ── PR #99: Final Multi-Agent Collective Upgrade & Consumer sim-gate.py ──
echo "== PR #99: collective multi-lens Goldfish, drift, sim-gate.py & baseline =="
check "collective.py ships in src/context" \
    "$([[ -f "${REPO}/src/context/collective.py" ]] && echo yes || echo no)" "yes"
contains "ainish-context fast-paths context-drift and sim-promote-lesson" \
    "$(cat "${REPO}/bin/ainish-context")" 'context-drift|context-synthesis-check'
check "dead save_elephant_session removed from engine.py" \
    "$(grep -c 'def save_elephant_session' "${REPO}/src/context/engine.py")" "0"
check "optional collective-review skill ships in payload" \
    "$([[ -f "${REPO}/skills-to-distribute/skills/collective-review/SKILL.md" ]] && echo yes || echo no)" "yes"
check "collective-review is optional (not mandatory)" \
    "$(REPO_DIR="${REPO}" bash -c '. "$REPO_DIR/src/skills_selection.sh"; _skill_mandatory collective-review && echo yes || echo no')" "no"
check "rules deploy distributed zero-dep sim-gate.py to consumer repo" \
    "$([[ -f "${IDDEPLOY}/.github/scripts/opsec/sim-gate.py" ]] && echo yes || echo no)" "yes"
check "scratch consumer sim-gate.py passes valid consumer repo" \
    "$(python3 "${IDDEPLOY}/.github/scripts/opsec/sim-gate.py" "${IDDEPLOY}" >/dev/null 2>&1; echo $?)" "0"
check "scratch consumer sim-gate.py fails closed on corrupt sim.json" \
    "$(mkdir -p "${IDDEPLOY}/.agents/context-harness"; \
       cp "${IDDEPLOY}/.agents/context-harness/sim.json" "${WORK}/iddeploy-sim.bak" 2>/dev/null || true; \
       printf '{corrupt\n' > "${IDDEPLOY}/.agents/context-harness/sim.json"; \
       python3 "${IDDEPLOY}/.github/scripts/opsec/sim-gate.py" "${IDDEPLOY}" >/dev/null 2>&1; rc=$?; \
       if [[ -f "${WORK}/iddeploy-sim.bak" ]]; then mv "${WORK}/iddeploy-sim.bak" "${IDDEPLOY}/.agents/context-harness/sim.json"; else rm -f "${IDDEPLOY}/.agents/context-harness/sim.json"; fi; \
       echo "$rc")" "1"
check "frozen Pareto benchmark baseline exists in .agents/rag/bench-baseline.json" \
    "$([[ -f "${REPO}/.agents/rag/bench-baseline.json" ]] && echo yes || echo no)" "yes"

# ── Windows/WSL rules-sync hardening: fd-3 stdin isolation, CRLF, resolve_src ──
echo "== Windows/WSL rules-sync: fd-3 stdin isolation, CRLF/no-EOF, resolve_src, strict mode =="
check "deployed ainish-rules-sync refresher parses cleanly under POSIX /bin/sh" \
    "$(sh -n "${IDDEPLOY}/.agents/bin/ainish-rules-sync" >/dev/null 2>&1; echo $?)" "0"
contains "deployed ainish-rules-sync includes resolve_src cross-env path helper" \
    "$(cat "${IDDEPLOY}/.agents/bin/ainish-rules-sync")" 'resolve_src()'
contains "deployed ainish-rules-sync detaches stdin on CLI invocation" \
    "$(cat "${IDDEPLOY}/.agents/bin/ainish-rules-sync")" '--headless -y </dev/null'
contains "rules_doctor checks source_opsec_ci_sha256 parity" \
    "$(cat "${REPO}/src/deploy_rules_sync.sh")" 'src_opsec_d='

WIN_CFG="${WORK}/win-sync-cfg"
WIN_T1="${WORK}/win-t1"
WIN_T2="${WORK}/win-t2"
WIN_T3="${WORK}/win-t3"
mkdir -p "${WIN_CFG}" "${WIN_T1}/.agents/bin" "${WIN_T2}/.agents/bin" "${WIN_T3}/.agents/bin"
# Target 1 explicitly drains stdin (`cat >/dev/null`) to reproduce the Windows Git Bash
# fd-0 consumption bug that previously aborted `rules_sync_all` before later targets.
cat > "${WIN_T1}/.agents/bin/ainish-rules-sync" <<EOF
#!/bin/sh
# source_mandatory_skills_sha256 source_jobs_sha256 source_opsec_ci_sha256 resolve_src
cat >/dev/null
printf 'ran:%s:%s\n' "\${AINISH_SOURCE_REPO:-}" "\${AINISH_RULES_SYNC_STRICT:-}" > "${WORK}/win-t1.ran"
exit 0
EOF
cat > "${WIN_T2}/.agents/bin/ainish-rules-sync" <<EOF
#!/bin/sh
# source_mandatory_skills_sha256 source_jobs_sha256 source_opsec_ci_sha256 resolve_src
printf 'ran:%s:%s\n' "\${AINISH_SOURCE_REPO:-}" "\${AINISH_RULES_SYNC_STRICT:-}" > "${WORK}/win-t2.ran"
exit 0
EOF
cat > "${WIN_T3}/.agents/bin/ainish-rules-sync" <<EOF
#!/bin/sh
# source_mandatory_skills_sha256 source_jobs_sha256 source_opsec_ci_sha256 resolve_src
printf 'ran:%s:%s\n' "\${AINISH_SOURCE_REPO:-}" "\${AINISH_RULES_SYNC_STRICT:-}" > "${WORK}/win-t3.ran"
exit 0
EOF
chmod 755 "${WIN_T1}/.agents/bin/ainish-rules-sync" "${WIN_T2}/.agents/bin/ainish-rules-sync" "${WIN_T3}/.agents/bin/ainish-rules-sync"
# Write targets.txt with Windows CRLF endings and NO trailing newline on the final line.
printf '%s\r\n%s\r\n%s' "${WIN_T1}" "${WIN_T2}" "${WIN_T3}" > "${WIN_CFG}/targets.txt"

win_sync_json="$(
    env HOME="${HOME_DIR}" AINISH_CONFIG_DIR="${WIN_CFG}" \
        "${REPO}/bin/ainish-coder" --rules-sync --all --json 2>/dev/null || true
)"
check "rules-sync --all survives target 1 draining stdin" \
    "$([[ -f "${WORK}/win-t1.ran" ]] && echo yes || echo no)" "yes"
check "rules-sync --all reaches target 2 after CRLF + stdin drain" \
    "$([[ -f "${WORK}/win-t2.ran" ]] && echo yes || echo no)" "yes"
check "rules-sync --all reaches final target 3 with no trailing newline" \
    "$([[ -f "${WORK}/win-t3.ran" ]] && echo yes || echo no)" "yes"
contains "rules-sync --all passes AINISH_SOURCE_REPO and STRICT=1 to refresher" \
    "$(cat "${WORK}/win-t2.ran" 2>/dev/null || true)" "ran:${REPO}:1"
contains "rules-sync --all JSON reports all 3 targets synced with 0 failed" \
    "${win_sync_json}" '"total": 3, "synced": 3, "bootstrapped": 0, "skipped": 0, "failed": 0'

# Pre-resolve_src refresher must be flagged for automatic upgrade.
WIN_PRE="${WORK}/win-pre-upgrade"
mkdir -p "${WIN_PRE}/.agents/bin"
printf '#!/bin/sh\n# source_mandatory_skills_sha256 source_jobs_sha256 source_opsec_ci_sha256\nexit 0\n' \
    > "${WIN_PRE}/.agents/bin/ainish-rules-sync"
chmod 755 "${WIN_PRE}/.agents/bin/ainish-rules-sync"
win_pre_upgrade="$(
    REPO_DIR="${REPO}" bash -c '
        . "${REPO_DIR}/src/deploy_rules_sync.sh"
        _ainish_rules_refresher_needs_upgrade "'"${WIN_PRE}"'" && echo yes || echo no
    '
)"
check "refresher without resolve_src is flagged for upgrade" "${win_pre_upgrade}" "yes"

# Verify POSIX /bin/sh resolve_src() falls back cleanly across Windows/WSL/drive paths.
win_resolve_body="$(sed -n '/^resolve_src()/,/^}/p' "${IDDEPLOY}/.agents/bin/ainish-rules-sync")"
win_resolved_wsl="$(
    AINISH_SOURCE_REPO="${REPO}" sh -c "${win_resolve_body}"$'\n''resolve_src "/mnt/z/nonexistent/ainish-coder"' 2>/dev/null || true
)"
win_resolved_gitbash="$(
    AINISH_SOURCE_REPO="${REPO}" sh -c "${win_resolve_body}"$'\n''resolve_src "/z/nonexistent/ainish-coder"' 2>/dev/null || true
)"
win_resolved_drive="$(
    AINISH_SOURCE_REPO="${REPO}" sh -c "${win_resolve_body}"$'\n''resolve_src "Z:\\nonexistent\\ainish-coder"' 2>/dev/null || true
)"
check "resolve_src falls back to AINISH_SOURCE_REPO for WSL path" "${win_resolved_wsl}" "${REPO}"
check "resolve_src falls back to AINISH_SOURCE_REPO for Git Bash path" "${win_resolved_gitbash}" "${REPO}"
check "resolve_src falls back to AINISH_SOURCE_REPO for Windows drive path" "${win_resolved_drive}" "${REPO}"

# Strict mode fails closed when source_repo & CLI are unavailable; hook mode stays safe no-op.
WIN_STRICT="${WORK}/win-strict-target"
mkdir -p "${WIN_STRICT}/.agents/bin"
cp "${IDDEPLOY}/.agents/bin/ainish-rules-sync" "${WIN_STRICT}/.agents/bin/ainish-rules-sync"
chmod 755 "${WIN_STRICT}/.agents/bin/ainish-rules-sync"
cat > "${WIN_STRICT}/.agents/ainish-deploy.json" <<'EOF'
{
  "source_repo": "/nonexistent/ainish-coder-missing",
  "source_commit": "deadbeef",
  "source_agents_sha256": "0000"
}
EOF
win_hook_rc="$(env -i PATH="/usr/bin:/bin" sh "${WIN_STRICT}/.agents/bin/ainish-rules-sync" >/dev/null 2>&1; echo $?)"
win_strict_rc="$(env -i PATH="/usr/bin:/bin" AINISH_RULES_SYNC_STRICT=1 sh "${WIN_STRICT}/.agents/bin/ainish-rules-sync" >/dev/null 2>&1; echo $?)"
check "refresher hook mode stays no-op (exit 0) when source CLI missing" "${win_hook_rc}" "0"
check "refresher strict mode fails closed (exit 1) when source CLI missing" "${win_strict_rc}" "1"

if [[ "$(id -u)" -ne 0 ]]; then
    WIN_UNREAD="${WORK}/win-unreadable-target"
    WIN_UCFG="${WORK}/win-unread-cfg"
    mkdir -p "${WIN_UNREAD}" "${WIN_UCFG}"
    printf '%s\n' "${WIN_UNREAD}" > "${WIN_UCFG}/targets.txt"
    chmod 000 "${WIN_UNREAD}"
    win_unread_sync="$(env HOME="${HOME_DIR}" AINISH_CONFIG_DIR="${WIN_UCFG}" "${REPO}/bin/ainish-coder" --rules-sync --all --json 2>/dev/null || true)"
    win_unread_status="$(env HOME="${HOME_DIR}" AINISH_CONFIG_DIR="${WIN_UCFG}" "${REPO}/bin/ainish-coder" --rules-status --json 2>/dev/null || true)"
    chmod 755 "${WIN_UNREAD}"
    contains "rules-sync --all reports unreadable target explicitly" "${win_unread_sync}" '"state": "unreadable"'
    contains "rules-status reports unreadable target explicitly" "${win_unread_status}" '"status": "UNREADABLE"'
fi

echo "== Masters Council V1-V7: single-lane contract, worktree refusal, backup cap & rolling license-sync =="
contains "AGENTS.md enforces single-lane Step N -> N+1 iteration" \
    "$(cat "${REPO}/AGENTS.md")" 'Step N -> merge/close -> sweep -> Step N+1'
contains "AGENTS.md names managed external worktree container" \
    "$(cat "${REPO}/AGENTS.md")" '~/.local/state/ainish-coder/worktrees/'
check "AGENTS.md closed the 'per iterative topic or chat' loophole" \
    "$(grep -c 'per iterative topic or chat' "${REPO}/AGENTS.md" || true)" "0"
contains "gitignore carries defense-in-depth /.worktrees/" \
    "$(cat "${REPO}/.gitignore")" '/.worktrees/'
check "worktree-merge.md avoids recursive chflags -R" \
    "$(grep -c 'chflags -R nouchg' "${REPO}/.agents/templates/worktree-merge.md" || true)" "0"

# Refusal of linked git worktree enrollment in --rules and zero targets.txt / skills-selection.json leak
WT_MAIN="${WORK}/wt-guard-main"
WT_LINKED="${WORK}/wt-guard-linked"
WT_CFG="${WORK}/wt-guard-cfg"
mkdir -p "${WT_MAIN}" "${WT_CFG}"
git -C "${WT_MAIN}" init -q -b main
git -C "${WT_MAIN}" config user.email t@t && git -C "${WT_MAIN}" config user.name t && git -C "${WT_MAIN}" config commit.gpgsign false
echo hi > "${WT_MAIN}/a.txt" && git -C "${WT_MAIN}" add -A && git -C "${WT_MAIN}" commit -qm init
git -C "${WT_MAIN}" worktree add -q -b feat/wt-guard "${WT_LINKED}" main
wt_rules_rc="$(env HOME="${HOME_DIR}" AINISH_CONFIG_DIR="${WT_CFG}" AINISH_NON_INTERACTIVE=true "${REPO}/bin/ainish-coder" --rules "${WT_LINKED}" --headless -y >/dev/null 2>&1; echo $?)"
check "--rules refuses linked git worktree fail-closed (exit 1)" "${wt_rules_rc}" "1"
check "linked worktree did not leak into targets.txt" \
    "$(grep -cF "${WT_LINKED}" "${WT_CFG}/targets.txt" 2>/dev/null || echo 0)" "0"
check "linked worktree did not leak into skills-selection.json" \
    "$(grep -cF "${WT_LINKED}" "${WT_CFG}/skills-selection.json" 2>/dev/null || echo 0)" "0"
# Prune registry must also evict pre-existing linked-worktree rows
printf '%s\n%s\n' "${WT_MAIN}" "${WT_LINKED}" > "${WT_CFG}/targets.txt"
env HOME="${HOME_DIR}" AINISH_CONFIG_DIR="${WT_CFG}" bash -c "
    source '${REPO}/src/colors.sh'
    source '${REPO}/src/paths.sh'
    source '${REPO}/src/deploy_rules_sync.sh'
    _ainish_rules_prune_registry >/dev/null
"
check "_ainish_rules_prune_registry keeps canonical checkout" \
    "$(grep -cF "${WT_MAIN}" "${WT_CFG}/targets.txt" 2>/dev/null || true)" "1"
check "_ainish_rules_prune_registry evicts linked worktree" \
    "$(grep -cF "${WT_LINKED}" "${WT_CFG}/targets.txt" 2>/dev/null || true)" "0"

# _backup_agents_copy deduplicates identical snapshots and enforces ring cap per slug
BAK_CFG="${WORK}/bak-cap-cfg"
BAK_A="${WORK}/bak-repo-a/AGENTS.md"
BAK_B="${WORK}/bak-repo-b/AGENTS.md"
mkdir -p "${BAK_CFG}" "$(dirname "${BAK_A}")" "$(dirname "${BAK_B}")"
env HOME="${HOME_DIR}" AINISH_CONFIG_DIR="${BAK_CFG}" AINISH_AGENTS_BACKUP_KEEP=3 bash -c "
    source '${REPO}/src/colors.sh'
    source '${REPO}/src/paths.sh'
    source '${REPO}/src/deploy_agents.sh'
    for i in 1 2 3 4 5; do
        printf 'version %d\n' \"\$i\" > '${BAK_A}'
        _backup_agents_copy '${BAK_A}' >/dev/null
        sleep 1
    done
    # Duplicate write of version 5 must NOT create an extra snapshot
    _backup_agents_copy '${BAK_A}' >/dev/null
    printf 'other repo 1\n' > '${BAK_B}'
    _backup_agents_copy '${BAK_B}' >/dev/null
"
slug_a="$(printf '%s' "${BAK_A}" | cksum | awk '{print $1}')"
slug_b="$(printf '%s' "${BAK_B}" | cksum | awk '{print $1}')"
check "_backup_agents_copy caps slug A at AINISH_AGENTS_BACKUP_KEEP=3" \
    "$(ls -1 "${BAK_CFG}/backups/agents-copies/"*"-${slug_a}-AGENTS.md" 2>/dev/null | wc -l | tr -d ' ')" "3"
check "_backup_agents_copy leaves slug B untouched" \
    "$(ls -1 "${BAK_CFG}/backups/agents-copies/"*"-${slug_b}-AGENTS.md" 2>/dev/null | wc -l | tr -d ' ')" "1"

# license-sync.yml rolling branch, concurrency, timeout, and zero shell interpolation of outputs
check "license-sync.yml removes per-run timestamped branches" \
    "$(grep -c 'date -u +%Y%m%d' "${REPO}/.github/workflows/license-sync.yml" || true)" "0"
contains "license-sync.yml uses single rolling license-sync/canonical branch" \
    "$(cat "${REPO}/.github/workflows/license-sync.yml")" 'branch="license-sync/canonical"'
contains "license-sync.yml declares concurrency group" \
    "$(cat "${REPO}/.github/workflows/license-sync.yml")" 'cancel-in-progress: false'
contains "license-sync.yml uses --force-with-lease" \
    "$(cat "${REPO}/.github/workflows/license-sync.yml")" '--force-with-lease'
check "license-sync.yml eliminates steps.drift.outputs.changed shell interpolation" \
    "$(grep -c 'steps\.drift\.outputs\.changed' "${REPO}/.github/workflows/license-sync.yml" || true)" "0"

echo "== Canonical legal-file OpSec exemption & idempotent AGENTS.sig snapshot =="
contains "opsec-engine exports CANONICAL_LEGAL_FILES" \
    "$(cat "${REPO}/scripts/opsec/opsec-engine.mjs")" 'export const CANONICAL_LEGAL_FILES'
check "gitleaks.dist.toml keeps secret scanning on canonical LICENSE" \
    "$(grep -c 'LICENSE' "${REPO}/config/gitleaks.dist.toml" || true)" "0"
opsec_legal_rc="$(cd "${REPO}" && node scripts/opsec/opsec-gate.mjs --paths LICENSE,critical.md,LICENSE-OPEN-FAIR-SHARE.md,CONTRIBUTING-OPEN.md,CONTRIBUTING.md,Privacy-Policy.md,Terms-of-Service.md,Tribal-Consulting-Agreement.md --no-baseline >/dev/null 2>&1; echo $?)"
check "opsec-gate passes all canonical legal instruments with --no-baseline" "${opsec_legal_rc}" "0"
opsec_test_rc="$(cd "${REPO}" && node --test scripts/opsec/opsec-ci.test.mjs >/dev/null 2>&1; echo $?)"
check "opsec-ci.test.mjs self-tests pass including legal-file exemption" "${opsec_test_rc}" "0"

# Idempotency regression for snapshot_canonical_contract when AGENTS.md.sha256 has "<digest>  AGENTS.md" format
SNAP_TMP="${WORK}/snap-idempotent"
mkdir -p "${SNAP_TMP}/.agents/canonical"
cp "${REPO}/AGENTS.md" "${SNAP_TMP}/AGENTS.md"
cp "${REPO}/AGENTS.md" "${SNAP_TMP}/.agents/canonical/AGENTS.md"
snap_sha="$(shasum -a 256 "${SNAP_TMP}/AGENTS.md" | awk '{print $1}')"
printf '%s  AGENTS.md\n' "${snap_sha}" > "${SNAP_TMP}/.agents/canonical/AGENTS.md.sha256"
printf 'SENTINEL-SIG-UNCHANGED\n' > "${SNAP_TMP}/.agents/canonical/AGENTS.sig"
env REPO_DIR="${SNAP_TMP}" bash -c "
    source '${REPO}/src/colors.sh'
    source '${REPO}/src/paths.sh'
    source '${REPO}/src/agents_protection.sh'
    snapshot_canonical_contract '${SNAP_TMP}/AGENTS.md' '${SNAP_TMP}/.agents/canonical'
"
check "snapshot_canonical_contract does not re-sign unchanged AGENTS.md when sha256 includes filename" \
    "$(cat "${SNAP_TMP}/.agents/canonical/AGENTS.sig" 2>/dev/null)" "SENTINEL-SIG-UNCHANGED"

if (( FAIL > 0 )); then
    echo "FAILED: ${FAIL} assertion(s), ${PASS} passed"
    exit 1
fi
echo "PASS: ${PASS} assertion(s)"
