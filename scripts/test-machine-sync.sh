#!/usr/bin/env bash
# test-machine-sync.sh — hermetic proof for `ainish-coder --machine-sync`.
#
# Two local checkouts stand in for two machines, so the gate needs no SSH and no network. It proves
# the four properties the verb exists for, and one it must never break:
#   1. branches cross in both directions, as refs/remotes/<machine>/*
#   2. uncommitted work crosses as a snapshot commit, so a dirty tree is readable on the peer
#   3. ignored files never cross (a bundle carries commits, not a directory tree)
#   4. the peer's HEAD, branch, index, and working tree are untouched
#   5. capacity filtering selects peers by the number in their name
# Usage: bash scripts/test-machine-sync.sh
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLI="${REPO}/bin/ainish-coder"
PASS=0
FAIL=0

ok()   { PASS=$((PASS+1)); printf '  ok   %s\n' "$*"; }
bad()  { FAIL=$((FAIL+1)); printf '  FAIL %s\n' "$*"; }
check() { # description expected actual
    if [[ "$2" == "$3" ]]; then ok "$1"; else bad "$1 (got '$3', want '$2')"; fi
}

WORK="$(mktemp -d "${TMPDIR:-/tmp}/machine-sync-test.XXXXXX")"
cleanup() {
    command -v chflags >/dev/null 2>&1 && chflags -R nouchg "$WORK" 2>/dev/null || true
    chmod -R u+w "$WORK" 2>/dev/null || true
    rm -rf "$WORK"
}
trap cleanup EXIT

export AINISH_FEDERATION_KEYS_DIR="${WORK}/fed-keys"

export GIT_AUTHOR_NAME="gate" GIT_AUTHOR_EMAIL="gate@ainish.local"
export GIT_COMMITTER_NAME="gate" GIT_COMMITTER_EMAIL="gate@ainish.local"
export GIT_CONFIG_GLOBAL="${WORK}/gitconfig"
git config --global init.defaultBranch main
git config --global commit.gpgsign false

# ── fixture ──────────────────────────────────────────────────────────────────
SRC="${WORK}/src/demo"
mkdir -p "$SRC"
git -C "$SRC" init -q
printf '*.log\n*.exe\n' > "$SRC/.gitignore"
printf 'line one\n' > "$SRC/tracked.txt"
printf 'release 1\n' > "$SRC/README.md"
git -C "$SRC" add -A
git -C "$SRC" commit -qm "initial"

A="${WORK}/machine-a/demo"
B="${WORK}/machine-b/demo"
mkdir -p "$(dirname "$A")" "$(dirname "$B")"
git clone -q "$SRC" "$A"
git clone -q "$SRC" "$B"

# machine A: a feature branch and a dirty tree
git -C "$A" checkout -q -b feature/a
printf 'line one\nline two from A\n' > "$A/tracked.txt"
printf 'work only A has\n' > "$A/uncommitted-from-a.txt"
printf 'ignored build output\n' > "$A/debug.log"
printf 'binary-ish payload\n' > "$A/tool.exe"

# machine B: its own branch and its own dirty tree
git -C "$B" checkout -q -b feature/b
printf 'line one\nline two from B\n' > "$B/tracked.txt"
printf 'work only B has\n' > "$B/uncommitted-from-b.txt"
printf 'ignored on B\n' > "$B/debug.log"

REG="${WORK}/machines.txt"
cat > "$REG" <<EOF
# hermetic fixture: two checkouts, capacity-named
box-18gb=self
peer-b-64gb=$(dirname "$B")
tinypeer-8gb=$(dirname "$B")
EOF

B_HEAD_BEFORE="$(git -C "$B" rev-parse HEAD)"
B_BRANCH_BEFORE="$(git -C "$B" rev-parse --abbrev-ref HEAD)"
B_STATUS_BEFORE="$(git -C "$B" status --porcelain | sort)"
A_HEAD_BEFORE="$(git -C "$A" rev-parse HEAD)"

echo "== --machine-sync: push + pull between two checkouts =="
OUT="$("$CLI" --machine-sync --repo "$A" --machines-file "$REG" --machine peer-b-64gb --both 2>&1)"
RC=$?
check "sync exits 0" "0" "$RC"
if [[ "$RC" != "0" ]]; then printf '%s\n' "$OUT" | sed 's/^/    | /'; fi

echo "== 1. branches crossed as refs/remotes =="
git -C "$B" rev-parse -q --verify refs/remotes/box-18gb/feature/a >/dev/null 2>&1 && ok "peer B received A's feature/a branch" || bad "peer B missing refs/remotes/box-18gb/feature/a"
git -C "$B" rev-parse -q --verify refs/remotes/box-18gb/main >/dev/null 2>&1 && ok "peer B received A's main" || bad "peer B missing refs/remotes/box-18gb/main"
git -C "$A" rev-parse -q --verify refs/remotes/peer-b-64gb/feature/b >/dev/null 2>&1 && ok "A received B's feature/b branch" || bad "A missing refs/remotes/peer-b-64gb/feature/b"

echo "== 2. uncommitted work crossed as a snapshot =="
A_WIP="$(git -C "$A" for-each-ref --format='%(refname)' 'refs/machine-sync/box-18gb/feature/a' 2>/dev/null | head -1)"
[[ -n "$A_WIP" ]] && ok "A snapshotted its dirty tree onto $A_WIP" || bad "A did not create a machine-sync snapshot ref"
check "snapshot carries the new untracked file" "work only A has" "$(git -C "$B" show "${A_WIP}:uncommitted-from-a.txt" 2>/dev/null)"
check "snapshot carries the tracked edit" "line one
line two from A" "$(git -C "$B" show "${A_WIP}:tracked.txt" 2>/dev/null)"
B_WIP="$(git -C "$B" for-each-ref --format='%(refname)' 'refs/machine-sync/peer-b-64gb/feature/b' 2>/dev/null | head -1)"
[[ -n "$B_WIP" ]] && ok "B's dirty tree arrived here as $B_WIP" || bad "B's uncommitted work did not arrive"
check "B's untracked file is readable here" "work only B has" "$(git -C "$A" show "${B_WIP}:uncommitted-from-b.txt" 2>/dev/null)"

echo "== 3. ignored files never cross =="
git -C "$B" cat-file -e "${A_WIP}:debug.log" 2>/dev/null && bad "ignored debug.log crossed the wire" || ok "ignored debug.log stayed on machine A"
git -C "$B" cat-file -e "${A_WIP}:tool.exe" 2>/dev/null && bad "ignored tool.exe crossed the wire" || ok "ignored tool.exe stayed on machine A"

echo "== 4. the peer was not disturbed =="
check "B's HEAD unchanged" "$B_HEAD_BEFORE" "$(git -C "$B" rev-parse HEAD)"
check "B's branch unchanged" "$B_BRANCH_BEFORE" "$(git -C "$B" rev-parse --abbrev-ref HEAD)"
check "B's working tree unchanged" "$B_STATUS_BEFORE" "$(git -C "$B" status --porcelain | sort)"
check "A's HEAD unchanged" "$A_HEAD_BEFORE" "$(git -C "$A" rev-parse HEAD)"

echo "== 4b. the push is verified against what the peer actually recorded =="
A_HEAD_NOW="$(git -C "$A" rev-parse HEAD)"
check "peer's remote-tracking ref matches this machine's HEAD" "$A_HEAD_NOW" "$(git -C "$B" rev-parse refs/remotes/box-18gb/feature/a 2>/dev/null)"

echo "== 4c. --ff-peers moves a clean peer checkout, and only that =="
git -C "$B" update-ref refs/remotes/machine-2-32gb/feature/b "$(git -C "$B" rev-parse HEAD)" 2>/dev/null || true
B_TIP_BEFORE="$(git -C "$B" rev-parse refs/remotes/box-18gb/feature/a)"
"$CLI" --machine-sync --repo "$A" --machines-file "$REG" --machine peer-b-64gb --push --ff-peers >/dev/null 2>&1
check "--ff-peers fast-forwards the peer's checked-out branch" "$B_TIP_BEFORE" "$(git -C "$B" rev-parse HEAD)"
printf 'dirty
' >> "$B/tracked.txt"
B_DIRTY_TIP="$(git -C "$B" rev-parse HEAD)"
printf 'next\n' >> "$A/tracked.txt"
git -C "$A" commit -qam "advance a"
"$CLI" --machine-sync --repo "$A" --machines-file "$REG" --machine peer-b-64gb --push --ff-peers >/dev/null 2>&1
check "--ff-peers refuses to move a dirty peer tree" "$B_DIRTY_TIP" "$(git -C "$B" rev-parse HEAD)"
git -C "$B" checkout -q -- tracked.txt

echo "== 5. repeat run is idempotent =="
B_HEAD_AFTER_FIRST="$(git -C "$B" rev-parse HEAD)"
"$CLI" --machine-sync --repo "$A" --machines-file "$REG" --machine peer-b-64gb --both >/dev/null 2>&1
RC2=$?
check "second sync exits 0" "0" "$RC2"
check "peer HEAD still unchanged" "$B_HEAD_AFTER_FIRST" "$(git -C "$B" rev-parse HEAD)"

echo "== 6. capacity filtering =="
DRY="$("$CLI" --machine-sync --repo "$A" --machines-file "$REG" --min-ram 32 --dry-run 2>&1)"
if printf '%s' "$DRY" | grep -q 'peer-b-64gb' && ! printf '%s' "$DRY" | grep -q 'tinypeer-8gb'; then
    ok "--min-ram 32 selects the 64 GB peer and skips the 8 GB one"
else
    bad "--min-ram 32 did not filter by capacity"; printf '%s\n' "$DRY" | sed 's/^/    | /'
fi

echo "== 7. --status reports without moving anything =="
ST="$("$CLI" --machine-sync --repo "$A" --machines-file "$REG" --machine peer-b-64gb --status 2>&1)"
if printf '%s' "$ST" | grep -q 'feature/b'; then ok "--status lists the peer's known branches"; else bad "--status did not report peer refs"; printf '%s\n' "$ST" | sed 's/^/    | /'; fi

echo "== 8. --json is valid JSON =="
JS="$("$CLI" --machine-sync --repo "$A" --machines-file "$REG" --machine peer-b-64gb --json 2>/dev/null)"
if printf '%s' "$JS" | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["peers"][0]["name"]=="peer-b-64gb"; assert d["peers"][0]["ram_gb"]==64' 2>/dev/null; then
    ok "--json parses and carries the peer capacity"
else
    bad "--json did not parse"; printf '%s\n' "$JS" | sed 's/^/    | /'
fi

echo "== 8b. a one-direction run succeeds without the other direction =="
"$CLI" --machine-sync --repo "$A" --machines-file "$REG" --machine peer-b-64gb --pull >/dev/null 2>&1
check "pull-only exits 0" "0" "$?"
"$CLI" --machine-sync --repo "$A" --machines-file "$REG" --machine peer-b-64gb --push >/dev/null 2>&1
check "push-only exits 0" "0" "$?"

echo "== 9. a missing peer repository fails closed =="
printf 'peer-b-64gb=%s\n' "$(dirname "$B")" > "${WORK}/machines-bad.txt"
printf 'box-18gb=self\npeer-b-64gb=%s/nonexistent-root\n' "${WORK}" >> "${WORK}/machines-bad.txt"
"$CLI" --machine-sync --repo "$A" --machines-file "${WORK}/machines-bad.txt" --machine peer-b-64gb >/dev/null 2>&1
RC3=$?
check "unreachable peer exits 1" "1" "$RC3"

# ── links: a peer path recorded once, used without flags ─────────────────────
#
# The failure this covers is the one that made the verb unusable in practice: peer paths were guessed
# as `<peer-root>/<repo-name>`, so a repo kept under different trees on two machines was addressed at
# a path that did not exist. A link is the fix, and these assertions are what keep it working.
echo "== 10. --machine-link records a peer path that --machine-sync then uses =="
LINKS="${WORK}/links.txt"
export AINISH_LINKS_FILE="$LINKS"
# Deliberately give the peer a DIFFERENT directory name, so the name-based guess cannot succeed and
# only the recorded link can resolve the path.
C="${WORK}/peer-c/renamed-demo"
mkdir -p "$(dirname "$C")"
git clone -q "$SRC" "$C"
printf 'box-18gb=self\npeer-c-32gb=%s\n' "$(dirname "$C")" > "${WORK}/machines-c.txt"
LK="$("$CLI" --machine-link --repo "$A" --peer peer-c-32gb \
        --peer-path "$C" --machines-file "${WORK}/machines-c.txt" 2>&1)"
check "--machine-link exits 0" "0" "$?"
[[ -f "$LINKS" ]] && ok "links registry written" || bad "links registry missing"
grep -qF "peer-c-32gb | $C" "$LINKS" 2>/dev/null && ok "registry records the peer path" \
    || bad "registry does not record the peer path"
# The name-based guess would look for <peer root>/demo, which does not exist.
SY="$("$CLI" --machine-sync --repo "$A" --machines-file "${WORK}/machines-c.txt" \
        --machine peer-c-32gb --direction-push 2>/dev/null || true)"
SY="$("$CLI" --machine-sync --repo "$A" --machines-file "${WORK}/machines-c.txt" \
        --machine peer-c-32gb --push 2>&1)"
check "sync through the link exits 0" "0" "$?"
if printf '%s' "$SY" | grep -q 'path from link'; then
    ok "sync reports the path came from the link"
else
    bad "sync did not report a linked path"; printf '%s\n' "$SY" | sed 's/^/    | /'
fi

echo "== 11. --machine-link installed a working post-commit hook =="
[[ -f "$A/.git/hooks/post-commit" ]] && ok "post-commit hook installed" || bad "no post-commit hook"
grep -qF "AINISH-CODER MACHINE SYNC START" "$A/.git/hooks/post-commit" 2>/dev/null \
    && ok "hook carries the managed block" || bad "hook block missing"
# The hook must send, never receive: receiving moves this machine's branch unattended.
grep -qF -- "--push" "$A/.git/hooks/post-commit" 2>/dev/null && ok "hook is push-only" \
    || bad "hook is not push-only"
grep -qF -- "--linked-only" "$A/.git/hooks/post-commit" 2>/dev/null \
    && ok "hook is scoped to linked peers" || bad "hook would push to every peer"

echo "== 11b. a commit propagates to the linked peer with no command =="
# The peer must be on the SAME branch for a fast-forward to be legitimate — a peer on a different
# branch is deliberately left alone (asserted in 4c). A is on feature/a here, so put C there too.
git -C "$C" checkout -q -B feature/a 2>/dev/null || git -C "$C" checkout -q feature/a
C_BEFORE="$(git -C "$C" rev-parse HEAD)"
printf 'linked edit\n' > "$A/linked-edit.txt"
git -C "$A" add linked-edit.txt
git -C "$A" commit -qm "linked edit"
A_AFTER="$(git -C "$A" rev-parse HEAD)"
C_AFTER="$(git -C "$C" rev-parse HEAD)"
check "peer advanced to the new commit automatically" "$A_AFTER" "$C_AFTER"
[[ "$C_BEFORE" != "$C_AFTER" ]] && ok "peer HEAD moved off its old commit" || bad "peer HEAD never moved"

echo "== 11c. the hook is idempotent and removable =="
HOOK_SUM_BEFORE="$(cksum "$A/.git/hooks/post-commit" 2>/dev/null)"
"$CLI" --machine-link --repo "$A" --peer peer-c-32gb --peer-path "$C" \
    --machines-file "${WORK}/machines-c.txt" >/dev/null 2>&1
HOOK_SUM_AFTER="$(cksum "$A/.git/hooks/post-commit" 2>/dev/null)"
check "re-linking does not stack hook blocks" "$HOOK_SUM_BEFORE" "$HOOK_SUM_AFTER"
check "re-linking keeps one registry row" "1" "$(grep -cF "peer-c-32gb | $C" "$LINKS" 2>/dev/null)"
"$CLI" --machine-link --repo "$A" --peer peer-c-32gb --remove \
    --machines-file "${WORK}/machines-c.txt" >/dev/null 2>&1
check "--remove exits 0" "0" "$?"
grep -qF "peer-c-32gb" "$LINKS" 2>/dev/null && bad "link survived --remove" || ok "link removed"
[[ -f "$A/.git/hooks/post-commit" ]] && bad "hook survived --remove" || ok "hook removed with the link"

echo "== 12. --all runs every linked repo, and fails closed when nothing is linked =="
# Re-link both A and a second clone, then sync both in one command.
D="${WORK}/peer-c/renamed-two"
git clone -q "$SRC" "$D"
"$CLI" --machine-link --repo "$A" --peer peer-c-32gb --peer-path "$C" \
    --machines-file "${WORK}/machines-c.txt" --no-hooks >/dev/null 2>&1
ALL="$("$CLI" --machine-sync --all --machines-file "${WORK}/machines-c.txt" 2>&1)"
check "--all exits 0" "0" "$?"
if printf '%s' "$ALL" | grep -q 'renamed-demo'; then ok "--all visited the linked repo"; else
    bad "--all did not visit the linked repo"; printf '%s\n' "$ALL" | sed 's/^/    | /'
fi
EMPTY="${WORK}/links-empty.txt"
: > "$EMPTY"
AINISH_LINKS_FILE="$EMPTY" "$CLI" --machine-sync --all --machines-file "${WORK}/machines-c.txt" >/dev/null 2>&1
check "--all with no links exits 1 (nothing linked is not success)" "1" "$?"

echo "== 13. --quiet is silent, and errors still reach stderr =="
QUIET_OUT="$("$CLI" --machine-sync --repo "$A" --machines-file "${WORK}/machines-c.txt" \
    --machine peer-c-32gb --push --linked-only --quiet 2>/dev/null)"
check "--quiet prints nothing on stdout" "" "$QUIET_OUT"

echo "== 14. --dry-run survives a peer that has never synced from here =="
# The regression: an unguarded `rev-list` against a missing peer ref aborted the whole run under
# `set -e`, printing a truncated header and exiting 1. A fresh checkout has no such ref.
# The checkout must share the repo's directory name in its OWN root, or the peer resolves to a path
# that does not exist and the dry run reports "unreachable" instead of forecasting.
E_ROOT="${WORK}/peer-fresh"
E="${E_ROOT}/demo"
mkdir -p "$E_ROOT"
git clone -q "$SRC" "$E"
printf 'box-18gb=self\nfresh-8gb=%s\n' "$E_ROOT" > "${WORK}/machines-fresh.txt"
DRY="$("$CLI" --machine-sync --repo "$A" --machines-file "${WORK}/machines-fresh.txt" \
    --machine fresh-8gb --dry-run 2>&1)"
check "--dry-run on a never-synced peer exits 0" "0" "$?"
if printf '%s' "$DRY" | grep -qi 'never synced'; then
    ok "--dry-run explains that the peer has no ref yet"
else
    bad "--dry-run gave no forecast for an unsynced peer"; printf '%s\n' "$DRY" | sed 's/^/    | /'
fi

# ── branch materialisation and --latest ─────────────────────────────────────
#
# A delivered refs/remotes/<machine>/<branch> is not a branch you can work on. These assertions pin the
# two properties that make "sync all branches" true: absent branches are created, and an existing
# branch that disagrees is never moved.
echo "== 15. --branches materialises every branch on the peer =="
M="${WORK}/peer-m/src-demo"
N="${WORK}/peer-m/dst-demo"
mkdir -p "$(dirname "$M")" "$(dirname "$N")"
git clone -q "$SRC" "$M"
git clone -q "$SRC" "$N"
# Give M two branches that N does not have.
git -C "$M" checkout -q -b feat/alpha && git -C "$M" -c user.email=g@a -c user.name=g commit -q --allow-empty -m alpha
git -C "$M" checkout -q -b feat/beta  && git -C "$M" -c user.email=g@a -c user.name=g commit -q --allow-empty -m beta
git -C "$M" checkout -q main
printf 'box-18gb=self\npeer-m-16gb=%s\n' "$(dirname "$N")" > "${WORK}/machines-m.txt"
# The peer directory is deliberately named differently from this repo, so only a recorded link can
# resolve it — the same situation as D:/Code/x on Windows versus a remote code root on the Mac.
"$CLI" --machine-link --repo "$M" --peer peer-m-16gb --peer-path "$N" \
    --machines-file "${WORK}/machines-m.txt" --no-hooks >/dev/null 2>&1
check "peer starts with only main" "main" "$(git -C "$N" branch --format='%(refname:short)' | tr '\n' ' ' | sed 's/ $//')"
MB="$("$CLI" --machine-sync --repo "$M" --machines-file "${WORK}/machines-m.txt" \
    --machine peer-m-16gb --push --branches 2>&1)"
check "--branches exits 0" "0" "$?"
N_BRANCHES="$(git -C "$N" branch --format='%(refname:short)' | sort | tr '\n' ' ')"
if printf '%s' "$N_BRANCHES" | grep -q 'feat/alpha' && printf '%s' "$N_BRANCHES" | grep -q 'feat/beta'; then
    ok "peer gained feat/alpha and feat/beta as local branches"
else
    bad "peer did not gain the branches (has: $N_BRANCHES)"; printf '%s\n' "$MB" | sed 's/^/    | /'
fi
# A created branch must point at the sender's tip, not merely exist.
check "created branch points at the sender's tip" \
    "$(git -C "$M" rev-parse feat/alpha)" "$(git -C "$N" rev-parse feat/alpha)"

echo "== 16. a diverged branch is never moved =="
# Both sides get their own commit on the same branch name, with no common tip.
git -C "$N" checkout -q -b feat/diverged
git -C "$N" -c user.email=g@a -c user.name=g commit -q --allow-empty -m "N-only work"
N_DIV_TIP="$(git -C "$N" rev-parse feat/diverged)"
git -C "$M" checkout -q -b feat/diverged
git -C "$M" -c user.email=g@a -c user.name=g commit -q --allow-empty -m "M-only work"
git -C "$M" checkout -q main
DV="$("$CLI" --machine-sync --repo "$M" --machines-file "${WORK}/machines-m.txt" \
    --machine peer-m-16gb --push --branches 2>&1)"
check "--branches exits 0 when a branch diverges" "0" "$?"
check "the peer's diverged branch is byte-identical afterwards" "$N_DIV_TIP" "$(git -C "$N" rev-parse feat/diverged)"
if printf '%s' "$DV" | grep -qi 'DIVERGED'; then
    ok "the divergence is reported, not hidden"
else
    bad "divergence was not reported"; printf '%s\n' "$DV" | sed 's/^/    | /'
fi

echo "== 17. --latest names the newest machine per branch =="
LT="$("$CLI" --machine-sync --repo "$M" --machines-file "${WORK}/machines-m.txt" \
    --machine peer-m-16gb --latest 2>&1)"
check "--latest exits 0" "0" "$?"
if printf '%s' "$LT" | grep -q 'feat/alpha'; then
    ok "--latest reports every branch"
else
    bad "--latest did not list branches"; printf '%s\n' "$LT" | sed 's/^/    | /'
fi
if printf '%s' "$LT" | grep -q 'NEWEST ON'; then ok "--latest has a where column"; else bad "--latest lacks the machine column"; fi
LJ="$("$CLI" --machine-sync --repo "$M" --machines-file "${WORK}/machines-m.txt" \
    --machine peer-m-16gb --latest --json 2>/dev/null)"
if printf '%s' "$LJ" | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["format"]=="ainish-coder/machine-latest/v1"; assert len(d["branches"])>=3' 2>/dev/null; then
    ok "--latest --json parses and carries branches"
else
    bad "--latest --json did not parse"; printf '%s\n' "$LJ" | sed 's/^/    | /'
fi
# The newest commit on feat/alpha is M's, so M must be named as the holder.
if printf '%s' "$LJ" | python3 -c '
import json,sys
d=json.load(sys.stdin)
row=[b for b in d["branches"] if b["branch"]=="feat/alpha"][0]
assert row["newest_machine"].split("+")[0].split("~")[0]=="box-18gb", row
' 2>/dev/null; then
    ok "--latest attributes feat/alpha to the machine that holds it"
else
    bad "--latest misattributed feat/alpha"
fi

echo "== 18. cross-platform UTC dates, missing-repo vs unreachable hint, and --doctor --json =="
if printf '%s' "$LT" | grep -qE '20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}'; then
    ok "--latest formats UTC ISO timestamps (not raw epoch) on this platform"
else
    bad "--latest did not format UTC ISO timestamp"; printf '%s\n' "$LT" | sed 's/^/    | /'
fi

MISSING_PEER="${WORK}/peer-missing-root"
mkdir -p "$MISSING_PEER"
printf 'box-18gb=self\ngone-16gb=%s\n' "$MISSING_PEER" > "${WORK}/machines-gone.txt"
MISS_OUT="$("$CLI" --machine-sync --repo "$M" --machines-file "${WORK}/machines-gone.txt" \
    --machine gone-16gb --latest 2>&1)"
if printf '%s' "$MISS_OUT" | grep -q -- '--machine-link'; then
    ok "missing local repo at peer path suggests --machine-link fix"
else
    bad "missing repo did not suggest --machine-link"; printf '%s\n' "$MISS_OUT" | sed 's/^/    | /'
fi

DOC_HERMES="${WORK}/doc-hermes"
DOC_PI="${WORK}/doc-pi"
for p in context-elephant context-goldfish consolidate-elephant consolidate-goldfish consolidate-archivist consolidate-structural; do
    mkdir -p "${DOC_HERMES}/profiles/${p}"
    printf 'model:\n  default: local-router/fallback-models\n' > "${DOC_HERMES}/profiles/${p}/config.yaml"
done
mkdir -p "$DOC_PI"
printf '{"providers":{"local-router":{"baseUrl":"http://127.0.0.1:11434/v1"}}}\n' > "${DOC_PI}/models.json"
DOC_JSON="$(AINISH_LOCAL_ROUTER_URL="http://127.0.0.1:9" \
    "$CLI" --machine-sync --doctor --json --machines-file "${WORK}/machines-c.txt" --links-file "$LINKS" 2>/dev/null || true)"
if printf '%s' "$DOC_JSON" | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["format"]=="ainish-coder/machine-doctor/v1"; assert d["context_agents"]["mode"]=="deterministic"; assert d["context_agents"]["engine_present"] is True' 2>/dev/null; then
    ok "--machine-sync --doctor --json reports deterministic context engine"
else
    bad "--machine-sync --doctor --json payload invalid"; printf '%s\n' "$DOC_JSON" | sed 's/^/    | /'
fi

echo "== 19. PQC agent-read-only gitignored federation CoD exchange =="
FED_TODAY="$(date -u +%F)"
FED_A="${WORK}/fed-a/demo"
FED_B="${WORK}/fed-b/demo"
mkdir -p "$(dirname "$FED_A")" "$(dirname "$FED_B")"
git clone -q "$SRC" "$FED_A"
git clone -q "$SRC" "$FED_B"
printf '\n.agents/federation/*.md\n' >> "$FED_A/.gitignore"
printf '\n.agents/federation/*.md\n' >> "$FED_B/.gitignore"
git -C "$FED_A" add .gitignore && git -C "$FED_A" commit -qm "chore: ignore federation md"
git -C "$FED_B" add .gitignore && git -C "$FED_B" commit -qm "chore: ignore federation md"
git -C "$FED_A" checkout -qb feat/fed-alpha
echo "alpha" > "$FED_A/alpha.txt"
git -C "$FED_A" add alpha.txt && git -C "$FED_A" commit -qm "feat: alpha on A"
git -C "$FED_B" checkout -qb feat/fed-beta
echo "beta" > "$FED_B/beta.txt"
git -C "$FED_B" add beta.txt && git -C "$FED_B" commit -qm "feat: beta on B"

cat > "${WORK}/machines-fed.txt" <<EOF
box-18gb=self
peer-b-64gb=$(dirname "$FED_B")
EOF

FED_OUT="$("$CLI" --machine-sync --repo "$FED_A" --machines-file "${WORK}/machines-fed.txt" --machine peer-b-64gb --both 2>&1)"
[[ -f "${FED_A}/.agents/federation/${FED_TODAY}.md" && -f "${FED_B}/.agents/federation/${FED_TODAY}.md" ]] \
    && ok "PQC federation CoD file materialized on both peers" \
    || bad "PQC federation CoD file missing after sync: $FED_OUT"
grep -q 'box-18gb | branch:feat/fed-alpha' "${FED_B}/.agents/federation/${FED_TODAY}.md" \
    && grep -q 'peer-b-64gb | branch:feat/fed-beta' "${FED_A}/.agents/federation/${FED_TODAY}.md" \
    && ok "both peers hold union-merged CoD entries from each other" \
    || bad "federation CoD entries did not union-merge across peers"
[[ ! -w "${FED_A}/.agents/federation/${FED_TODAY}.md" && ! -w "${FED_B}/.agents/federation/${FED_TODAY}.md" ]] \
    && ok "federation CoD files are OS-locked read-only for agents on both peers" \
    || bad "federation CoD files are writable (agent read-only lock missing)"
[[ -z "$(git -C "$FED_A" status --porcelain)" && -z "$(git -C "$FED_B" status --porcelain)" ]] \
    && ok "gitignored federation CoD files leave both git trees completely clean" \
    || bad "federation CoD files dirtied git status"

echo "== 19b. automation census: opt-in, enum-only, replace-by-key =="
# DEFAULT: no --include-automations -> the machine census must NOT be published. Merely
# deploying this code must not begin describing the machine to peers.
grep -q 'branch:automations' "${FED_A}/.agents/federation/${FED_TODAY}.md" \
    && bad "automation census published without --include-automations" \
    || ok "automation census is opt-in: absent by default"
# Below the protocol block only: the protocol DOCUMENTS the `- jobs:` grammar, and that
# documentation is not a published census line.
if python3 -c 'import sys; t=open(sys.argv[1]).read(); sys.exit(0 if "- jobs:" in t[t.rfind("</PROTOCOL>"):] else 1)' "${FED_A}/.agents/federation/${FED_TODAY}.md"; then
    bad "a - jobs: census line was published without --include-automations"
else
    ok "no - jobs: census line is published by default"
fi

# OPT-IN: the census must travel to the peer inside the same PQC envelope.
FED_OUT="$("$CLI" --machine-sync --repo "$FED_A" --machines-file "${WORK}/machines-fed.txt" --machine peer-b-64gb --both --include-automations 2>&1)"
FED_L="${FED_A}/.agents/federation/${FED_TODAY}.md"
grep -q 'box-18gb | branch:automations' "$FED_L" \
    && ok "local census written for self machine" \
    || bad "no census block for self machine after --include-automations: $FED_OUT"
grep -q 'peer-b-64gb | branch:automations' "$FED_L" \
    && ok "peer census crossed the PQC envelope and merged locally" \
    || bad "peer census did not arrive (pull leg missing --include-automations): $FED_OUT"
grep -q 'peer-b-64gb | branch:automations' "${FED_B}/.agents/federation/${FED_TODAY}.md" \
    || bad "self census did not reach the peer (push leg missing --include-automations)"
grep -q '\- jobs: root-cron=unknown' "$FED_L" \
    && ok "unenumerable root crontab surfaces as a sentinel, never silence" \
    || bad "root-cron=unknown sentinel missing from census"
grep -q '\- jobs: kind=launchd-agent' "$FED_L" \
    && ok "launchd agents classed into the census" \
    || bad "no launchd-agent rows in census"

# LEAK PROBE: what the peer now holds. Class tokens only.
FED_PROBE="${FED_B}/.agents/federation/${FED_TODAY}.md"
if grep -qiE 'acp-watch|localrouter|cloudflared|ollama|hermes|/Users/|/Volumes/|\.plist|attlocal|LaunchAgents|/Library/' "$FED_PROBE"; then
    bad "census leaked an infrastructure identifier to the peer: $(grep -iE 'acp-watch|localrouter|cloudflared|ollama|hermes|/Users/|/Volumes/|\.plist|attlocal|LaunchAgents|/Library/' "$FED_PROBE" | head -3)"
else
    ok "census carries class tokens only: no label/path/vendor token reached the peer"
fi
# Every - jobs: line on both sides must satisfy the grammar, and every block must carry
# AT MOST ONE stamp (a stamp is the receiver's annotation; two would mean a double merge).
if python3 - "${REPO}/src" "$FED_L" "${FED_B}/.agents/federation/${FED_TODAY}.md" <<'PYCHK'
import re, sys
sys.path.insert(0, sys.argv[1])
import automation_enum as a
bad = 0
for path in sys.argv[2:]:
    body = open(path, encoding="utf-8").read()
    body = body[body.rfind("</PROTOCOL>"):] if "</PROTOCOL>" in body else body
    for ln in body.splitlines():
        if ln.startswith("- jobs:") and not a.validate_jobs_line(ln):
            print("INVALID jobs line in %s: %s" % (path, ln[:100])); bad += 1
    import importlib.util
    _spec = importlib.util.spec_from_file_location("fed", sys.argv[1] + "/federation_pqc.py")
    fed = importlib.util.module_from_spec(_spec); sys.modules["fed"] = fed; _spec.loader.exec_module(fed)
    for blk in re.split(r"(?m)^(?=### \[)", body)[1:]:
        stamps = [ln for ln in blk.splitlines() if ln.startswith("- pqc:")]
        if len(stamps) > 1:
            print("block has %d stamps in %s: %s" % (len(stamps), path, blk.splitlines()[0][:60])); bad += 1
        for st in stamps:
            # A stamp must be canonical AND belong to this block (`of=` binds it).
            if not fed._is_receiver_stamp(st, blk):
                print("stamp does not belong to its entry in %s: %s" % (path, st[:80])); bad += 1
sys.exit(1 if bad else 0)
PYCHK
then
    ok "every - jobs: line validates; every stamp is canonical, single, and bound to its entry"
else
    bad "invalid - jobs: line, a double stamp, or a stamp that does not belong to its entry"
fi

# REPLACE-BY-KEY: a second run must refresh the census, not append a second copy.
CENSUS_N_BEFORE="$(grep -c 'box-18gb | branch:automations' "$FED_L")"
FED_OUT="$("$CLI" --machine-sync --repo "$FED_A" --machines-file "${WORK}/machines-fed.txt" --machine peer-b-64gb --both --include-automations 2>&1)"
CENSUS_N_AFTER="$(grep -c 'box-18gb | branch:automations' "$FED_L" || true)"
[[ "$CENSUS_N_AFTER" -le 1 ]] \
    && ok "census replaced by key after a second run ($CENSUS_N_BEFORE -> $CENSUS_N_AFTER block)" \
    || bad "census union-appended on re-run: $CENSUS_N_BEFORE -> $CENSUS_N_AFTER blocks"
# ...and the file must still be OS-locked read-only.
[[ ! -w "$FED_L" ]] \
    && ok "census-bearing ledger is still OS-locked read-only" \
    || bad "census-bearing ledger became writable"
# CoD event entries must survive alongside the census.
grep -q 'box-18gb | branch:feat/fed-alpha' "$FED_L" \
    && ok "CoD event entries coexist with the census block" \
    || bad "census displaced CoD event entries"

echo "== 19c. received entries carry the AUTHENTICATED signer; own entries are not echoed back =="
# What A holds FROM B must be stamped with B's name: the signature proves the sender.
# The body is everything below the protocol block; the protocol's own example is not an entry.
FED_BODY_A="$(python3 -c 'import sys; t=open(sys.argv[1]).read(); sys.stdout.write(t[t.rfind("</PROTOCOL>"):])' "$FED_L")"
printf '%s\n' "$FED_BODY_A" | grep -A4 'peer-b-64gb | branch:feat/fed-beta' | grep -qE -- '- pqc: sender=peer-b-64gb sig=[0-9a-f]{16} of=[0-9a-f]{16}$' \
    && ok "entry received from the peer is stamped with the peer as signer" \
    || bad "received entry has no authenticated-sender stamp: $(printf '%s\n' "$FED_BODY_A" | grep -A4 'branch:feat/fed-beta' | tr '\n' '|')"
# An entry naming A's own machine is A's own: no stamp (it was written here), and a peer
# echoing it back must not file A's words as a foreign claim about A.
[ "$(printf '%s\n' "$FED_BODY_A" | grep -c '^### \[.*box-18gb | branch:feat/fed-alpha')" -eq 1 ] \
    && ! printf '%s\n' "$FED_BODY_A" | grep -A4 'box-18gb | branch:feat/fed-alpha' | grep -q -- '- pqc:' \
    && ok "own entry appears exactly once, un-stamped (never echoed back as a foreign claim)" \
    || bad "own entry is duplicated or stamped: $(printf '%s\n' "$FED_BODY_A" | grep -c '^### \[.*box-18gb | branch:feat/fed-alpha') copies"
# Every entry from the peer carries exactly one stamp. Counted per BLOCK: a census block
# is ~25 lines, so a fixed line window cannot see its stamp.
if python3 - "$FED_L" <<'PYSTAMP'
import re, sys
body = open(sys.argv[1], encoding="utf-8").read()
body = body[body.rfind("</PROTOCOL>"):]
ok = True
for blk in re.split(r"(?m)^(?=### \[)", body)[1:]:
    lines = blk.splitlines()
    stamps = sum(1 for ln in lines if ln.startswith("- pqc:"))
    if "peer-b-64gb |" in lines[0] and stamps != 1:
        print("peer block has %d stamps: %s" % (stamps, lines[0][:70])); ok = False
    if "box-18gb |" in lines[0] and stamps != 0:
        print("own block is stamped: %s" % lines[0][:70]); ok = False
sys.exit(0 if ok else 1)
PYSTAMP
then
    ok "every received entry carries exactly one stamp; own entries carry none"
else
    bad "stamp count is wrong for a peer or own entry"
fi
! printf '%s\n' "$FED_BODY_A" | grep -q 'CLAIM-MISMATCH' \
    && ok "an honest exchange flags nothing" \
    || bad "an honestly signed entry was flagged: $(printf '%s\n' "$FED_BODY_A" | grep 'CLAIM-MISMATCH' | head -2)"

echo "== 19d. a peer writing an entry in ANOTHER machine's name =="
# B writes an entry that claims to be A. B's real key signs it, so the signature verifies.
# Two machines receive it and must react differently:
#   A (the machine being impersonated) refuses it: it accepts nobody speaking for it.
#   D (a bystander with its OWN name) records it, stamped with B as the real signer and
#     flagged, because B is asking D to believe something about A on B's word alone.
FED_B_LEDGER="${FED_B}/.agents/federation/${FED_TODAY}.md"
HOSTILE_MARK="approved-everything-marker"
if AINISH_FEDERATION_NO_IMMUTABLE=1 python3 - "${REPO}/src/federation_pqc.py" "$FED_B_LEDGER" "$HOSTILE_MARK" <<'PYHOSTILE'
import importlib.util, pathlib, sys
spec = importlib.util.spec_from_file_location("fed", sys.argv[1])
fed = importlib.util.module_from_spec(spec); sys.modules["fed"] = fed; spec.loader.exec_module(fed)
path = pathlib.Path(sys.argv[2])
fed.unlock_readonly(path)
with open(path, "a", encoding="utf-8") as fh:
    fh.write("\n### [2026-11-29T23:59:00Z] box-18gb | branch:main | pr:none | tip:0000000 | state:ready\n"
             "- cod: %s -> merged -> nothing to review\n" % sys.argv[3])
PYHOSTILE
then
    ok "hostile entry planted in the peer ledger (claims box-18gb; peer-b-64gb will sign it)"
else
    bad "could not plant the hostile entry; the attribution test below is inconclusive"
fi

# A: the impersonated machine refuses the entry.
FED_OUT="$("$CLI" --machine-sync --repo "$FED_A" --machines-file "${WORK}/machines-fed.txt" --machine peer-b-64gb --pull 2>&1)"
if grep -q -- "$HOSTILE_MARK" "$FED_L"; then
    bad "the impersonated machine accepted an entry written in its name"
else
    ok "the impersonated machine refuses an entry written in its name"
fi

# D: a real bystander, with its own machine name, holding no original of the entry.
FED_D="${WORK}/fed-d/demo"
mkdir -p "$(dirname "$FED_D")"
git clone -q "$SRC" "$FED_D"
printf '\n.agents/federation/*.md\n' >> "$FED_D/.gitignore"
cat > "${WORK}/machines-fed-d.txt" <<EOF
bystander-64gb=self
peer-b-64gb=$(dirname "$FED_B")
EOF
FED_D_LEDGER="${FED_D}/.agents/federation/${FED_TODAY}.md"
"$CLI" --machine-sync --repo "$FED_D" --machines-file "${WORK}/machines-fed-d.txt" --machine peer-b-64gb --pull >/dev/null 2>&1
if [ -f "$FED_D_LEDGER" ] && grep -q -- "$HOSTILE_MARK" "$FED_D_LEDGER" && \
   grep -A2 -- "$HOSTILE_MARK" "$FED_D_LEDGER" | grep -q 'sender=peer-b-64gb.*CLAIM-MISMATCH: header says box-18gb'; then
    ok "a bystander records it, stamped with the real signer and flagged"
else
    bad "a bystander cannot tell who signed the impersonating entry"
fi
# ...and the bystander must NOT have stamped it as though box-18gb wrote it.
if [ -f "$FED_D_LEDGER" ] && grep -B1 -A2 -- "$HOSTILE_MARK" "$FED_D_LEDGER" | grep -q -- '- pqc: sender=box-18gb'; then
    bad "the bystander attributes the forged entry to the impersonated machine"
else
    ok "the bystander does not attribute the forged entry to the impersonated machine"
fi

echo "== 20. symmetric --pull --branches materialises peer branches & fast-forwards clean local branch =="
SYM_A="${WORK}/sym-a/demo"
SYM_B="${WORK}/sym-b/demo"
mkdir -p "$(dirname "$SYM_A")" "$(dirname "$SYM_B")"
git clone -q "$SRC" "$SYM_A"
git clone -q "$SRC" "$SYM_B"
# Peer B advances main AND creates a peer-only feature branch.
printf 'peer main advance\n' >> "$SYM_B/tracked.txt"
git -C "$SYM_B" commit -qam "peer advance main"
SYM_B_MAIN="$(git -C "$SYM_B" rev-parse main)"
git -C "$SYM_B" checkout -qb feat/from-peer
printf 'peer feature\n' > "$SYM_B/peer-feat.txt"
git -C "$SYM_B" add peer-feat.txt && git -C "$SYM_B" commit -qm "peer feat"
SYM_B_FEAT="$(git -C "$SYM_B" rev-parse feat/from-peer)"
git -C "$SYM_B" checkout -q main
printf 'box-18gb=self\npeer-sym-64gb=%s\n' "$(dirname "$SYM_B")" > "${WORK}/machines-sym.txt"
SYM_OUT="$("$CLI" --machine-sync --repo "$SYM_A" --machines-file "${WORK}/machines-sym.txt" --machine peer-sym-64gb --pull --branches 2>&1)"
check "symmetric pull exits 0" "0" "$?"
check "clean local main fast-forwarded from peer" "$SYM_B_MAIN" "$(git -C "$SYM_A" rev-parse main)"
check "peer-only branch materialized locally" "$SYM_B_FEAT" "$(git -C "$SYM_A" rev-parse feat/from-peer 2>/dev/null || echo MISSING)"

echo "== 21. --all forwards --branches and --linked-only in isolated subshells =="
ALL_A="${WORK}/all-a/demo"
ALL_B="${WORK}/all-b/demo"
mkdir -p "$(dirname "$ALL_A")" "$(dirname "$ALL_B")"
git clone -q "$SRC" "$ALL_A"
git clone -q "$SRC" "$ALL_B"
git -C "$ALL_A" checkout -qb feat/all-flag-check
git -C "$ALL_A" commit -q --allow-empty -m "all flag check"
git -C "$ALL_A" checkout -q main
printf 'box-18gb=self\npeer-all-32gb=%s\nunlinked-99gb=%s/nonexistent\n' "$(dirname "$ALL_B")" "$WORK" > "${WORK}/machines-all.txt"
LINKS_ALL="${WORK}/links-all.txt"
"$CLI" --machine-link --repo "$ALL_A" --peer peer-all-32gb --peer-path "$ALL_B" \
    --machines-file "${WORK}/machines-all.txt" --links-file "$LINKS_ALL" --no-hooks >/dev/null 2>&1
ALL_OUT="$("$CLI" --machine-sync --all --push --branches --linked-only \
    --machines-file "${WORK}/machines-all.txt" --links-file "$LINKS_ALL" 2>&1)"
check "--all --branches --linked-only exits 0 (ignores unlinked broken peer)" "0" "$?"
check "--all forwarded --branches to materialize feat/all-flag-check on peer" \
    "$(git -C "$ALL_A" rev-parse feat/all-flag-check)" "$(git -C "$ALL_B" rev-parse feat/all-flag-check 2>/dev/null || echo MISSING)"

echo "== 22. _ml_cli_path resolves worktrees to the durable main checkout =="
ML_CLI="$(bash -c 'source "'"$REPO"'/src/machine_link.sh" >/dev/null 2>&1; _ml_cli_path' 2>/dev/null)"
[[ -x "$ML_CLI" ]] && ok "_ml_cli_path returns an executable CLI ($ML_CLI)" || bad "_ml_cli_path not executable: $ML_CLI"
case "$ML_CLI" in
    *"/ainish-coder-worktrees/"*) bad "_ml_cli_path pointed into disposable worktree: $ML_CLI" ;;
    *) ok "_ml_cli_path resolved out of disposable worktree" ;;
esac

echo "== 23. sibling worktree uncommitted edits are snapshotted across peers =="
WT_MAIN="${WORK}/wt-a/demo"
WT_PEER="${WORK}/wt-b/demo"
WT_SIB="${WORK}/wt-a-sib"
mkdir -p "$(dirname "$WT_MAIN")" "$(dirname "$WT_PEER")"
git clone -q "$SRC" "$WT_MAIN"
git clone -q "$SRC" "$WT_PEER"
git -C "$WT_MAIN" worktree add -q -b feat/wt-parallel "$WT_SIB"
printf 'parallel agent wip\n' > "$WT_SIB/wt-note.txt"
printf 'box-18gb=self\npeer-wt-64gb=%s\n' "$(dirname "$WT_PEER")" > "${WORK}/machines-wt.txt"
WT_OUT="$("$CLI" --machine-sync --repo "$WT_MAIN" --machines-file "${WORK}/machines-wt.txt" --machine peer-wt-64gb --push 2>&1)"
check "sync with dirty sibling worktree exits 0" "0" "$?"
check "peer received sibling worktree WIP snapshot" "parallel agent wip" \
    "$(git -C "$WT_PEER" show 'refs/machine-sync/box-18gb/feat/wt-parallel:wt-note.txt' 2>/dev/null || echo MISSING)"

echo "== 24. --bootstrap clones a missing peer repo from bundle =="
BOOT_ROOT="${WORK}/boot-peer"
mkdir -p "$BOOT_ROOT"
printf 'box-18gb=self\ncloud-a100-80gb=%s\n' "$BOOT_ROOT" > "${WORK}/machines-boot.txt"
BOOT_OUT="$("$CLI" --machine-sync --repo "$ALL_A" --machines-file "${WORK}/machines-boot.txt" --machine cloud-a100-80gb --push --branches --bootstrap 2>&1)"
check "--bootstrap exits 0" "0" "$?"
[[ -d "${BOOT_ROOT}/demo/.git" ]] && ok "--bootstrap initialized peer repo at ${BOOT_ROOT}/demo" || bad "--bootstrap did not create repo: $BOOT_OUT"
check "--bootstrap delivered feat/all-flag-check to new peer" \
    "$(git -C "$ALL_A" rev-parse feat/all-flag-check)" "$(git -C "${BOOT_ROOT}/demo" rev-parse feat/all-flag-check 2>/dev/null || echo MISSING)"

echo "== 25. incremental push skips identical refs (0 bytes transferred) =="
INC_OUT="$("$CLI" --machine-sync --repo "$ALL_A" --machines-file "${WORK}/machines-boot.txt" --machine cloud-a100-80gb --push 2>&1)"
check "repeat push exits 0" "0" "$?"
if printf '%s' "$INC_OUT" | grep -q '0 bytes transferred'; then
    ok "identical push skipped bundle transfer (0 bytes transferred)"
else
    bad "identical push did not short-circuit"; printf '%s\n' "$INC_OUT" | sed 's/^/    | /'
fi

echo "== 26. --machine-pick selects highest-capacity reachable peer =="
PICK_REG="${WORK}/machines-pick.txt"
cat > "$PICK_REG" <<EOF
box-18gb=self
small-16gb=$(dirname "$SYM_B")
cloud-h100-128gb=$(dirname "$SYM_B")
medium-64gb=$(dirname "$SYM_B")
EOF
PICKED="$("$CLI" --machine-pick --repo "$SYM_A" --machines-file "$PICK_REG" --min-ram 32 2>/dev/null)"
check "--machine-pick picks highest RAM >= 32 (cloud-h100-128gb)" "cloud-h100-128gb" "$PICKED"
PICK_KIND="$("$CLI" --machine-pick --repo "$SYM_A" --machines-file "$PICK_REG" --kind medium 2>/dev/null)"
check "--machine-pick filters by --kind" "medium-64gb" "$PICK_KIND"
PICK_JSON="$("$CLI" --machine-pick --repo "$SYM_A" --machines-file "$PICK_REG" --min-ram 32 --json 2>/dev/null)"
if printf '%s' "$PICK_JSON" | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["format"]=="ainish-coder/machine-pick/v1"; assert d["peer"]=="cloud-h100-128gb"; assert d["ram_gb"]==128' 2>/dev/null; then
    ok "--machine-pick --json parses with peer and ram_gb"
else
    bad "--machine-pick --json invalid: $PICK_JSON"
fi

echo "== 27. --machine-run syncs before, executes remotely, syncs results back, and propagates exit code =="
RUN_A="${WORK}/run-a/demo"
RUN_B="${WORK}/run-b/demo"
mkdir -p "$(dirname "$RUN_A")" "$(dirname "$RUN_B")"
git clone -q "$SRC" "$RUN_A"
git clone -q "$SRC" "$RUN_B"
printf 'box-18gb=self\nworker-64gb=%s\n' "$(dirname "$RUN_B")" > "${WORK}/machines-run.txt"
RUN_OUT="$("$CLI" --machine-run "$RUN_A" --machines-file "${WORK}/machines-run.txt" --min-ram 32 -- \
    "printf 'produced on worker\n' > worker-out.txt && git add worker-out.txt && git commit -qm 'worker result'" 2>&1)"
check "--machine-run exits 0 on remote success" "0" "$?"
check "remote commit synced back into local working tree" "produced on worker" "$(cat "$RUN_A/worker-out.txt" 2>/dev/null || echo MISSING)"
# Isolated --worktree execution must leave peer main clean while running cleanly.
WT_RUN_OUT="$("$CLI" --machine-run "$RUN_A" --machines-file "${WORK}/machines-run.txt" --machine worker-64gb --worktree -- \
    "test -f worker-out.txt && echo WT_OK" 2>&1)"
check "--machine-run --worktree exits 0" "0" "$?"
printf '%s' "$WT_RUN_OUT" | grep -q 'WT_OK' && ok "--machine-run --worktree saw synced file in isolated worktree" || bad "--machine-run --worktree output missing WT_OK"
# Fail-closed exit code propagation.
"$CLI" --machine-run "$RUN_A" --machines-file "${WORK}/machines-run.txt" --machine worker-64gb -- "exit 42" >/dev/null 2>&1
check "--machine-run propagates remote non-zero exit code (42)" "42" "$?"

echo "== 28. non-resurrection: watcher never resurrects deleted branches & --branches skips merged/squashed =="
NR_A="${WORK}/nr-a/demo"
NR_B="${WORK}/nr-b/demo"
mkdir -p "$(dirname "$NR_A")" "$(dirname "$NR_B")"
git clone -q "$SRC" "$NR_A"
git clone -q "$SRC" "$NR_B"
printf 'box-18gb=self\npeer-nr-64gb=%s\n' "$(dirname "$NR_B")" > "${WORK}/machines-nr.txt"
# Create merged, squashed, and unmerged branches on B and push main to A.
git -C "$NR_B" checkout -qb feat/nr-merged
printf 'nr merged\n' > "$NR_B/nr-m.txt"
git -C "$NR_B" add -A && git -C "$NR_B" commit -qm "feat: nr merged"
git -C "$NR_B" checkout -q main
git -C "$NR_B" merge -q --no-ff feat/nr-merged -m "Merge feat/nr-merged"

git -C "$NR_B" checkout -qb feat/nr-squashed
printf 'nr squashed\n' > "$NR_B/nr-s.txt"
git -C "$NR_B" add -A && git -C "$NR_B" commit -qm "feat: nr squashed"
git -C "$NR_B" checkout -q main
git -C "$NR_B" merge -q --squash feat/nr-squashed && git -C "$NR_B" commit -qm "feat: nr squashed (#10)"

git -C "$NR_B" checkout -qb feat/nr-live
printf 'nr live wip\n' > "$NR_B/nr-live.txt"
git -C "$NR_B" add -A && git -C "$NR_B" commit -qm "feat: nr live wip"
git -C "$NR_B" checkout -q main

# Sync B's main into A (without --branches, matching new watcher/hook behavior).
"$CLI" --machine-sync --repo "$NR_A" --machines-file "${WORK}/machines-nr.txt" --machine peer-nr-64gb --pull >/dev/null 2>&1
check "default watcher-mode pull does not create feat/nr-merged locally" "no" \
    "$(git -C "$NR_A" show-ref --verify --quiet refs/heads/feat/nr-merged && echo yes || echo no)"
check "default watcher-mode pull does not create feat/nr-live locally" "no" \
    "$(git -C "$NR_A" show-ref --verify --quiet refs/heads/feat/nr-live && echo yes || echo no)"

# Now explicit --pull --branches MUST skip both merged & squash-absorbed branches while creating unmerged feat/nr-live.
"$CLI" --machine-sync --repo "$NR_A" --machines-file "${WORK}/machines-nr.txt" --machine peer-nr-64gb --pull --branches >/dev/null 2>&1
check "explicit --pull --branches does NOT resurrect strictly-merged feat/nr-merged" "no" \
    "$(git -C "$NR_A" show-ref --verify --quiet refs/heads/feat/nr-merged && echo yes || echo no)"
check "explicit --pull --branches does NOT resurrect squash-merged feat/nr-squashed" "no" \
    "$(git -C "$NR_A" show-ref --verify --quiet refs/heads/feat/nr-squashed && echo yes || echo no)"
check "explicit --pull --branches DOES materialize unmerged feat/nr-live" "yes" \
    "$(git -C "$NR_A" show-ref --verify --quiet refs/heads/feat/nr-live && echo yes || echo no)"

# Deleting feat/nr-merged on B and pulling again prunes stale refs/remotes/peer-nr-64gb/feat/nr-merged on A.
git -C "$NR_B" branch -d feat/nr-merged >/dev/null 2>&1
"$CLI" --machine-sync --repo "$NR_A" --machines-file "${WORK}/machines-nr.txt" --machine peer-nr-64gb --pull >/dev/null 2>&1
check "pull prunes stale refs/remotes/<peer>/* deleted on peer" "no" \
    "$(git -C "$NR_A" show-ref --verify --quiet refs/remotes/peer-nr-64gb/feat/nr-merged && echo yes || echo no)"

echo
printf 'RESULT: %d passed, %d failed\n' "$PASS" "$FAIL"
(( FAIL == 0 )) || exit 1
