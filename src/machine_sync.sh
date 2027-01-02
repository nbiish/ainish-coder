#!/bin/bash
# machine_sync — federate a git repository across capacity-named machines.
#
# WHY THIS EXISTS
# ---------------
# The same repository is worked on several machines — by the operator and by agents. Git's own answer
# is a remote: commit, push, switch machine, pull. That is a round trip through a third party for
# work that never needed to leave the LAN, and it silently excludes the most valuable state on the
# machine: the uncommitted work. A dirty tree is where an agent's half-finished reasoning lives, and
# git has nowhere to put it, so it stays on one machine until someone remembers to commit.
#
# `--machine-sync` moves the repository directly to its peers over the SSH link that already exists,
# and treats uncommitted work as a first-class payload. Before bundling it snapshots the working tree
# into a commit on a per-machine ref, so a dirty tree here becomes a readable branch there.
#
# NOTHING ON THE PEER MOVES. No branch is updated, no working tree is touched, no checkout happens.
# What lands is refs and nothing else:
#
#   refs/remotes/<machine>/<branch>        every branch of the sender, as remote-tracking refs
#   refs/machine-sync/<machine>/<branch>   the sender's uncommitted work, as a snapshot commit
#   refs/machine-sync/<machine>/<branch>   (both directions use the same namespace)
#
# Ignored files never cross. A git bundle carries commits, not a directory tree, so build output,
# vector indexes, signing keys, and .env files stay where they were built. That is the whole reason
# this is a git operation and not `rsync`: a copy would move a Windows .exe onto a macOS host and a
# machine-local signing key into someone else's repository.
#
# MACHINE NAMES CARRY CAPACITY
# ----------------------------
# Peers are named `<kind>[-<accelerator>]-<ram>gb` (mac-18gb, windows-128gb, wsl-94gb,
# cloud-a100-80gb). The number is the RAM a job can actually be given, so a caller can select a peer
# by capacity instead of by remembering which host is big: `--min-ram 64`.

: "${AINISH_MACHINES_FILE:=${AINISH_SYNC_CONFIG:-$HOME/.config/ainish-coder/machines.txt}}"

_MS_NAMES=()
_MS_SPECS=()
_MS_AS=""
_MS_DIRECTION="both"
_MS_AUTO_COMMIT=false
_MS_SELF=""
_MS_JSON=false
_MS_FF_PEERS=true
_MS_BOOTSTRAP=false
_MS_FULL_BUNDLE=false
_MS_PEER_REF=""
_MS_PEER_BRANCH=""
_MS_QUIET=false
_MS_MAT_CREATED=""
_MS_MAT_DIVERGED=""
_MS_MAT_SAME=""
_MS_MAT_LOCAL_CREATED=""
_MS_MAT_LOCAL_DIVERGED=""
# Peers selected for the current run, published for helpers that need them without threading arrays
# through every call (`_ms_latest` asks each peer what it has).
_MS_PEER_SELECTED=()
_MS_PEER_SELECTED_SPECS=()
_MS_OVERRIDES=()

_MS_AUTOMATIONS="false"

# Output helpers. `--quiet` exists for the git-hook path, where a commit must not spew sync output
# into the terminal; errors still go to stderr because a silent failure is worse than a noisy one.
_ms_quiet() { [[ "$_MS_QUIET" == "true" || "$_MS_JSON" == "true" ]]; }
_ms_err()  { printf 'machine-sync: %s\n' "$*" >&2; }
_ms_ok()   { _ms_quiet || printf '  %b✓%b %s\n' "${GREEN:-}" "${RESET:-}" "$*"; }
_ms_skip() { _ms_quiet || printf '  %b·%b %s\n' "${YELLOW:-}" "${RESET:-}" "$*"; }
_ms_head() { _ms_quiet || printf '%b%s%b\n' "${BRIGHT_BLUE:-}" "$*" "${RESET:-}"; }
_ms_info() { _ms_quiet || printf '  %s\n' "$*"; }

# _ms_checkout_id <host> <path> — a stable identity for the checkout at host:path.
#
# Two registry entries can resolve to ONE working tree: a Windows checkout at `D:/Code/x` and its
# WSL view at `/mnt/d/Code/x` are the same files on the same NTFS volume. That is a legitimate way
# to work, but reporting it as two independent peers double-counts one machine and doubles the
# transfer. `git rev-parse --show-toplevel` is the identity that survives the path translation.
_ms_checkout_id() {
    local host="$1" path="$2"
    local top
    # `git -C` rather than `cd && git`: the peer's login shell may be POSIX sh or PowerShell,
    # and `&&` / `>/dev/null` are invalid PowerShell. This is the same constraint the snapshot
    # plumbing already documents at _ms_snap_cmd.
    top="$(_ms_remote "$host" "git -C '$path' rev-parse --show-toplevel" 2>/dev/null | tr -d '\r\n' || true)"
    [[ -n "$top" ]] || top="$path"
    # Normalize the two spellings of one NTFS path. A Windows peer reports `D:/Code/x` and its
    # WSL view reports `/mnt/d/Code/x`; comparing raw strings therefore never matches, and the
    # same checkout gets synced twice while being reported as two machines. Collapse both to
    # the drive-relative form so identity survives the translation between shells.
    case "$top" in
        /mnt/[a-z]/*)
            local drv rest
            drv="${top#/mnt/}"; drv="${drv%%/*}"
            rest="${top#/mnt/$drv}"
            printf '%s:%s\n' "$drv" "$rest"; return 0 ;;
        [A-Za-z]:/*)
            local d
            d="${top%%:*}"
            printf '%s:%s\n' "$(printf '%s' "$d" | tr 'A-Z' 'a-z')" "${top#*:}"; return 0 ;;
    esac
    printf '%s\n' "$top"
}

#
# Prints two lines: a commit delta for the branch being synced, and whether the peer's checkout# can fast-forward. A dry run that says only "would sync" is a connectivity check: it cannot tell
# an operator whether the peer will be USABLE afterward, which is the whole point of federating.
# Read-only; never mutates the peer.
_ms_peer_forecast() {
    local host="$1" path="$2" branch="$3"
    [[ -n "$branch" ]] || return 0

    local ahead behind dirty has_ref
    # `git -C` on the peer, POSIX shell only: the Windows peer reaches git through its own shell.
    #
    # Every one of these can legitimately fail: a peer that has never synced has no
    # `refs/remotes/<self>/<branch>`, and `git rev-list` rejects the range outright. The caller runs
    # under `set -e`, so an unguarded assignment aborted the whole dry run at exit 1 with no
    # explanation — the failure mode this branch first hit on the real repo. Ask whether the ref
    # exists first, and report "never synced" as the forecast instead of dying.
    has_ref="$(_ms_remote "$host" "git -C '$path' rev-parse -q --verify 'refs/remotes/$(_ms_self_name)/$branch'" 2>/dev/null | tr -d '\r\n' || true)"
    if [[ -z "$has_ref" ]]; then
        _ms_info "forecast: peer has no refs/remotes/$(_ms_self_name)/$branch yet — never synced from this machine"
        _ms_info "forecast: this run would deliver it; the peer can fast-forward only if its '$branch' is an ancestor"
    else
        ahead="$(_ms_remote "$host" "git -C '$path' rev-list --count 'refs/remotes/$(_ms_self_name)/$branch'..'$branch'" 2>/dev/null | tr -d '\r\n' || true)"
        behind="$(_ms_remote "$host" "git -C '$path' rev-list --count '$branch'..'refs/remotes/$(_ms_self_name)/$branch'" 2>/dev/null | tr -d '\r\n' || true)"
        [[ "$ahead" =~ ^[0-9]+$ ]] || ahead=0
        [[ "$behind" =~ ^[0-9]+$ ]] || behind=0

        _ms_info "forecast: $branch is $ahead ahead / $behind behind refs/remotes/$(_ms_self_name)/$branch on this peer"

        # A peer whose own commits are not in our history can never fast-forward onto us, however
        # clean its tree. Saying so is the difference between a forecast and a hope.
        if (( ahead > 0 )); then
            _ms_info "forecast: the peer holds $ahead commit(s) this machine lacks — fast-forward is impossible"
            _ms_info "forecast: that is a diverged lane; merge it by hand or preserve it as a branch"
        fi
    fi

    # The blocking condition is a non-clean tree. Name the paths, because "local changes" sends the
    # operator hunting and a single stray file is the usual cause.
    dirty="$(_ms_remote "$host" "git -C '$path' status --porcelain" 2>/dev/null | tr -d '\r' || true)"
    if [[ -z "$dirty" ]]; then
        _ms_info "forecast: peer tree is clean — the checkout would fast-forward"
    else
        local count
        count="$(printf '%s\n' "$dirty" | grep -c '[^[:space:]]' || true)"
        _ms_info "forecast: peer tree has $count uncommitted path(s) — the checkout would NOT advance"
        printf '%s\n' "$dirty" | head -5 | while IFS= read -r line; do
            [[ -n "$line" ]] && _ms_info "          $line"
        done
    fi
    return 0
}

# ── branch materialisation ──────────────────────────────────────────────────
#
# A delivered `refs/remotes/<machine>/<branch>` is not a branch you can work on: `git checkout` it and
# you get a detached HEAD, and `git branch` never lists it. So a machine that has "synced" is still not
# a machine you can sit down at. Materialisation turns those refs into real local branches.
#
# ADDITIVE, ALWAYS. A branch is created only when the name is absent. When it exists, the two tips are
# compared and the result is reported — `same`, `behind`, `ahead`, or `diverged` — and the local branch
# is never moved. Moving one would discard this machine's history to make a status report look tidy,
# which is the exact failure the whole tool exists to prevent: on this repo `main` exists independently
# on two machines with no common ancestor, so any force would delete a real line of work.
#
# The peer side uses plain `git branch` over ssh rather than the peer's `ainish-coder`, because a peer
# that has not been updated in weeks is precisely the peer most in need of having its branches created.

# Echo one line per branch of the named ref namespace on a host:
#   <branch>\t<sha>\t<committerdate-epoch>
#
# The prefix is removed with a literal replacement rather than `%(refname:lstrip=N)`: that option counts
# slash-separated components, so passing it a path (`refs/heads/`) strips nothing and every branch came
# back with an empty name — which made materialisation silently create nothing.
_ms_list_branches() { # host path refprefix
    local host="$1" path="$2" prefix="$3"
    local esc="${prefix//\//\\/}"
    local fmt="%(refname)%09%(objectname)%09%(committerdate:unix)"
    local out
    if [[ -z "$host" ]]; then
        out="$(git -C "$path" for-each-ref --format="$fmt" "$prefix" 2>/dev/null || true)"
    else
        # One bounded call, not one per branch: an unreachable peer must cost one timeout, not N.
        out="$(_ms_remote "$host" "git -C '$path' for-each-ref --format='$fmt' '$prefix'" 2>/dev/null | tr -d '\r' || true)"
    fi
    printf '%s\n' "$out" | while IFS=$'\t' read -r ref sha date; do
        [[ -n "$ref" ]] || continue
        printf '%s\t%s\t%s\n' "${ref#"$prefix"}" "$sha" "$date"
    done
}

# Classify an existing local branch against an incoming tip.
# Echoes: same | behind | ahead | diverged
_ms_branch_relation() { # repo local_sha incoming_sha
    local repo="$1" local_sha="$2" incoming="$3"
    [[ "$local_sha" == "$incoming" ]] && { printf 'same\n'; return 0; }
    if git -C "$repo" merge-base --is-ancestor "$local_sha" "$incoming" 2>/dev/null; then
        printf 'behind\n'; return 0
    fi
    if git -C "$repo" merge-base --is-ancestor "$incoming" "$local_sha" 2>/dev/null; then
        printf 'ahead\n'; return 0
    fi
    printf 'diverged\n'
}

# _ms_branch_absorbed_into_base <local_repo> <sha> [host] [path]
# Returns 0 when <sha> is already absorbed into the receiver's main/master branch via either:
#   Stage 1: strict ancestry (`git merge-base --is-ancestor <sha> <base>`)
#   Stage 2: exact offline squash-merge proof (`commit-tree` + `git cherry` returning only `- `)
# Fails closed (returns 1) on unmerged, diverged, or uncertain history so WIP is never skipped.
_ms_branch_absorbed_into_base() { # local_repo sha [host] [path]
    local repo="$1" sha="$2" host="${3:-}" path="${4:-$repo}"
    local base_ref="" base_sha="" cand
    if [[ -z "$host" ]]; then
        for cand in main origin/main master origin/master; do
            base_sha="$(git -C "$path" rev-parse -q --verify "$cand" 2>/dev/null || true)"
            [[ -n "$base_sha" ]] || continue
            base_ref="$cand"
            if git -C "$path" merge-base --is-ancestor "$sha" "$base_sha" >/dev/null 2>&1; then
                return 0
            fi
            local mb tree sq ch
            mb="$(git -C "$path" merge-base "$base_ref" "$sha" 2>/dev/null || true)"
            [[ -n "$mb" ]] || continue
            tree="$(git -C "$path" rev-parse -q --verify "${sha}^{tree}" 2>/dev/null || true)"
            [[ -n "$tree" ]] || continue
            sq="$(git -C "$path" commit-tree "$tree" -p "$mb" -m _ 2>/dev/null || true)"
            [[ -n "$sq" ]] || continue
            ch="$(git -C "$path" cherry "$base_ref" "$sq" 2>/dev/null || true)"
            if [[ -n "$ch" ]] && printf '%s\n' "$ch" | awk 'NF { if ($1 != "-") exit 1 }'; then
                return 0
            fi
        done
        return 1
    else
        # Check against every base ref on the peer over SSH (quote-safe, read-only).
        local res
        res="$(_ms_remote "$host" "
            for b in main origin/main master origin/master; do
                s=\$(git -C '${path}' rev-parse -q --verify \"\$b\" 2>/dev/null || true)
                [ -n \"\$s\" ] || continue
                if git -C '${path}' merge-base --is-ancestor '${sha}' \"\$s\" >/dev/null 2>&1; then
                    echo absorbed; exit 0
                fi
                mb=\$(git -C '${path}' merge-base \"\$b\" '${sha}' 2>/dev/null || true)
                [ -n \"\$mb\" ] || continue
                tr=\$(git -C '${path}' rev-parse -q --verify '${sha}^{tree}' 2>/dev/null || true)
                [ -n \"\$tr\" ] || continue
                sq=\$(git -C '${path}' commit-tree \"\$tr\" -p \"\$mb\" -m _ 2>/dev/null || true)
                [ -n \"\$sq\" ] || continue
                ch=\$(git -C '${path}' cherry \"\$b\" \"\$sq\" 2>/dev/null || true)
                [ -n \"\$ch\" ] || continue
                case \"\$ch\" in -' '*) echo absorbed; exit 0 ;; esac
            done
            exit 1
        " 2>/dev/null | tr -d '\r' || true)"
        [[ "$res" == "absorbed" ]]
        return $?
    fi
}

# _ms_prune_stale_peer_refs <repo> <peer> <bundle> — remove refs/remotes/<peer>/* absent from a full bundle.
_ms_prune_stale_peer_refs() { # repo peer bundle
    local repo="$1" peer="$2" bundle="$3"
    local bundle_heads="" line ref bname
    bundle_heads="$(git -C "$repo" bundle list-heads "$bundle" 2>/dev/null | awk '$2 ~ /^refs\/heads\// { sub(/^refs\/heads\//, "", $2); print $2 }')" || return 0
    while IFS= read -r ref; do
        [[ -n "$ref" ]] || continue
        bname="${ref#refs/remotes/${peer}/}"
        [[ -n "$bname" && "$bname" != "HEAD" ]] || continue
        if ! printf '%s\n' "$bundle_heads" | grep -qxF "$bname"; then
            git -C "$repo" update-ref -d "$ref" 2>/dev/null || true
        fi
    done < <(git -C "$repo" for-each-ref --format='%(refname)' "refs/remotes/${peer}/" 2>/dev/null || true)
    return 0
}

# _ms_materialize_branches <repo> <host> <path> <peer-name>
#
# Creates, on the host at <path>, a local branch for every unmerged branch this machine has that the host lacks.
# Never resurrects branches already absorbed into main/master or license-sync/* branches.
# Never moves or deletes anything. Sets _MS_MAT_CREATED / _MS_MAT_DIVERGED / _MS_MAT_SAME for the caller.
#
# Plain arrays, not `declare -A`: bash 3.2 on macOS has no associative arrays, and this script ships to
# macOS, Linux, and Windows. A feature that works only where bash is new is not portable tooling.
_ms_materialize_branches() { # repo host path peer
    local repo="$1" host="$2" path="$3" peer="$4"
    _MS_MAT_CREATED=""
    _MS_MAT_DIVERGED=""
    _MS_MAT_SAME=""

    # What this machine has, and what the far side already has, as parallel name/sha lists.
    local mine_names="" mine_shas=""
    local name sha _rest
    while IFS=$'\t' read -r name sha _rest; do
        [[ -n "$name" ]] || continue
        mine_names="${mine_names}${name}"$'\n'
        mine_shas="${mine_shas}${sha}"$'\n'
    done < <(_ms_list_branches "" "$repo" refs/heads/)

    local their_names="" their_shas=""
    while IFS=$'\t' read -r name sha _rest; do
        [[ -n "$name" ]] || continue
        their_names="${their_names}${name}"$'\n'
        their_shas="${their_shas}${sha}"$'\n'
    done < <(_ms_list_branches "$host" "$path" refs/heads/)

    local -a mine_arr=() mine_sha_arr=() their_arr=() their_sha_arr=()
    local line
    while IFS= read -r line; do [[ -n "$line" ]] && mine_arr+=("$line"); done <<< "$mine_names"
    while IFS= read -r line; do [[ -n "$line" ]] && mine_sha_arr+=("$line"); done <<< "$mine_shas"
    while IFS= read -r line; do [[ -n "$line" ]] && their_arr+=("$line"); done <<< "$their_names"
    while IFS= read -r line; do [[ -n "$line" ]] && their_sha_arr+=("$line"); done <<< "$their_shas"

    local i j their_sha rel
    for i in "${!mine_arr[@]}"; do
        name="${mine_arr[$i]}"; sha="${mine_sha_arr[$i]}"
        their_sha=""
        for j in "${!their_arr[@]}"; do
            [[ "${their_arr[$j]}" == "$name" ]] && { their_sha="${their_sha_arr[$j]}"; break; }
        done

        if [[ -z "$their_sha" ]]; then
            # Never resurrect already-merged/squash-absorbed or automated license-sync/* branches.
            if [[ "$name" != "main" && "$name" != "master" ]]; then
                if [[ "$name" == license-sync/* ]] || _ms_branch_absorbed_into_base "$repo" "$sha" "$host" "$path"; then
                    _ms_info "  branch $name: already absorbed on $peer — skipped (no resurrection)"
                    continue
                fi
            fi
            # Absent: create it at exactly our tip. `git branch` refuses an existing name, which is the
            # safety property we want — no force flag appears anywhere on this path.
            if [[ -z "$host" ]]; then
                git -C "$path" branch "$name" "$sha" >/dev/null 2>&1
            else
                _ms_remote "$host" "git -C '$path' branch '$name' '$sha'" >/dev/null 2>&1
            fi
            if _ms_ref_exists "$host" "$path" "refs/heads/$name"; then
                _MS_MAT_CREATED="${_MS_MAT_CREATED}${name}"$'\n'
                _ms_info "  branch $name: created on $peer at ${sha:0:8}"
            else
                _ms_err "$peer — could not create branch '$name'"
            fi
            continue
        fi

        if [[ "$their_sha" == "$sha" ]]; then
            _MS_MAT_SAME="${_MS_MAT_SAME}${name}"$'\n'
            continue
        fi

        # Present but different. Report the relationship; this is the case that must never be forced.
        rel="$(_ms_branch_relation "$repo" "$their_sha" "$sha")"
        case "$rel" in
            behind)
                # The peer's tip is an ancestor of ours, so advancing it cannot lose its work. Done with
                # an explicit `branch -f` onto our tip, and only ever in this direction. If the branch is
                # checked out in a worktree on the peer, `branch -f` refuses cleanly — never crash set -e.
                local _ff_ok=false
                if [[ -z "$host" ]]; then
                    git -C "$path" branch -f "$name" "$sha" >/dev/null 2>&1 && _ff_ok=true
                else
                    _ms_remote "$host" "git -C '$path' branch -f '$name' '$sha'" >/dev/null 2>&1 && _ff_ok=true
                fi
                if [[ "$_ff_ok" == "true" ]]; then
                    _MS_MAT_CREATED="${_MS_MAT_CREATED}${name}"$'\n'
                    _ms_info "  branch $name: advanced on $peer ${their_sha:0:8} -> ${sha:0:8} (fast-forward)"
                else
                    _ms_skip "branch $name: behind on $peer (${their_sha:0:8} -> ${sha:0:8}) but checked out in a worktree — left alone"
                fi
                ;;
            ahead)
                # The peer has commits we lack: leave it, our ref catches up on the next pull.
                _MS_MAT_SAME="${_MS_MAT_SAME}${name}"$'\n'
                _ms_info "  branch $name: $peer is ahead (${their_sha:0:8}), left alone"
                ;;
            *)
                _MS_MAT_DIVERGED="${_MS_MAT_DIVERGED}${name} ${their_sha:0:8} ${sha:0:8}"$'\n'
                _ms_skip "branch $name: DIVERGED — $peer has ${their_sha:0:8}, this machine has ${sha:0:8}; not touched"
                ;;
        esac
    done
    return 0
}

# _ms_materialize_local_branches <repo> <peer>
#
# Symmetric counterpart to `_ms_materialize_branches`: after pulling `refs/remotes/<peer>/*`,
# turns peer branches into real local branches on THIS machine. Additive and safe:
#   - absent locally -> created at the peer's tip
#   - behind locally -> fast-forwarded if not checked out in any worktree (checked-out branch is
#                       handled separately by `_ms_fast_forward_local`, only when tree is clean)
#   - ahead locally  -> left alone
#   - diverged       -> reported with both tips and never moved
_ms_materialize_local_branches() { # repo peer
    local repo="$1" peer="$2"
    _MS_MAT_LOCAL_CREATED=""
    _MS_MAT_LOCAL_DIVERGED=""

    local cur_branch
    cur_branch="$(git -C "$repo" rev-parse --abbrev-ref HEAD 2>/dev/null || true)"

    local -a peer_arr=() peer_sha_arr=() local_arr=() local_sha_arr=()
    local name sha _rest
    while IFS=$'\t' read -r name sha _rest; do
        [[ -n "$name" && "$name" != "HEAD" ]] || continue
        peer_arr+=("$name"); peer_sha_arr+=("$sha")
    done < <(_ms_list_branches "" "$repo" "refs/remotes/${peer}/")

    while IFS=$'\t' read -r name sha _rest; do
        [[ -n "$name" ]] || continue
        local_arr+=("$name"); local_sha_arr+=("$sha")
    done < <(_ms_list_branches "" "$repo" "refs/heads/")

    local i j local_sha rel
    for i in "${!peer_arr[@]}"; do
        name="${peer_arr[$i]}"; sha="${peer_sha_arr[$i]}"
        local_sha=""
        for j in "${!local_arr[@]}"; do
            [[ "${local_arr[$j]}" == "$name" ]] && { local_sha="${local_sha_arr[$j]}"; break; }
        done

        if [[ -z "$local_sha" ]]; then
            # Never resurrect branches already absorbed into main/master or automated license-sync/* branches.
            if [[ "$name" != "main" && "$name" != "master" ]]; then
                if [[ "$name" == license-sync/* ]] || _ms_branch_absorbed_into_base "$repo" "$sha" "" "$repo"; then
                    _ms_info "  branch $name: already absorbed locally — skipped (no resurrection)"
                    continue
                fi
            fi
            if git -C "$repo" branch "$name" "$sha" >/dev/null 2>&1; then
                _MS_MAT_LOCAL_CREATED="${_MS_MAT_LOCAL_CREATED}${name}"$'\n'
                _ms_info "  branch $name: created locally from $peer at ${sha:0:8}"
            else
                _ms_err "local — could not create branch '$name' from $peer"
            fi
            continue
        fi

        [[ "$local_sha" == "$sha" ]] && continue

        rel="$(_ms_branch_relation "$repo" "$local_sha" "$sha")"
        case "$rel" in
            behind)
                if [[ "$name" == "$cur_branch" ]]; then
                    # Checked-out branch is moved only by _ms_fast_forward_local when tree is clean.
                    continue
                fi
                # `git branch -f` refuses to move a branch checked out in any linked worktree,
                # preserving active agent worktrees automatically.
                if git -C "$repo" branch -f "$name" "$sha" >/dev/null 2>&1; then
                    _MS_MAT_LOCAL_CREATED="${_MS_MAT_LOCAL_CREATED}${name}"$'\n'
                    _ms_info "  branch $name: fast-forwarded locally ${local_sha:0:8} -> ${sha:0:8} (from $peer)"
                else
                    _ms_skip "branch $name: behind $peer (${local_sha:0:8} -> ${sha:0:8}) but checked out in a worktree — left alone"
                fi
                ;;
            ahead)
                _ms_info "  branch $name: local is ahead (${local_sha:0:8}), left alone"
                ;;
            *)
                _MS_MAT_LOCAL_DIVERGED="${_MS_MAT_LOCAL_DIVERGED}${name} ${local_sha:0:8} ${sha:0:8}"$'\n'
                _ms_skip "branch $name: DIVERGED — local has ${local_sha:0:8}, $peer has ${sha:0:8}; not touched"
                ;;
        esac
    done
    return 0
}

# _ms_fast_forward_local <repo> <peer> <branch>
#
# Symmetric counterpart to `_ms_fast_forward_peer`: when pulling, fast-forward our own checked-out
# branch onto `refs/remotes/<peer>/<branch>` ONLY if our working tree is completely clean and the
# peer's tip is a strict descendant. Dirty or diverged local checkouts are never touched.
_ms_fast_forward_local() { # repo peer branch
    local repo="$1" peer="$2" branch="$3"
    [[ -n "$branch" && "$branch" != "HEAD" && "$branch" != detached* ]] || return 0

    local local_sha peer_sha dirty
    peer_sha="$(git -C "$repo" rev-parse -q --verify "refs/remotes/${peer}/${branch}" 2>/dev/null || true)"
    [[ -n "$peer_sha" ]] || return 0
    local_sha="$(git -C "$repo" rev-parse -q --verify HEAD 2>/dev/null || true)"
    [[ -n "$local_sha" && "$local_sha" != "$peer_sha" ]] || return 0

    # Only advance if peer is strictly ahead of local (local is an ancestor of peer).
    if ! git -C "$repo" merge-base --is-ancestor "$local_sha" "$peer_sha" 2>/dev/null; then
        if ! git -C "$repo" merge-base --is-ancestor "$peer_sha" "$local_sha" 2>/dev/null; then
            _ms_skip "local '${branch}' diverged from ${peer} — ref received, local checkout untouched"
        fi
        return 0
    fi

    dirty="$(git -C "$repo" status --porcelain 2>/dev/null || true)"
    if [[ -n "$dirty" ]]; then
        _ms_skip "local '${branch}' has uncommitted changes — ref received from ${peer}, checkout untouched"
        return 0
    fi

    if git -C "$repo" merge --ff-only "refs/remotes/${peer}/${branch}" >/dev/null 2>&1; then
        _ms_ok "local '${branch}' fast-forwarded from ${peer} (${local_sha:0:8} -> ${peer_sha:0:8})"
    else
        _ms_skip "local '${branch}' could not fast-forward from ${peer} — ref received, checkout untouched"
    fi
    return 0
}

# _ms_worktree_entries <repo>
#
# Emit "<path>\t<branch>" for every active, existing linked worktree of <repo> (excluding <repo>
# itself and bare/prunable entries) so uncommitted work in parallel agent worktrees gets snapshotted.
_ms_worktree_entries() { # repo
    local repo="$1" main_real line wt="" br="" prunable=false wt_real
    main_real="$( (cd -P "$repo" 2>/dev/null && pwd) || printf '%s' "$repo" )"
    while IFS= read -r line || [[ -n "$line" ]]; do
        case "$line" in
            "worktree "*)
                wt="${line#worktree }"
                br=""; prunable=false
                ;;
            "branch refs/heads/"*)
                br="${line#branch refs/heads/}"
                ;;
            "detached")
                br="detached"
                ;;
            "prunable"*)
                prunable=true
                ;;
            "")
                if [[ -n "$wt" && "$prunable" != "true" && -d "$wt" ]]; then
                    wt_real="$( (cd -P "$wt" 2>/dev/null && pwd) || printf '%s' "$wt" )"
                    if [[ "$wt_real" != "$main_real" ]]; then
                        if [[ -z "$br" || "$br" == "detached" ]]; then
                            br="detached-$(git -C "$wt_real" rev-parse --short HEAD 2>/dev/null || echo wt)"
                        fi
                        printf '%s\t%s\n' "$wt_real" "$br"
                    fi
                fi
                wt=""; br=""; prunable=false
                ;;
        esac
    done < <(git -C "$repo" worktree list --porcelain 2>/dev/null; printf '\n')
}

_ms_ref_exists() { # host path ref
    local host="$1" path="$2" ref="$3"
    if [[ -z "$host" ]]; then
        git -C "$path" rev-parse -q --verify "$ref" >/dev/null 2>&1
    else
        _ms_remote "$host" "git -C '$path' rev-parse -q --verify '$ref'" >/dev/null 2>&1
    fi
}

# ── latest ──────────────────────────────────────────────────────────────────
#
# "Which copy is the latest?" is the question that decides where to sit down, and it cannot be answered
# from cached refs — those are stale by definition. This asks every peer, in one bounded call each, and
# reports per branch which machine holds the newest commit. Read-only: nothing is fetched or moved.

# _ms_latest <repo>
#
# Reports, per branch, which machine holds the newest commit. Parallel arrays rather than `declare -A`
# for the same reason as materialisation: bash 3.2 on macOS has no associative arrays and this script
# ships to macOS, Linux, and Windows.
_ms_latest() { # repo
    local repo="$1"
    local _self_name="$_MS_SELF" repo_name
    repo_name="$(basename "$repo")"
    local -a peer_names=(${_MS_PEER_SELECTED[@]+"${_MS_PEER_SELECTED[@]}"})
    local -a peer_specs=(${_MS_PEER_SELECTED_SPECS[@]+"${_MS_PEER_SELECTED_SPECS[@]}"})

    # Per branch: name, newest sha, newest committerdate, and who holds it. Indexed by position in
    # `order`; `_ms_latest_idx` finds the slot for a branch name.
    local -a order=() best_sha=() best_date=() holders=()

    local name sha date
    while IFS=$'\t' read -r name sha date; do
        [[ -n "$name" ]] || continue
        order+=("$name"); best_sha+=("$sha"); best_date+=("$date"); holders+=("$_self_name")
    done < <(_ms_list_branches "" "$repo" refs/heads/)

    local k peer spec host path pname psha pdate idx
    for k in "${!peer_names[@]}"; do
        peer="${peer_names[$k]}"; spec="${peer_specs[$k]}"
        _ms_parse_spec "$spec" || continue
        host="$_P_HOST"
        path="$(_ms_override_for "$peer")"
        [[ -n "$path" ]] || path="$(_ms_linked_path "$repo" "$peer")"
        [[ -n "$path" ]] || path="${_P_ROOT%/}/${repo_name}"
        local _probe_rc=0
        _ms_probe_peer "$host" "$path" || _probe_rc=$?
        if (( _probe_rc != 0 )); then
            if (( _probe_rc == 2 )); then
                _ms_skip "$peer — SSH reachable, no git repo at $path (fix: ainish-coder --machine-link . --peer $peer --peer-path <remote-path>)"
            else
                _ms_skip "$peer — SSH unreachable, latest unknown there"
            fi
            continue
        fi
        while IFS=$'\t' read -r pname psha pdate; do
            [[ -n "$pname" && -n "$pdate" ]] || continue
            idx="$(_ms_latest_idx "$pname" ${order[@]+"${order[@]}"})"
            if [[ -z "$idx" ]]; then
                order+=("$pname"); best_sha+=("$psha"); best_date+=("$pdate"); holders+=("$peer")
                continue
            fi
            if (( pdate > ${best_date[$idx]:-0} )); then
                best_sha[$idx]="$psha"; best_date[$idx]="$pdate"; holders[$idx]="$peer"
            elif (( pdate == ${best_date[$idx]:-0} )) && [[ "${best_sha[$idx]}" != "$psha" ]]; then
                # Same second, different commit: neither is newer, so name both instead of picking.
                holders[$idx]="${holders[$idx]}~$peer"
            elif (( pdate == ${best_date[$idx]:-0} )); then
                holders[$idx]="${holders[$idx]}+$peer"
            fi
        done < <(_ms_list_branches "$host" "$path" refs/heads/)
    done

    if [[ "$_MS_JSON" == "true" ]]; then
        local first=true n
        printf '{"format":"ainish-coder/machine-latest/v1","self":"%s","branches":[' "$_self_name"
        for n in "${!order[@]}"; do
            [[ "$first" == "true" ]] || printf ','
            first=false
            printf '{"branch":"%s","newest_sha":"%s","committerdate":%s,"newest_machine":"%s"}' \
                "${order[$n]}" "${best_sha[$n]}" "${best_date[$n]:-0}" "${holders[$n]}"
        done
        printf ']}\n'
        return 0
    fi

    _ms_head "latest — $repo_name"
    printf '  %-42s %-10s %-18s %s\n' "BRANCH" "NEWEST" "WHEN (UTC)" "NEWEST ON"
    local n when h mark
    for n in "${!order[@]}"; do
        when="$(_ms_fmt_utc "${best_date[$n]:-0}")"
        h="${holders[$n]}"; mark=""
        case "$h" in
            *"+"*) mark=" (+same tip elsewhere)"; h="${h%%+*}" ;;
            *"~"*) mark=" (TIE: ${h%%~*} and ${h##*~} differ at the same second)"; h="${h%%~*}" ;;
        esac
        printf '  %-42s %-10s %-18s %s%s\n' "${order[$n]}" "${best_sha[$n]:0:8}" "$when" "$h" "$mark"
    done
    return 0
}

# Cross-platform epoch seconds -> YYYY-MM-DDTHH:MM UTC (GNU `date -d @` for Windows/Linux, BSD `date -r` for macOS).
_ms_fmt_utc() {
    local ts="${1:-0}" out=""
    out="$(date -u -d "@${ts}" +%Y-%m-%dT%H:%M 2>/dev/null)" && [[ -n "$out" ]] && { printf '%s\n' "$out"; return 0; }
    out="$(date -r "$ts" -u +%Y-%m-%dT%H:%M 2>/dev/null)" && [[ -n "$out" ]] && { printf '%s\n' "$out"; return 0; }
    printf '%s\n' "$ts"
}

# Echo the index of <needle> in the remaining args, or nothing.
_ms_latest_idx() {
    local needle="$1"; shift
    local i=0 x
    for x in "$@"; do
        [[ "$x" == "$needle" ]] && { printf '%s\n' "$i"; return 0; }
        i=$((i + 1))
    done
    return 0
}

_ms_usage() {
    cat <<'EOF'
ainish-coder --machine-sync — federate this repository with its peer machines

USAGE:
    ainish-coder --machine-sync [DIR] [OPTIONS]
    ainish-coder --machine-sync --all [OPTIONS]

OPTIONS:
    --machine NAME         Sync with NAME only (repeatable). Default: every peer in the registry.
    --min-ram GB           Only peers whose capacity name is at least GB (mac-18gb -> 18).
    --kind KIND            Only peers of this kind (mac | windows | wsl | cloud | linux).
    --as NAME              This machine's name in the registry (default: the line marked `self`).
    --peer-path NAME=PATH  Override where NAME keeps this repository. Precedence: this flag, then a
                           path recorded by --machine-link, then <peer code root>/<repo name>.
    --all                  Run every repository linked on this machine (see --machine-link).
    --linked-only          Sync only with peers this repository is linked to. The git hook uses it.
    --branches             Materialise branches symmetrically as real LOCAL branches on both sides
                           (push materialises our branches on the peer; pull materialises peer
                           branches here). Additive: missing branches are created, behind non-HEAD
                           branches fast-forward, diverged branches are reported and never moved.
    --latest               Read-only report: per branch, the newest commit and which machine holds it.
                           Asks every peer directly (bounded), because cached refs are stale by
                           definition — this is the "what is newest to work from" answer.
    --doctor               Check peer SSH reachability, linked repos, PQC federation keys, and context engine
                           profiles, pi wiring, and loopback local-router health (supports --json).
    --bootstrap            When a peer is SSH-reachable but has no repository yet at the target path,
                           clone/initialize it from our bundle over SSH (ideal for fresh cloud hosts).
    --full-bundle          Disable incremental bundle delta optimization and send a full git bundle.
    --quiet                No output on stdout; errors still go to stderr. For hooks and scripts.
    --push                 Send only: our branches and uncommitted work to the peers.
    --pull                 Receive only: peer branches and their uncommitted work to here.
    --both                 Send and receive (default).
    --status               Report what is already known here. No network, no transfer.
    --auto-commit          Commit any working-tree edits on this machine before sending, so an
                           edit made here is a normal commit the peer fast-forwards onto. The
                           snapshot ref is still taken. This is the fire-and-forget path.
    --include-automations  Publish this machine's automation census (class tokens only) into
                           the CoD ledger so peers can see what runs and when. OFF BY DEFAULT:
                           it is the one part of federation that describes the machine rather
                           than the repository, and a sealed envelope cannot be recalled. The
                           census is enum-only -- no labels, paths, argv, ports or job names.
    --no-include-automations
                           Re-assert the default (no automation census).
    --no-ff-peers          Leave the peer's checkout where it is. ON BY DEFAULT a peer that has the
                           same branch checked out and a clean tree is fast-forwarded, so the next
                           command run there sees the new commits. Use this to opt out per run.
    --ff-peers             Re-assert the default (fast-forward a clean peer on the same branch).
                           The peer's branch is only ever moved when it is on the SAME branch and
                           its tree is clean; anything else is reported and left alone.
    --dry-run              Print the plan and exit without moving anything.
    --json                 Machine-readable summary on stdout.
    --machines-file PATH   Registry to read (default: ~/.config/ainish-coder/machines.txt).
    -h, --help             This text.

WHAT CROSSES:
    refs/remotes/<machine>/*      every branch the other machine has
    refs/machine-sync/<machine>/* its uncommitted work, snapshotted as a commit
    refs/tags/*                   tags
    .agents/federation/{date}.md  gitignored, agent-read-only CoD ledgers inside PQC envelopes
                                  (ML-KEM-768 + ML-DSA-65 + AES-256-GCM; no plaintext downgrade)

WHAT NEVER CROSSES:
    other ignored files (build output, .exe, .env, vector indexes, signing keys) — not in git
    the peers' branch heads, HEAD, working tree, or index — nothing on the peer moves

EXIT: 0 every peer synced · 1 a peer failed (the others still ran)
EOF
}

# ── identity ─────────────────────────────────────────────────────────────────

_ms_kind() {
    case "$(uname -s 2>/dev/null)" in
        Darwin)                printf 'mac\n' ;;
        Linux)                 if grep -qi microsoft /proc/version 2>/dev/null; then printf 'wsl\n'; else printf 'linux\n'; fi ;;
        MINGW*|MSYS*|CYGWIN*)  printf 'windows\n' ;;
        *)                     printf 'unknown\n' ;;
    esac
}

_ms_ram_gb() {
    if [[ "$(_ms_kind)" == "mac" ]]; then
        sysctl -n hw.memsize 2>/dev/null | awk '{printf "%.0f", $1/1073741824}'
    else
        awk '/^MemTotal:/{printf "%.0f", $2/1048576}' /proc/meminfo 2>/dev/null
    fi
}

# Capacity number out of a machine name; empty when the name carries none.
_ms_name_ram() {
    local n="$1"
    if [[ "$n" =~ -([0-9]+)gb$ ]]; then printf '%s\n' "${BASH_REMATCH[1]}"; fi
}

# ── registry ─────────────────────────────────────────────────────────────────

_ms_load_registry() {
    local file="$1" line name spec
    _MS_NAMES=()
    _MS_SPECS=()
    [[ -f "$file" ]] || return 1
    while IFS= read -r line || [[ -n "$line" ]]; do
        line="${line%%#*}"
        line="$(printf '%s' "$line" | tr -d '\r' | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
        [[ -z "$line" ]] && continue
        [[ "$line" == *=* ]] || continue
        name="$(printf '%s' "${line%%=*}" | tr -d '[:space:]')"
        spec="$(printf '%s' "${line#*=}" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
        [[ -z "$name" || -z "$spec" ]] && continue
        _MS_NAMES+=("$name")
        _MS_SPECS+=("$spec")
    done < "$file"
    (( ${#_MS_NAMES[@]} > 0 ))
}

# Parse a transport spec into _P_LOCAL / _P_HOST / _P_ROOT.
#   self            -> this machine, no root recorded
#   /abs/root       -> another checkout on this machine
#   host:/abs/root  -> SSH peer, POSIX root
#   host:D:/root    -> SSH peer, Windows root
_ms_parse_spec() {
    local spec="$1"
    _P_LOCAL=false
    _P_HOST=""
    _P_ROOT=""
    case "$spec" in
        self) _P_LOCAL=true; return 0 ;;
    esac
    if [[ "$spec" == /* || "$spec" == "~"* ]]; then
        _P_LOCAL=true
        _P_ROOT="$spec"
        return 0
    fi
    if [[ "$spec" =~ ^([^/:]+):(.+)$ ]]; then
        local h="${BASH_REMATCH[1]}" r="${BASH_REMATCH[2]}"
        if [[ "$r" == /* || "$r" == "~"* || "$r" =~ ^[A-Za-z]: ]]; then
            _P_LOCAL=false
            _P_HOST="$h"
            _P_ROOT="$r"
            return 0
        fi
    fi
    _ms_err "cannot parse machine spec: $spec"
    return 1
}

_ms_self_name() {
    local i
    if [[ -n "${_MS_AS:-}" ]]; then printf '%s\n' "$_MS_AS"; return 0; fi
    for i in "${!_MS_NAMES[@]}"; do
        if [[ "${_MS_SPECS[$i]}" == "self" ]]; then printf '%s\n' "${_MS_NAMES[$i]}"; return 0; fi
    done
    printf '%s-%sgb\n' "$(_ms_kind)" "$(_ms_ram_gb)"
}

# ── git plumbing ─────────────────────────────────────────────────────────────

# Snapshot the working tree (tracked + untracked-not-ignored) into a commit without touching HEAD,
# the index, or the working tree. Echoes the commit. Returns 3 when there is nothing uncommitted.
_ms_wip_snapshot() {
    local repo="$1" branch="$2" ref="$3" idx tree head commit un em
    idx="$(mktemp "${TMPDIR:-/tmp}/ainish-ms-idx.XXXXXX" 2>/dev/null)" || return 1
    # Seed from the real index instead of starting empty. A fresh index re-derives every file's mode
    # from the filesystem, and on Windows (core.fileMode=false, no POSIX bits on NTFS) that turns a
    # clean tree into 50+ phantom "modified" entries with zero line changes. Copying the index keeps
    # the recorded modes and still captures staged edits.
    local real_idx
    real_idx="$(git -C "$repo" rev-parse --path-format=absolute --git-path index 2>/dev/null || echo "${repo}/.git/index")"
    if [[ -f "$real_idx" ]]; then
        cp -f "$real_idx" "$idx" 2>/dev/null || rm -f "$idx"
    else
        rm -f "$idx"
    fi
    if ! GIT_INDEX_FILE="$idx" git -C "$repo" add -A >/dev/null 2>&1; then
        rm -f "$idx"
        return 1
    fi
    tree="$(GIT_INDEX_FILE="$idx" git -C "$repo" write-tree 2>/dev/null)" || { rm -f "$idx"; return 1; }
    rm -f "$idx"
    [[ -n "$tree" ]] || return 1

    head="$(git -C "$repo" rev-parse -q --verify HEAD 2>/dev/null || true)"
    if [[ -n "$head" ]]; then
        local head_tree
        head_tree="$(git -C "$repo" rev-parse -q --verify "${head}^{tree}" 2>/dev/null || true)"
        [[ "$head_tree" == "$tree" ]] && return 3
    fi

    un="$(git -C "$repo" config user.name 2>/dev/null || true)"
    em="$(git -C "$repo" config user.email 2>/dev/null || true)"
    un="${un:-ainish-machine-sync}"
    em="${em:-machine-sync@ainish.local}"

    local -a parents=()
    [[ -n "$head" ]] && parents=(-p "$head")
    commit="$(git -C "$repo" -c user.name="$un" -c user.email="$em" \
        commit-tree "$tree" "${parents[@]}" \
        -m "wip(${_MS_SELF:-unknown}): uncommitted work on ${branch} at $(date -u +%Y-%m-%dT%H:%M:%SZ)")" || return 1
    git -C "$repo" update-ref "$ref" "$commit" || return 1
    printf '%s\n' "$commit"
}

# Create a self-contained bundle of branches, tags, and machine-sync snapshots.
# Returns 3 when there is nothing to send yet.
_ms_bundle_create() {
    local repo="$1" out="$2" any
    any="$(git -C "$repo" for-each-ref --count=1 --format='%(refname)' refs/heads 'refs/machine-sync/*' 2>/dev/null || true)"
    if [[ -z "$any" ]] && ! git -C "$repo" rev-parse -q --verify HEAD >/dev/null 2>&1; then
        return 3
    fi
    git -C "$repo" bundle create "$out" --branches --tags '--glob=refs/machine-sync/*' >/dev/null 2>&1
}

_ms_fetch_refspecs() { # machine
    printf '%s\n' \
        "+refs/heads/*:refs/remotes/$1/*" \
        "+refs/machine-sync/*:refs/machine-sync/*" \
        "+refs/tags/*:refs/tags/*"
}

# _ms_remote <host> <command> — run a command on a peer, or here when the peer is local.
#
# An empty host means the peer is another checkout on this machine (a registry line like
# `/abs/root`). Passing that to ssh runs `ssh "" …`, which fails with "Could not resolve
# hostname" and — under the caller's `set -e` — kills the whole run at exit 255. Every local-peer
# sync died there. Running it through a shell instead keeps one code path for both transports and
# matches what the peer would see over ssh: a POSIX shell.
_ms_remote() { # host command
    local host="$1" cmd="$2"
    if [[ -z "$host" ]]; then
        bash -c "$cmd"
    else
        ssh -o BatchMode=yes -o ConnectTimeout=10 "$host" "$cmd"
    fi
}

_ms_rm_cmd() { # path -> a remote-shell command that deletes it
    local p="$1"
    if [[ "$p" =~ ^[A-Za-z]: ]]; then
        printf "Remove-Item -LiteralPath '%s' -Force -ErrorAction SilentlyContinue\n" "$p"
    else
        printf "rm -f '%s'\n" "$p"
    fi
}

# Fast-forward the peer's own checkout onto the ref we just delivered.
#
# Opt-in, and only when the peer is demonstrably willing: its tree must be clean and the branch it has
# checked out must be the branch we pushed. This is the "both machines' main move together" case the
# operator asks for; the default stays hands-off because a peer's branch is not ours to move.
_ms_fast_forward_peer() { # host path branch
    local host="$1" path="$2" branch="$3"
    local dirty peer_branch out rc=1

    if [[ -z "$host" ]]; then
        peer_branch="$(git -C "$path" rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
        dirty="$(git -C "$path" status --porcelain 2>/dev/null || true)"
    else
        peer_branch="$(_ms_remote "$host" "git -C '${path}' rev-parse --abbrev-ref HEAD" 2>/dev/null | tr -d '\r' || true)"
        dirty="$(_ms_remote "$host" "git -C '${path}' status --porcelain" 2>/dev/null | tr -d '\r' || true)"
    fi
    if [[ "$peer_branch" != "$branch" ]]; then
        _ms_skip "peer has '${peer_branch}' checked out, not '${branch}' — ref delivered, checkout untouched"
        return 0
    fi
    if [[ -n "$dirty" ]]; then
        _ms_skip "peer's '${branch}' has local changes — ref delivered, checkout untouched"
        if [[ "$_MS_QUIET" == "true" ]]; then
            printf 'machine-sync: peer %s has local changes on %s — ref delivered, checkout untouched\n' "$path" "$branch" >&2
        fi
        return 0
    fi

    if [[ -z "$host" ]]; then
        git -C "$path" merge --ff-only "refs/remotes/${_MS_SELF}/${branch}" >/dev/null 2>&1 && rc=0
    else
        out="$(_ms_remote "$host" "git -C '${path}' merge --ff-only 'refs/remotes/${_MS_SELF}/${branch}'" 2>&1)" && rc=0
    fi
    if (( rc == 0 )); then
        _ms_ok "peer's '${branch}' fast-forwarded"
    else
        _ms_skip "peer could not fast-forward '${branch}' (diverged) — ref delivered, checkout untouched"
    fi
    return 0
}

# Where to stage the transfer bundle on the peer. Deliberately OUTSIDE the repository: fetching a
# bundle that lives inside the receiving `.git` on a virtualised mount (WSL's /mnt/d, drvfs) leaves
# refs/heads/main unadvanced while reporting success, and only `main` — verified repeatedly. A path
# in the peer's own temp directory behaves every time.
_ms_peer_tmp() { # host path -> directory on the peer for transfer files
    local host="$1" path="$2" tmp
    if [[ -z "$host" ]]; then
        printf '%s\n' "${TMPDIR:-/tmp}"
        return 0
    fi
    if [[ "$path" =~ ^[A-Za-z]: ]]; then
        tmp="$(_ms_remote "$host" 'Write-Output $env:TEMP' 2>/dev/null | tr -d '\r' | tail -1)"
        tmp="${tmp//\\//}"
    else
        tmp="$(_ms_remote "$host" 'printf %s "${TMPDIR:-/tmp}"' 2>/dev/null | tr -d '\r' | tail -1)"
    fi
    [[ -n "$tmp" ]] || tmp="."
    printf '%s\n' "${tmp%/}"
}

_ms_peer_reachable() { # host path
    local host="$1" path="$2"
    if [[ -z "$host" ]]; then
        [[ -d "${path}/.git" ]]
        return
    fi
    _ms_remote "$host" "git -C '${path}' rev-parse --git-dir" >/dev/null 2>&1
}

# Distinguishes SSH transport failure (1) from a missing git repo at the resolved peer path (2).
_ms_probe_peer() { # host path -> 0 ok, 1 ssh unreachable, 2 ssh ok but no git repo at path
    local host="$1" path="$2"
    if [[ -z "$host" ]]; then
        [[ -d "${path}/.git" ]] && return 0 || return 2
    fi
    local out=""
    if [[ "$path" =~ ^[A-Za-z]: ]]; then
        out="$(_ms_remote "$host" "if (git -C '${path}' rev-parse --git-dir 2>\$null) { Write-Output 'OK' } else { Write-Output 'NO_REPO' }" 2>/dev/null | tr -d '\r')" || true
    else
        out="$(_ms_remote "$host" "if git -C '${path}' rev-parse --git-dir >/dev/null 2>&1; then printf 'OK\n'; else printf 'NO_REPO\n'; fi" 2>/dev/null)" || true
    fi
    case "$out" in
        *OK*)      return 0 ;;
        *NO_REPO*) return 2 ;;
        *)         return 1 ;;
    esac
}

_ms_resolve_hermes_home() {
    if [[ -n "${HERMES_HOME:-}" ]]; then
        printf '%s\n' "${HERMES_HOME//\\//}"
        return 0
    fi
    if [[ "$(_ms_kind)" == "windows" ]]; then
        local lad="${LOCALAPPDATA:-$HOME/AppData/Local}"
        printf '%s/hermes\n' "${lad//\\//}"
    else
        printf '%s/.hermes\n' "$HOME"
    fi
}

_ms_doctor() {
    local self_name="${_MS_AS:-}" issues=0
    local mfile="${AINISH_MACHINES_FILE:-$HOME/.config/ainish-coder/machines.txt}"
    local lfile="${AINISH_LINKS_FILE:-$HOME/.config/ainish-coder/links.txt}"
    local hhome="$(_ms_resolve_hermes_home)"
    local pidir="${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}"
    pidir="${pidir//\\//}"
    local router_url="${AINISH_LOCAL_ROUTER_URL:-http://127.0.0.1:11434}"

    if _ms_load_registry "$mfile"; then
        [[ -n "$self_name" ]] || self_name="$(_ms_self_name || true)"
    fi
    [[ -n "$self_name" ]] || self_name="$(hostname -s 2>/dev/null || printf 'self')"

    local -a peer_rows=()
    local i name spec host ssh_ok
    for i in "${!_MS_NAMES[@]}"; do
        name="${_MS_NAMES[$i]}"; spec="${_MS_SPECS[$i]}"
        [[ "$spec" == "self" || "$name" == "$self_name" ]] && continue
        _ms_parse_spec "$spec" || continue
        host="$_P_HOST"
        if [[ -z "$host" ]]; then
            [[ -d "${_P_ROOT}" ]] && ssh_ok="ok" || { ssh_ok="missing_root"; issues=$((issues + 1)); }
        elif _ms_remote "$host" "echo OK" >/dev/null 2>&1; then
            ssh_ok="ok"
        else
            ssh_ok="unreachable"; issues=$((issues + 1))
        fi
        peer_rows+=("${name}|${host:-local}|${_P_ROOT}|${ssh_ok}")
    done

    local -a link_rows=() link_entries=()
    if [[ -f "$lfile" ]]; then
        local ln
        while IFS= read -r ln || [[ -n "$ln" ]]; do
            [[ "$ln" != \#* && "$ln" == *"|"* ]] || continue
            link_entries+=("$ln")
        done < "$lfile"
    fi
    if (( ${#link_entries[@]} > 0 )); then
        local lrepo lpeer lpath lno_auto lstate
        for ln in "${link_entries[@]}"; do
            IFS='|' read -r lrepo lpeer lpath <<< "$ln"
            lrepo="$(printf '%s' "$lrepo" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
            lpeer="$(printf '%s' "$lpeer" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
            lpath="$(printf '%s' "$lpath" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
            lno_auto="false"
            [[ -f "${lrepo}/.agents/no-watcher-autocommit" ]] && lno_auto="true"
            if ! git -C "$lrepo" rev-parse --git-dir >/dev/null 2>&1; then
                lstate="local_missing"; issues=$((issues + 1))
            else
                host=""
                for i in "${!_MS_NAMES[@]}"; do
                    if [[ "${_MS_NAMES[$i]}" == "$lpeer" ]]; then
                        _ms_parse_spec "${_MS_SPECS[$i]}" && host="$_P_HOST"
                        break
                    fi
                done
                local _probe_rc=0
                _ms_probe_peer "$host" "$lpath" </dev/null || _probe_rc=$?
                if (( _probe_rc == 0 )); then
                    lstate="ok"
                else
                    case "$_probe_rc" in
                        2) lstate="peer_repo_missing" ;;
                        *) lstate="ssh_unreachable" ;;
                    esac
                    issues=$((issues + 1))
                fi
            fi
            link_rows+=("${lrepo}|${lpeer}|${lpath}|${lstate}|${lno_auto}")
        done
    fi

    local -a ctx_profiles=(context-elephant context-goldfish consolidate-elephant consolidate-goldfish consolidate-archivist consolidate-structural)
    local p ready_cnt=0
    local -a missing_profiles=()
    for p in "${ctx_profiles[@]}"; do
        if [[ -f "${hhome}/profiles/${p}/config.yaml" ]]; then
            ready_cnt=$((ready_cnt + 1))
        else
            missing_profiles+=("$p")
            issues=$((issues + 1))
        fi
    done

    local pi_wired="false"
    if [[ -f "${pidir}/models.json" ]] && grep -q '"local-router"' "${pidir}/models.json" 2>/dev/null; then
        pi_wired="true"
    else
        issues=$((issues + 1))
    fi

    local router_up="false"
    if curl -sf --max-time 2 "${router_url%/}/v1/models" >/dev/null 2>&1 || curl -sf --max-time 2 "${router_url%/}/api/health" >/dev/null 2>&1; then
        router_up="true"
    else
        issues=$((issues + 1))
    fi

    # PQC federation readiness: local FIPS 203/204 support + pinned peer count (advisory in doctor so
    # an environment without federation keys yet surfaces clearly without breaking legacy tests).
    local fed_pqc_ok="false" fed_pinned=0 fed_py_doc="" fed_keys_dir
    fed_keys_dir="${AINISH_FEDERATION_KEYS_DIR:-$HOME/.config/ainish-coder/federation-keys}"
    fed_py_doc="$(_ms_local_python 2>/dev/null || true)"
    if [[ -n "$fed_py_doc" ]] && "$fed_py_doc" -c 'from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey; from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey' >/dev/null 2>&1; then
        fed_pqc_ok="true"
    fi
    if [[ -d "${fed_keys_dir}/${self_name}/peers" ]]; then
        local _pf
        for _pf in "${fed_keys_dir}/${self_name}/peers"/*.pub.json; do
            [[ -f "$_pf" ]] && fed_pinned=$((fed_pinned + 1))
        done
    fi

    if [[ "$_MS_JSON" == "true" ]]; then
        printf '{"format":"ainish-coder/machine-doctor/v1","ok":%s,"issues":%d,"self":%s,' \
            "$( (( issues == 0 )) && echo true || echo false )" "$issues" "$(_ms_json_str "$self_name")"
        printf '"peers":['
        local first=true row a1 a2 a3 a4 a5
        for row in ${peer_rows[@]+"${peer_rows[@]}"}; do
            IFS='|' read -r a1 a2 a3 a4 <<< "$row"
            [[ "$first" == "true" ]] || printf ','
            first=false
            printf '{"name":%s,"host":%s,"root":%s,"status":%s}' \
                "$(_ms_json_str "$a1")" "$(_ms_json_str "$a2")" "$(_ms_json_str "$a3")" "$(_ms_json_str "$a4")"
        done
        printf '],"links":['
        first=true
        for row in ${link_rows[@]+"${link_rows[@]}"}; do
            IFS='|' read -r a1 a2 a3 a4 a5 <<< "$row"
            [[ "$first" == "true" ]] || printf ','
            first=false
            printf '{"repo":%s,"peer":%s,"peer_path":%s,"status":%s,"no_watcher_autocommit":%s}' \
                "$(_ms_json_str "$a1")" "$(_ms_json_str "$a2")" "$(_ms_json_str "$a3")" "$(_ms_json_str "$a4")" "$a5"
        done
        printf '],"federation_pqc":{"local_ready":%s,"pinned_peers":%d,"keys_dir":%s},' \
            "$fed_pqc_ok" "$fed_pinned" "$(_ms_json_str "$fed_keys_dir")"
    printf '"context_agents":{"mode":"deterministic","engine_present":%s}}\n' \
            "$([[ -f "${REPO_DIR}/src/context/engine.py" ]] && echo true || echo false)"
        (( issues == 0 )) && return 0 || return 1
    fi

    _ms_head "machine-sync --doctor on $self_name"
    printf '  machines: %s\n' "$mfile"
    if (( ${#peer_rows[@]} == 0 )); then
        _ms_skip "no remote peers registered"
    else
        for row in "${peer_rows[@]}"; do
            IFS='|' read -r a1 a2 a3 a4 <<< "$row"
            if [[ "$a4" == "ok" ]]; then
                _ms_ok "peer $a1 ($a2 -> $a3): reachable"
            else
                _ms_err "peer $a1 ($a2 -> $a3): $a4"
            fi
        done
    fi
    printf '  links:    %s\n' "$lfile"
    if (( ${#link_rows[@]} == 0 )); then
        _ms_skip "no repositories linked yet (link with: ainish-coder --machine-link DIR --peer NAME --peer-path PATH)"
    else
        for row in "${link_rows[@]}"; do
            IFS='|' read -r a1 a2 a3 a4 a5 <<< "$row"
            if [[ "$a4" == "ok" ]]; then
                _ms_ok "$a1 -> $a2:$a3 (no-watcher-autocommit=$a5)"
            else
                _ms_err "$a1 -> $a2:$a3 ($a4)"
            fi
        done
    fi
    printf '  fed-pqc:  %s (local ML-KEM-768/ML-DSA-65=%s, pinned peers=%d)\n' "$fed_keys_dir" "$fed_pqc_ok" "$fed_pinned"
    [[ "$fed_pqc_ok" == "true" ]] && _ms_ok "local PQC federation primitives ready" \
        || _ms_skip "local Python lacks ML-KEM-768/ML-DSA-65 (install cryptography>=46 or uv)"
    printf '  context:  deterministic engine (%s)\n' "${REPO_DIR}/src/context/engine.py"
    if [[ -f "${REPO_DIR}/src/context/engine.py" ]]; then
        _ms_ok "deterministic context engine present (zero Hermes/pi profiles needed)"
    else
        _ms_err "missing src/context/engine.py"
    fi
    (( issues == 0 )) && return 0 || return 1
}

# ── remote snapshot ──────────────────────────────────────────────────────────
#
# The pull direction must snapshot the PEER's dirty tree, on the peer, without disturbing it. That
# cannot assume the peer runs this version of ainish-coder: a machine that has not synced yet is
# exactly the machine someone is pulling from. So it is done with plain git plumbing over three
# round trips, in the peer's own shell (POSIX sh, or PowerShell on Windows).

_ms_snap_cmd() { # path -> a command that writes a tree object and prints its SHA
    local path="$1"
    local idx="${path}/.git/ainish-ms.idx"
    if [[ "$path" =~ ^[A-Za-z]: ]]; then
        # Windows only: seed the temp index from the real one. NTFS has no POSIX exec bits and
        # core.fileMode is false there, so a from-scratch `git add -A` re-derives every mode and
        # reports a clean tree as 50+ phantom modifications with zero line changes. Copying the
        # recorded index keeps the modes and still captures staged edits.
        printf "\$src = git -C '%s' rev-parse --path-format=absolute --git-path index; Copy-Item -LiteralPath \$src -Destination '%s' -Force -ErrorAction SilentlyContinue; \$env:GIT_INDEX_FILE='%s'; git -C '%s' add -A 2>&1 | Out-Null; git -C '%s' write-tree; Remove-Item -LiteralPath '%s' -Force -ErrorAction SilentlyContinue\n" \
            "$path" "$idx" "$idx" "$path" "$path" "$idx"
    else
        # POSIX: exec bits are real, so a from-scratch index records the true modes.
        printf "GIT_INDEX_FILE='%s' git -C '%s' add -A >/dev/null 2>&1; GIT_INDEX_FILE='%s' git -C '%s' write-tree; rm -f '%s'\n" \
            "$idx" "$path" "$idx" "$path" "$idx"
    fi
}

# Drop the peer-side snapshot ref for a branch whose tree is now clean, and the local copy of it.
_ms_drop_stale_snapshot() { # host path ref
    local host="$1" path="$2" ref="$3"
    if [[ -z "$host" ]]; then
        git -C "$path" update-ref -d "$ref" 2>/dev/null || true
    else
        _ms_remote "$host" "git -C '${path}' update-ref -d '${ref}'" >/dev/null 2>&1 || true
    fi
    return 0
}

_ms_peer_branch() { # host path
    local host="$1" path="$2"
    if [[ -z "$host" ]]; then
        git -C "$path" rev-parse --abbrev-ref HEAD 2>/dev/null
    else
        _ms_remote "$host" "git -C '${path}' rev-parse --abbrev-ref HEAD" 2>/dev/null | tr -d '\r'
    fi
}

# Snapshot the peer's working tree onto refs/machine-sync/<peer>/<branch> inside the PEER's repo.
# Returns 3 when the peer's tree is clean, 1 on failure.
_ms_snapshot_peer() { # host path peer
    local host="$1" path="$2" peer="$3"
    local branch ref tree head commit un em rc
    branch="$(_ms_peer_branch "$host" "$path")"
    branch="${branch:-detached}"
    ref="refs/machine-sync/${peer}/${branch}"
    _MS_PEER_REF="$ref"
    _MS_PEER_BRANCH="$branch"

    if [[ -z "$host" ]]; then
        _ms_wip_snapshot "$path" "$branch" "$ref" >/dev/null || rc=$?
        rc="${rc:-0}"
        (( rc == 3 )) && _ms_drop_stale_snapshot "" "$path" "$ref"
        return $rc
    fi

    tree="$(_ms_remote "$host" "$(_ms_snap_cmd "$path")" 2>/dev/null | tr -d '\r' | tail -1)"
    [[ "$tree" =~ ^[0-9a-f]{40}$ ]] || return 1
    head="$(_ms_remote "$host" "git -C '${path}' rev-parse -q --verify HEAD" 2>/dev/null | tr -d '\r')"
    if [[ -n "$head" ]]; then
        local head_tree
        head_tree="$(_ms_remote "$host" "git -C '${path}' rev-parse -q --verify '${head}^{tree}'" 2>/dev/null | tr -d '\r')"
        if [[ "$head_tree" == "$tree" ]]; then
            _ms_drop_stale_snapshot "$host" "$path" "$ref"
            return 3
        fi
    fi
    un="ainish-machine-sync"
    em="machine-sync@ainish.local"
    local parents=""
    [[ -n "$head" ]] && parents="-p ${head}"
    commit="$(_ms_remote "$host" "git -C '${path}' -c user.name='${un}' -c user.email='${em}' commit-tree '${tree}' ${parents} -m 'wip(${peer}): uncommitted work on ${branch}'" 2>/dev/null | tr -d '\r' | tail -1)"
    [[ "$commit" =~ ^[0-9a-f]{40}$ ]] || return 1
    _ms_remote "$host" "git -C '${path}' update-ref '${ref}' '${commit}'" >/dev/null 2>&1 || return 1
    return 0
}

# ── transfer ─────────────────────────────────────────────────────────────────

# _ms_bootstrap_peer <host> <path> <peer> <bundle> <branch>
#
# Initialize a missing peer repository directly from our git bundle so fresh workstations or cloud
# hosts become first-class federated peers without a manual clone round-trip.
_ms_bootstrap_peer() { # host path peer bundle branch
    local host="$1" path="$2" peer="$3" bundle="$4" branch="$5"
    [[ -n "$bundle" && -f "$bundle" ]] || { _ms_err "$peer — cannot bootstrap without a git bundle"; return 1; }
    local remote_bundle rc=0
    remote_bundle="$(_ms_peer_tmp "$host" "$path")/ainish-bootstrap-$$-${RANDOM}.bundle"

    if [[ -z "$host" ]]; then
        mkdir -p "$(dirname "$path")" 2>/dev/null || return 1
        git clone -q "$bundle" "$path" >/dev/null 2>&1 || return 1
        git -C "$path" remote remove origin >/dev/null 2>&1 || true
        if [[ -n "$branch" && "$branch" != "HEAD" && "$branch" != detached* ]]; then
            git -C "$path" checkout -q "$branch" >/dev/null 2>&1 || true
        fi
    else
        scp -q -o BatchMode=yes -o ConnectTimeout=10 "$bundle" "${host}:${remote_bundle}" || return 1
        if [[ "$path" =~ ^[A-Za-z]: ]]; then
            _ms_remote "$host" "New-Item -ItemType Directory -Force -Path (Split-Path -Parent '${path}') | Out-Null; git clone -q '${remote_bundle}' '${path}'; git -C '${path}' remote remove origin" >/dev/null 2>&1 || rc=$?
        else
            _ms_remote "$host" "mkdir -p \"\$(dirname '${path}')\" && git clone -q '${remote_bundle}' '${path}' && git -C '${path}' remote remove origin" >/dev/null 2>&1 || rc=$?
        fi
        _ms_remote "$host" "$(_ms_rm_cmd "$remote_bundle")" >/dev/null 2>&1 || true
        (( rc == 0 )) || { _ms_err "$peer — bootstrap clone failed at $path"; return 1; }
    fi
    _ms_probe_peer "$host" "$path" || { _ms_err "$peer — bootstrap read-back failed at $path"; return 1; }
    _ms_ok "$peer bootstrapped at $path"
    return 0
}

# _ms_build_push_bundle <repo> <host> <path> <full_bundle> <out_inc_bundle>
#
# Returns:
#   0 -> incremental bundle written to <out_inc_bundle> (caller should clean it up)
#   2 -> peer already holds every ref SHA we would send (skip scp/fetch completely!)
#   3 -> use <full_bundle> instead
_ms_build_push_bundle() { # repo host path full_bundle out_inc
    local repo="$1" host="$2" path="$3" full_bundle="$4" out_inc="$5"
    [[ "$_MS_FULL_BUNDLE" == "true" ]] && return 3

    local peer_refs="" local_refs=""
    local fmt="%(refname)%09%(objectname)"
    if [[ -z "$host" ]]; then
        peer_refs="$(git -C "$path" for-each-ref --format="$fmt" "refs/remotes/${_MS_SELF}" "refs/machine-sync/${_MS_SELF}" 2>/dev/null || true)"
    else
        peer_refs="$(_ms_remote "$host" "git -C '${path}' for-each-ref --format='${fmt}' 'refs/remotes/${_MS_SELF}' 'refs/machine-sync/${_MS_SELF}'" 2>/dev/null | tr -d '\r' || true)"
    fi
    [[ -n "$peer_refs" ]] || return 3

    # Build comparable normalized ref->sha lists to detect 100% no-op pushes cleanly.
    local norm_peer="" norm_local="" ref sha
    local -a basis=()
    while IFS=$'\t' read -r ref sha; do
        [[ -n "$ref" && "$sha" =~ ^[0-9a-f]{40}$ ]] || continue
        case "$ref" in
            "refs/remotes/${_MS_SELF}/"*)
                norm_peer="${norm_peer}heads/${ref#"refs/remotes/${_MS_SELF}/"}=${sha}"$'\n' ;;
            "refs/machine-sync/${_MS_SELF}/"*)
                norm_peer="${norm_peer}wip/${ref#"refs/machine-sync/${_MS_SELF}/"}=${sha}"$'\n' ;;
        esac
        if git -C "$repo" cat-file -e "${sha}^{commit}" 2>/dev/null; then
            _ms_in_list "^${sha}" ${basis[@]+"${basis[@]}"} || basis+=("^${sha}")
        fi
    done <<< "$peer_refs"

    local_refs="$(git -C "$repo" for-each-ref --format="$fmt" "refs/heads" "refs/machine-sync/${_MS_SELF}" 2>/dev/null || true)"
    while IFS=$'\t' read -r ref sha; do
        [[ -n "$ref" && "$sha" =~ ^[0-9a-f]{40}$ ]] || continue
        case "$ref" in
            "refs/heads/"*)
                norm_local="${norm_local}heads/${ref#"refs/heads/"}=${sha}"$'\n' ;;
            "refs/machine-sync/${_MS_SELF}/"*)
                norm_local="${norm_local}wip/${ref#"refs/machine-sync/${_MS_SELF}/"}=${sha}"$'\n' ;;
        esac
    done <<< "$local_refs"

    if [[ -n "$norm_local" ]]; then
        local sp sl
        sp="$(printf '%s' "$norm_peer" | LC_ALL=C sort)"
        sl="$(printf '%s' "$norm_local" | LC_ALL=C sort)"
        if [[ "$sp" == "$sl" ]]; then
            return 2
        fi
    fi

    (( ${#basis[@]} > 0 )) || return 3
    if git -C "$repo" bundle create "$out_inc" --branches --tags '--glob=refs/machine-sync/*' "${basis[@]}" >/dev/null 2>&1; then
        [[ -s "$out_inc" ]] && return 0
    fi
    rm -f "$out_inc" 2>/dev/null || true
    return 3
}

_ms_push() { # repo host peer_path peer_name bundle
    local repo="$1" host="$2" path="$3" peer="$4" bundle="$5"
    local inc_bundle="${bundle}.inc.$$-${RANDOM}"
    local use_bundle="$bundle" inc_rc=3
    _ms_build_push_bundle "$repo" "$host" "$path" "$bundle" "$inc_bundle" || inc_rc=$?
    if (( inc_rc == 2 )); then
        _ms_info "push: $peer already holds identical refs (0 bytes transferred)"
        return 0
    elif (( inc_rc == 0 )); then
        use_bundle="$inc_bundle"
    fi

    # Unique per process. A fixed name collides across CONCURRENT cycles: the watcher retries a
    # failed cycle while a manual run or the next tick is in flight, and each side deletes the
    # bundle after use, so one fetch finds the other's file already unlinked. That surfaces as
    # git claiming the bundle "does not appear to be a git repository" even though scp succeeded,
    # which is what the watch log recorded on 11 of 37 cycles.
    local remote_bundle
    remote_bundle="$(_ms_peer_tmp "$host" "$path")/ainish-machine-sync-in-$$-${RANDOM}.bundle"
    local -a specs=()
    local s
    while IFS= read -r s; do [[ -n "$s" ]] && specs+=("$s"); done < <(_ms_fetch_refspecs "$_MS_SELF")

    if [[ -z "$host" ]]; then
        cp -f "$use_bundle" "$remote_bundle" || { rm -f "$inc_bundle"; return 1; }
        git -C "$path" fetch "$remote_bundle" "${specs[@]}" >/dev/null 2>&1
        local rc=$?
        if (( rc != 0 )) && [[ "$use_bundle" == "$inc_bundle" ]]; then
            # Incremental basis missing on peer — transparent fallback to full bundle.
            cp -f "$bundle" "$remote_bundle" && git -C "$path" fetch "$remote_bundle" "${specs[@]}" >/dev/null 2>&1
            rc=$?
        fi
        rm -f "$remote_bundle" "$inc_bundle"
        if (( rc != 0 )); then _ms_err "$peer — local fetch failed"; return 1; fi
    else
        local attempt out rc cur_src="$use_bundle"
        # A peer on a slow or virtualised mount can hand a truncated bundle to git: the copy returns,
        # the fetch then fails or lands nothing. Retry once (with full bundle fallback if incremental
        # failed) before calling the peer broken, and keep the bundle in place until verified.
        for attempt in 1 2; do
            rc=0
            scp -q -o BatchMode=yes -o ConnectTimeout=10 "$cur_src" "${host}:${remote_bundle}" || rc=1
            if (( rc == 0 )); then
                out="$(_ms_remote "$host" "git -C '${path}' fetch '${remote_bundle}' $(printf "'%s' " "${specs[@]}")" 2>&1)" || rc=$?
            fi
            if (( rc == 0 )); then break; fi
            if [[ "$cur_src" == "$inc_bundle" ]]; then
                cur_src="$bundle"
            fi
            if (( attempt == 2 )); then
                _ms_err "$peer — the peer's git refused the fetch:"
                printf '%s\n' "${out:-no output}" | sed 's/^/    /' >&2
                _ms_remote "$host" "$(_ms_rm_cmd "$remote_bundle")" >/dev/null 2>&1 || true
                rm -f "$inc_bundle"
                return 1
            fi
            sleep 1
        done
        rm -f "$inc_bundle"
    fi

    # The peer's fetch has been observed to apply every ref except the checked-out branch's
    # remote-tracking ref, on a virtualised mount, while exiting 0. The object is present either way,
    # so set the one ref this verb promises. update-ref against a missing object fails loudly, which
    # keeps the fallback honest: it can only confirm delivery, never fake it.
    if [[ -n "$host" ]]; then
        local _b _t
        _b="$(git -C "$repo" rev-parse --abbrev-ref HEAD 2>/dev/null || echo main)"
        _t="$(git -C "$repo" rev-parse -q --verify HEAD 2>/dev/null || true)"
        if [[ -n "$_t" ]]; then
            _ms_remote "$host" "git -C '${path}' update-ref 'refs/remotes/${_MS_SELF}/${_b}' '${_t}'" >/dev/null 2>&1 || true
        fi
    fi

    # Read back what the peer actually recorded. A fetch can exit 0 while leaving a ref untouched;
    # without this check a partial delivery is indistinguishable from a clean sync.
    local branch tip peer_tip tries=0
    branch="$(git -C "$repo" rev-parse --abbrev-ref HEAD 2>/dev/null || echo main)"
    tip="$(git -C "$repo" rev-parse -q --verify HEAD 2>/dev/null || true)"
    while :; do
        if [[ -n "$tip" ]]; then
            if [[ -z "$host" ]]; then
                peer_tip="$(git -C "$path" rev-parse -q --verify "refs/remotes/${_MS_SELF}/${branch}" 2>/dev/null || true)"
            else
                peer_tip="$(_ms_remote "$host" "git -C '${path}' rev-parse -q --verify 'refs/remotes/${_MS_SELF}/${branch}'" 2>/dev/null | tr -d '\r')"
            fi
            [[ "$tip" == "$peer_tip" ]] && break
        else
            break
        fi
        tries=$((tries + 1))
        if (( tries >= 2 )); then
            _ms_err "$peer — fetch reported success but refs/remotes/${_MS_SELF}/${branch} is '${peer_tip:0:8}', expected '${tip:0:8}'"
            [[ -n "$host" ]] && _ms_remote "$host" "$(_ms_rm_cmd "$remote_bundle")" >/dev/null 2>&1 || true
            return 1
        fi
        # Re-fetch once: the first pass may have raced a partially visible bundle.
        if [[ -z "$host" ]]; then
            git -C "$path" fetch "$remote_bundle" "${specs[@]}" >/dev/null 2>&1 || true
        else
            _ms_remote "$host" "git -C '${path}' fetch '${remote_bundle}' $(printf "'%s' " "${specs[@]}")" >/dev/null 2>&1 || true
        fi
    done
    if [[ -n "$host" ]]; then
        _ms_remote "$host" "$(_ms_rm_cmd "$remote_bundle")" >/dev/null 2>&1 || true
    fi
    return 0
}

_ms_pull() { # repo host peer_path peer_name bundle
    local repo="$1" host="$2" path="$3" peer="$4" bundle="$5"
    # A distinct filename from the push direction, and unique per process for the same reason:
    # concurrent cycles must not share a peer-side path that either side deletes when done.
    local remote_bundle
    remote_bundle="$(_ms_peer_tmp "$host" "$path")/ainish-machine-sync-out-$$-${RANDOM}.bundle"
    local -a specs=()
    local s
    while IFS= read -r s; do [[ -n "$s" ]] && specs+=("$s"); done < <(_ms_fetch_refspecs "$peer")

    # Snapshot the peer's uncommitted work first, so the bundle carries it.
    local snap_rc=0
    _ms_snapshot_peer "$host" "$path" "$peer" || snap_rc=$?
    if (( snap_rc == 1 )); then
        _ms_err "could not snapshot ${peer}'s working tree; pulling branches only"
    fi

    if [[ -z "$host" ]]; then
        _ms_bundle_create "$path" "$bundle"
        local brc=$?
        (( brc == 3 )) && return 3
        (( brc != 0 )) && return $brc
    else
        _ms_remote "$host" "git -C '${path}' bundle create '${remote_bundle}' --branches --tags '--glob=refs/machine-sync/*'" >/dev/null 2>&1 || return 1
        scp -q -o BatchMode=yes -o ConnectTimeout=10 "${host}:${remote_bundle}" "$bundle" || return 1
        _ms_remote "$host" "$(_ms_rm_cmd "$remote_bundle")" >/dev/null 2>&1 || true
    fi

    git -C "$repo" fetch "$bundle" "${specs[@]}" >/dev/null 2>&1 || return 1
    _ms_prune_stale_peer_refs "$repo" "$peer" "$bundle"
    # The peer's tree is clean: forget the local copy of its old snapshot so nothing stale surfaces.
    if (( snap_rc == 3 )) && [[ -n "$_MS_PEER_REF" ]]; then
        git -C "$repo" update-ref -d "$_MS_PEER_REF" 2>/dev/null || true
    fi
    return 0
}

# ── federation CoD ledger transfer (PQC ML-KEM-768 + ML-DSA-65 + agent read-only) ──
#
# `.agents/federation/{YYYY-MM-DD}.md` files are gitignored and OS-locked read-only for agents so
# lower-capability or prompt-injected agents cannot tamper with peer state or leak secrets.
# `--machine-sync` generates deterministic scrubbed git-metadata checkpoints and transfers ONLY
# strict `YYYY-MM-DD.md` CoD ledgers inside Sign-then-Encrypt PQC envelopes
# (`ainish-coder/federation-envelope/v1`: FIPS 203 ML-KEM-768 + FIPS 204 ML-DSA-65 + AES-256-GCM +
# HKDF-SHA3-256) with pinned peer fingerprints. No plaintext downgrade is ever permitted.

_ms_local_python() {
    if command -v ainish_python >/dev/null 2>&1; then
        ainish_python 2>/dev/null && return 0
    fi
    if command -v python3 >/dev/null 2>&1; then
        printf 'python3\n'; return 0
    fi
    if command -v python >/dev/null 2>&1; then
        printf 'python\n'; return 0
    fi
    return 1
}

# Run the federation engine with its stderr captured instead of discarded.
#
# Every engine failure used to be reported as "PQC verification failed", so a genuine key
# mismatch (an operator's concern) and a defect on our own side (a traceback's concern)
# read identically. The engine's last stderr line names the real reason -- "sender
# ML-DSA-65 fingerprint mismatch", "stamp is not canonical", a Python traceback -- so
# surface it. The capture lives in the caller's private tmp_dir and is never written to
# stdout, in --quiet/--json runs, or anywhere a peer can read it.
_ms_fed_engine() { # py fed_py args...
    local py="$1" fed_py="$2"
    shift 2
    _MS_FED_ERR=""
    [[ -n "${tmp_dir:-}" && -d "${tmp_dir:-}" ]] || { "$py" "$fed_py" "$@" >/dev/null 2>&1; return $?; }
    local cap="${tmp_dir}/fed-engine.err"
    : > "$cap" 2>/dev/null && chmod 600 "$cap" 2>/dev/null
    "$py" "$fed_py" "$@" >/dev/null 2>"$cap"
    local rc=$?
    if (( rc != 0 )); then
        # Last non-empty line; strip the engine's own "federation-pqc: " prefix.
        _MS_FED_ERR="$(grep -v '^[[:space:]]*$' "$cap" 2>/dev/null | tail -n 1 | sed 's/^federation-pqc: //' | tr -d '\r')"
        # The last line is normally the engine's own single message. A traceback means a
        # defect on our side, not a key problem; say so instead of echoing frames.
        [[ "$_MS_FED_ERR" == Traceback* ]] && _MS_FED_ERR="engine raised a traceback (a defect, not a key problem)"
        # Bound it: an unexpected long line must not become a wall of text in a terminal.
        _MS_FED_ERR="$(printf '%s' "${_MS_FED_ERR:-exit ${rc}, no diagnostic}" | cut -c1-400)"
    fi
    rm -f "$cap" 2>/dev/null
    return $rc
}

_ms_sync_federation() { # repo host peer_path peer_name direction
    local repo="$1" host="$2" path="$3" peer="$4" dir="$5"
    local fed_py="${REPO_DIR:-$repo}/src/federation_pqc.py"
    local fed_tpl="${REPO_DIR:-$repo}/src/templates/AGENTS.FEDERATION.md"
    [[ -f "$fed_py" ]] || fed_py="${repo}/src/federation_pqc.py"
    [[ -f "$fed_tpl" ]] || fed_tpl="${repo}/src/templates/AGENTS.FEDERATION.md"
    if [[ ! -f "$fed_py" ]]; then
        _ms_skip "federation CoD: src/federation_pqc.py unavailable — skipped (no plaintext downgrade)"
        return 0
    fi

    local py
    py="$(_ms_local_python)" || {
        _ms_skip "federation CoD: python interpreter unavailable — skipped (no plaintext downgrade)"
        return 0
    }

    local local_fed="${repo}/.agents/federation"
    local peer_fed="${path%/}/.agents/federation"
    local repo_name today date_re='^[0-9]{4}-[0-9]{2}-[0-9]{2}\.md$'
    repo_name="$(basename "$repo")"
    today="$(date -u +%F)"

    # Fail closed on gitignore invariant: never materialize or sync federation CoD files into a
    # repository that does not gitignore `.agents/federation/*.md` (protects unenrolled repos from
    # dirty working trees and prevents accidental commits of cross-machine peer state).
    local local_ignored=false peer_ignored=false
    if git -C "$repo" check-ignore -q ".agents/federation/${today}.md" 2>/dev/null; then
        local_ignored=true
    fi
    if [[ -z "$host" ]]; then
        if git -C "$path" check-ignore -q ".agents/federation/${today}.md" 2>/dev/null; then
            peer_ignored=true
        fi
    else
        if _ms_remote "$host" "git -C '${path}' check-ignore -q '.agents/federation/${today}.md'" >/dev/null 2>&1; then
            peer_ignored=true
        fi
    fi
    if [[ "$local_ignored" != "true" || "$peer_ignored" != "true" ]]; then
        return 0
    fi

    local tmp_dir
    tmp_dir="$(mktemp -d "${TMPDIR:-/tmp}/ainish-ms-fedpqc.XXXXXX" 2>/dev/null)" || return 0
    local self_pub="${tmp_dir}/self.pub.json"
    local peer_pub="${tmp_dir}/peer.pub.json"
    local synced=0 f fname dstr

    # 1. Ensure local PQC identity (ML-KEM-768 + ML-DSA-65). Fail closed if FIPS 203/204 unavailable.
    if ! "$py" "$fed_py" init-identity --machine "$_MS_SELF" --print-pub > "$self_pub" 2>/dev/null; then
        _ms_err "federation CoD: local host lacks FIPS 203/204 PQC support — skipped (no plaintext downgrade)"
        rm -rf "$tmp_dir"
        return 0
    fi

    # 2. Deterministic scrubbed local CoD checkpoint (agent read-only).
    local -a snap_tpl=()
    [[ -f "$fed_tpl" ]] && snap_tpl=(--template "$fed_tpl")
    if [[ "$dir" == "push" || "$dir" == "both" ]]; then
        "$py" "$fed_py" snapshot --repo "$repo" --machine "$_MS_SELF" --date "$today" ${snap_tpl[@]+"${snap_tpl[@]}"} >/dev/null 2>&1 || true
        # Opt-in: describe the machine, not just the repo. Class tokens only.
        if [[ "${_MS_AUTOMATIONS:-false}" == "true" ]]; then
            "$py" "$fed_py" automations --repo "$repo" --machine "$_MS_SELF" --date "$today" ${snap_tpl[@]+"${snap_tpl[@]}"} >/dev/null 2>&1 || true
        fi
    fi

    if [[ -z "$host" ]]; then
        # Local peer: two independent PQC identities (ML-KEM-768 + ML-DSA-65) exchanging real envelopes.
        if ! "$py" "$fed_py" init-identity --machine "$peer" --print-pub > "$peer_pub" 2>/dev/null; then
            _ms_err "federation CoD: peer ${peer} PQC identity init failed — skipped (no plaintext downgrade)"
            rm -rf "$tmp_dir"
            return 0
        fi
        if ! "$py" "$fed_py" trust-peer --machine "$_MS_SELF" --peer "$peer" --pub-file "$peer_pub" >/dev/null 2>&1; then
            _ms_err "federation CoD: FAIL CLOSED — PQC fingerprint mismatch for peer ${peer}"
            rm -rf "$tmp_dir"
            return 1
        fi
        if ! "$py" "$fed_py" trust-peer --machine "$peer" --peer "$_MS_SELF" --pub-file "$self_pub" >/dev/null 2>&1; then
            _ms_err "federation CoD: FAIL CLOSED — peer ${peer} rejected our PQC fingerprint"
            rm -rf "$tmp_dir"
            return 1
        fi
        if [[ "$dir" == "pull" || "$dir" == "both" ]]; then
            "$py" "$fed_py" snapshot --repo "$path" --machine "$peer" --date "$today" ${snap_tpl[@]+"${snap_tpl[@]}"} >/dev/null 2>&1 || true
            if [[ "${_MS_AUTOMATIONS:-false}" == "true" ]]; then
                "$py" "$fed_py" automations --repo "$path" --machine "$peer" --date "$today" ${snap_tpl[@]+"${snap_tpl[@]}"} >/dev/null 2>&1 || true
            fi
            if [[ -d "$peer_fed" ]]; then
                for f in "$peer_fed"/*.md; do
                    [[ -f "$f" && ! -L "$f" ]] || continue
                    fname="$(basename "$f")"
                    [[ "$fname" =~ $date_re ]] || continue
                    dstr="${fname%.md}"
                    local env_in="${tmp_dir}/in-${dstr}.pqc.json"
                    if _ms_fed_engine "$py" "$fed_py" seal --machine "$peer" --peer "$_MS_SELF" --in "$f" --out "$env_in" --date "$dstr" --repo-name "$repo_name" && \
                       _ms_fed_engine "$py" "$fed_py" open --machine "$_MS_SELF" --peer "$peer" --in "$env_in" --dest "${local_fed}/${fname}" ${snap_tpl[@]+"${snap_tpl[@]}"}; then
                        synced=$((synced + 1))
                    else
                        _ms_err "federation CoD: failed pulling ${fname} from ${peer}: ${_MS_FED_ERR}"
                        rm -rf "$tmp_dir"
                        return 1
                    fi
                done
            fi
        fi
        if [[ "$dir" == "push" || "$dir" == "both" ]] && [[ -d "$local_fed" ]]; then
            for f in "$local_fed"/*.md; do
                [[ -f "$f" && ! -L "$f" ]] || continue
                fname="$(basename "$f")"
                [[ "$fname" =~ $date_re ]] || continue
                dstr="${fname%.md}"
                local env_out="${tmp_dir}/out-${dstr}.pqc.json"
                if _ms_fed_engine "$py" "$fed_py" seal --machine "$_MS_SELF" --peer "$peer" --in "$f" --out "$env_out" --date "$dstr" --repo-name "$repo_name" && \
                   _ms_fed_engine "$py" "$fed_py" open --machine "$peer" --peer "$_MS_SELF" --in "$env_out" --dest "${peer_fed}/${fname}" ${snap_tpl[@]+"${snap_tpl[@]}"}; then
                    synced=$((synced + 1))
                else
                    _ms_err "federation CoD: failed pushing ${fname} to ${peer}: ${_MS_FED_ERR}"
                    rm -rf "$tmp_dir"
                    return 1
                fi
            done
        fi
        rm -rf "$tmp_dir"
        (( synced > 0 )) && _ms_info "federation CoD (PQC ML-KEM-768+ML-DSA-65): synced ${synced} read-only envelope(s) with ${peer}"
        return 0
    fi

    # Remote SSH peer (POSIX sh or Windows PowerShell): PQC envelopes only, zero plaintext on wire.
    # Resolve `src/federation_pqc.py` from:
    #   1. target repo itself (`<path>/src/federation_pqc.py`, when syncing ainish-coder)
    #   2. peer's ainish-coder install under its registered code root (`<peer_root>/ainish-coder/src/federation_pqc.py`)
    #   3. peer's user data dir (`~/.local/share/ainish-coder/src/federation_pqc.py`)
    # Without this fallback, non-ainish-coder repos (like goal-first-trillion) could NEVER exchange PQC CoD.
    local r_py="" r_fed_py="" r_fed_tpl="" r_tmp_dir peer_root="${6:-}"
    r_tmp_dir="$(_ms_peer_tmp "$host" "$path")"

    if [[ "$path" =~ ^[A-Za-z]: ]]; then
        local c1="${path%/}/src/federation_pqc.py"
        local c2="${peer_root:+${peer_root%/}/ainish-coder/src/federation_pqc.py}"
        local probe_ps="\$cands = @('${c1}'"
        [[ -n "$c2" ]] && probe_ps="${probe_ps}, '${c2}'"
        probe_ps="${probe_ps}, (Join-Path \$env:USERPROFILE '.local\\share\\ainish-coder\\src\\federation_pqc.py')); foreach (\$c in \$cands) { if (Test-Path -LiteralPath \$c) { Write-Output (\$c -replace '\\\\','/'); break } }"
        r_fed_py="$(_ms_remote "$host" "$probe_ps" 2>/dev/null | tr -d '\r' | tail -1 || true)"
        if [[ -n "$r_fed_py" ]]; then
            local py_probe="foreach (\$cmd in @('py -3','python')) { \$parts = \$cmd -split ' '; \$exe = \$parts[0]; \$pargs = @(); if (\$parts.Length -gt 1) { \$pargs = \$parts[1..(\$parts.Length-1)] }; & \$exe @pargs -c 'from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey; from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey' 2>\$null; if (\$LASTEXITCODE -eq 0) { Write-Output \$cmd; break } }"
            r_py="$(_ms_remote "$host" "$py_probe" 2>/dev/null | tr -d '\r' | tail -1 || true)"
        fi
    else
        local c1="${path%/}/src/federation_pqc.py"
        local c2="${peer_root:+${peer_root%/}/ainish-coder/src/federation_pqc.py}"
        local probe_sh="for c in '${c1}' ${c2:+'${c2}'} \"\$HOME/.local/share/ainish-coder/src/federation_pqc.py\"; do if [ -f \"\$c\" ]; then printf '%s\n' \"\$c\"; break; fi; done"
        r_fed_py="$(_ms_remote "$host" "$probe_sh" 2>/dev/null | tr -d '\r' | tail -1 || true)"
        if [[ -n "$r_fed_py" ]]; then
            local py_probe='if python3 -c "from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey; from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey" >/dev/null 2>&1; then printf "python3\n"; elif UV_BIN="$(command -v uv 2>/dev/null || [ -x "$HOME/.local/bin/uv" ] && printf "%s" "$HOME/.local/bin/uv")"; [ -n "$UV_BIN" ] && "$UV_BIN" run --quiet --with cryptography python3 -c "from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey; from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey" >/dev/null 2>&1; then printf "%s run --quiet --with cryptography python3\n" "$UV_BIN"; fi'
            r_py="$(_ms_remote "$host" "$py_probe" 2>/dev/null | tr -d '\r' | tail -1 || true)"
        fi
    fi

    if [[ -z "$r_fed_py" ]]; then
        _ms_skip "federation CoD: peer ${peer} has no ainish-coder src/federation_pqc.py under ${peer_root:-$path} — skipped (no plaintext downgrade)"
        rm -rf "$tmp_dir"
        return 0
    fi
    if [[ -z "$r_py" ]]; then
        _ms_skip "federation CoD: peer ${peer} Python lacks FIPS 203/204 cryptography (ML-KEM-768/ML-DSA-65) — skipped (no plaintext downgrade)"
        rm -rf "$tmp_dir"
        return 0
    fi
    r_fed_tpl="${r_fed_py%/federation_pqc.py}/templates/AGENTS.FEDERATION.md"

    if ! _ms_remote "$host" "$r_py '${r_fed_py}' init-identity --machine '${peer}' --print-pub" > "$peer_pub" 2>/dev/null || [[ ! -s "$peer_pub" ]]; then
        _ms_skip "federation CoD: peer ${peer} PQC identity init failed — skipped (no plaintext downgrade)"
        rm -rf "$tmp_dir"
        return 0
    fi

    if ! "$py" "$fed_py" trust-peer --machine "$_MS_SELF" --peer "$peer" --pub-file "$peer_pub" >/dev/null 2>&1; then
        _ms_err "federation CoD: FAIL CLOSED — PQC fingerprint mismatch for peer ${peer}"
        rm -rf "$tmp_dir"
        return 1
    fi

    local r_self_pub="${r_tmp_dir}/ainish-fed-pub-$$-${RANDOM}.json"
    if ! scp -q -o BatchMode=yes -o ConnectTimeout=10 "$self_pub" "${host}:${r_self_pub}" 2>/dev/null; then
        _ms_skip "federation CoD: failed to send PQC pubkey to ${peer}"
        rm -rf "$tmp_dir"
        return 0
    fi
    if ! _ms_remote "$host" "$r_py '${r_fed_py}' trust-peer --machine '${peer}' --peer '${_MS_SELF}' --pub-file '${r_self_pub}'" >/dev/null 2>&1; then
        _ms_remote "$host" "$(_ms_rm_cmd "$r_self_pub")" >/dev/null 2>&1 || true
        _ms_err "federation CoD: FAIL CLOSED — peer ${peer} rejected our PQC fingerprint"
        rm -rf "$tmp_dir"
        return 1
    fi
    _ms_remote "$host" "$(_ms_rm_cmd "$r_self_pub")" >/dev/null 2>&1 || true

    # Pull direction: peer snapshots, seals PQC envelope, we fetch ciphertext and open/verify locally.
    if [[ "$dir" == "pull" || "$dir" == "both" ]]; then
        _ms_remote "$host" "$r_py '${r_fed_py}' snapshot --repo '${path}' --machine '${peer}' --date '${today}' --template '${r_fed_tpl}'" >/dev/null 2>&1 || true
        if [[ "${_MS_AUTOMATIONS:-false}" == "true" ]]; then
            _ms_remote "$host" "$r_py '${r_fed_py}' automations --repo '${path}' --machine '${peer}' --date '${today}' --template '${r_fed_tpl}'" >/dev/null 2>&1 || true
        fi
        local -a remote_files=()
        local list_cmd raw
        if [[ "$path" =~ ^[A-Za-z]: ]]; then
            list_cmd="Get-ChildItem -LiteralPath '${peer_fed}' -File -Filter '????-??-??.md' -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name"
        else
            list_cmd="ls -1 '${peer_fed}' 2>/dev/null || true"
        fi
        while IFS= read -r raw; do
            raw="$(printf '%s' "$raw" | tr -d '\r\n')"
            [[ "$raw" =~ $date_re ]] || continue
            remote_files+=("$raw")
        done < <(_ms_remote "$host" "$list_cmd" 2>/dev/null || true)

        for fname in ${remote_files[@]+"${remote_files[@]}"}; do
            dstr="${fname%.md}"
            local r_env="${r_tmp_dir}/ainish-fed-out-${dstr}-$$-${RANDOM}.pqc.json"
            local l_env="${tmp_dir}/in-${dstr}.pqc.json"
            if _ms_remote "$host" "$r_py '${r_fed_py}' seal --machine '${peer}' --peer '${_MS_SELF}' --in '${peer_fed}/${fname}' --out '${r_env}' --date '${dstr}' --repo-name '${repo_name}'" >/dev/null 2>&1 && \
               scp -q -o BatchMode=yes -o ConnectTimeout=10 "${host}:${r_env}" "$l_env" 2>/dev/null; then
                _ms_remote "$host" "$(_ms_rm_cmd "$r_env")" >/dev/null 2>&1 || true
                if _ms_fed_engine "$py" "$fed_py" open --machine "$_MS_SELF" --peer "$peer" --in "$l_env" --dest "${local_fed}/${fname}" ${snap_tpl[@]+"${snap_tpl[@]}"}; then
                    synced=$((synced + 1))
                else
                    _ms_err "federation CoD: failed opening ${fname} from ${peer}: ${_MS_FED_ERR}"
                    rm -rf "$tmp_dir"
                    return 1
                fi
            else
                _ms_remote "$host" "$(_ms_rm_cmd "$r_env")" >/dev/null 2>&1 || true
            fi
        done
    fi

    # Push direction: seal local CoD ledger into PQC envelope, transfer ciphertext, peer opens/verifies/locks.
    if [[ "$dir" == "push" || "$dir" == "both" ]] && [[ -d "$local_fed" ]]; then
        for f in "$local_fed"/*.md; do
            [[ -f "$f" && ! -L "$f" ]] || continue
            fname="$(basename "$f")"
            [[ "$fname" =~ $date_re ]] || continue
            dstr="${fname%.md}"
            local l_env="${tmp_dir}/out-${dstr}.pqc.json"
            local r_env="${r_tmp_dir}/ainish-fed-in-${dstr}-$$-${RANDOM}.pqc.json"
            if _ms_fed_engine "$py" "$fed_py" seal --machine "$_MS_SELF" --peer "$peer" --in "$f" --out "$l_env" --date "$dstr" --repo-name "$repo_name" && \
               scp -q -o BatchMode=yes -o ConnectTimeout=10 "$l_env" "${host}:${r_env}" 2>/dev/null; then
                if _ms_remote "$host" "$r_py '${r_fed_py}' open --machine '${peer}' --peer '${_MS_SELF}' --in '${r_env}' --dest '${peer_fed}/${fname}' --template '${r_fed_tpl}'" >/dev/null 2>&1; then
                    synced=$((synced + 1))
                else
                    _ms_remote "$host" "$(_ms_rm_cmd "$r_env")" >/dev/null 2>&1 || true
                    _ms_err "federation CoD: peer ${peer} rejected PQC envelope for ${fname}"
                    rm -rf "$tmp_dir"
                    return 1
                fi
                _ms_remote "$host" "$(_ms_rm_cmd "$r_env")" >/dev/null 2>&1 || true
            fi
        done
    fi

    rm -rf "$tmp_dir"
    (( synced > 0 )) && _ms_info "federation CoD (PQC ML-KEM-768+ML-DSA-65): synced ${synced} read-only envelope(s) with ${peer}"
    return 0
}

# ── reporting ────────────────────────────────────────────────────────────────

_ms_report_peer() { # repo peer
    local repo="$1" peer="$2" n=0 s sha subject ahead
    n="$(git -C "$repo" for-each-ref --format='%(refname)' "refs/remotes/${peer}/" 2>/dev/null | wc -l | tr -d ' ')"
    _ms_quiet && return 0
    printf '  %b%s%b — %s branch ref(s)\n' "${BRIGHT_CYAN:-}" "$peer" "${RESET:-}" "$n"
    while IFS=$'\t' read -r sha subject; do
        [[ -n "$sha" ]] || continue
        ahead="$(git -C "$repo" rev-list --count "HEAD..${sha}" 2>/dev/null || echo 0)"
        printf '      %s  %s  (+%s not here)\n' "${sha:0:8}" "$subject" "$ahead"
    done < <(git -C "$repo" for-each-ref --format='%(objectname)%09%(refname:short)' "refs/remotes/${peer}/" 2>/dev/null)
    while IFS=$'\t' read -r sha subject; do
        [[ -n "$sha" ]] || continue
        printf '      wip %s  %s\n' "${sha:0:8}" "$subject"
    done < <(git -C "$repo" for-each-ref --format='%(objectname)%09%(contents:subject)' "refs/machine-sync/${peer}/" 2>/dev/null)
}

_ms_json_str() { local s="$1"; s="${s//\\/\\\\}"; s="${s//\"/\\\"}"; printf '"%s"' "$s"; }

# ── entry point ──────────────────────────────────────────────────────────────

machine_sync() {
    local repo="" json=false dry=false status=false min_ram=0 kind_filter="" all_linked=false linked_only=false
    local make_branches=false do_latest=false do_doctor=false
    local -a explicit=() overrides=()
    local a

    while (( $# )); do
        case "$1" in
            --repo)        repo="${2:-}";        shift 2 ;;
            --as)          _MS_AS="${2:-}";      shift 2 ;;
            --machine)     explicit+=("${2:-}"); shift 2 ;;
            --peer-path)   overrides+=("${2:-}"); shift 2 ;;
            --min-ram)     min_ram="${2:-0}";    shift 2 ;;
            --kind)        kind_filter="${2:-}"; shift 2 ;;
            --machines-file) AINISH_MACHINES_FILE="${2:-}"; shift 2 ;;
            --ff-peers)    _MS_FF_PEERS=true;     shift ;;
            --auto-commit) _MS_AUTO_COMMIT=true;   shift ;;
            --no-auto-commit) _MS_AUTO_COMMIT=false; shift ;;
            --include-automations) _MS_AUTOMATIONS=true; shift ;;
            --no-include-automations) _MS_AUTOMATIONS=false; shift ;;
            --no-ff-peers) _MS_FF_PEERS=false;    shift ;;
            --bootstrap)   _MS_BOOTSTRAP=true;    shift ;;
            --full-bundle) _MS_FULL_BUNDLE=true;  shift ;;
            --push)        _MS_DIRECTION="push";  shift ;;
            --pull)        _MS_DIRECTION="pull";  shift ;;
            --both)        _MS_DIRECTION="both";  shift ;;
            --status)      status=true;           shift ;;
            --dry-run)     dry=true;              shift ;;
            --json)        json=true;             shift ;;
            --quiet)       _MS_QUIET=true;        shift ;;
            --all)         all_linked=true;       shift ;;
            --linked-only) linked_only=true;      shift ;;
            --branches)    make_branches=true;    shift ;;
            --latest)      do_latest=true;        shift ;;
            --doctor)      do_doctor=true;        shift ;;
            --links-file)  AINISH_LINKS_FILE="${2:-}"; shift 2 ;;
            -h|--help)     _ms_usage; return 0 ;;
            -*)            _ms_err "unknown option: $1 (try --machine-sync --help)"; return 1 ;;
            *)             [[ -z "$repo" ]] && repo="$1"; shift ;;
        esac
    done

    _MS_JSON="$json"

    if [[ "$do_doctor" == "true" ]]; then
        _ms_doctor
        return $?
    fi

    # `--all` fans out over every repo linked on this machine. It runs each repo in a subshell so one
    # unreachable peer or one broken repo cannot abort the rest, and it refuses to guess a repo when
    # the links file is empty — "nothing linked" must not read as "everything synced".
    if [[ "$all_linked" == "true" ]]; then
        local links_file="${AINISH_LINKS_FILE:-$HOME/.config/ainish-coder/links.txt}"
        if [[ ! -f "$links_file" ]] || ! grep -qv '^[[:space:]]*\(#\|$\)' "$links_file" 2>/dev/null; then
            _ms_err "no links recorded in $links_file (create one with --machine-link)"
            return 1
        fi
        local -a linked_repos=()
        local ln lr
        while IFS= read -r ln || [[ -n "$ln" ]]; do
            [[ "$ln" != \#* && "$ln" == *"|"* ]] || continue
            lr="${ln%%|*}"
            lr="$(printf '%s' "$lr" | sed 's/[[:space:]]*$//')"
            [[ -d "$lr" ]] || { _ms_err "linked repo is gone: $lr"; continue; }
            _ms_in_list "$lr" ${linked_repos[@]+"${linked_repos[@]}"} || linked_repos+=("$lr")
        done < "$links_file"
        if (( ${#linked_repos[@]} == 0 )); then
            _ms_err "no usable linked repos in $links_file"
            return 1
        fi
        local failed=0 lrepo
        for lrepo in "${linked_repos[@]}"; do
            # Run each repo in a true subshell so _MS_* globals never leak across repos, and forward
            # every caller flag faithfully (never dropping --branches, --latest, --linked-only, etc.).
            local -a sub=(--repo "$lrepo")
            [[ "$json" == "true" ]] && sub+=(--json)
            [[ "$status" == "true" ]] && sub+=(--status)
            [[ "$dry" == "true" ]] && sub+=(--dry-run)
            [[ "$make_branches" == "true" ]] && sub+=(--branches)
            [[ "$do_latest" == "true" ]] && sub+=(--latest)
            [[ "$linked_only" == "true" ]] && sub+=(--linked-only)
            [[ "$_MS_QUIET" == "true" ]] && sub+=(--quiet)
            [[ "$_MS_AUTO_COMMIT" == "true" ]] && sub+=(--auto-commit) || sub+=(--no-auto-commit)
            [[ "$_MS_BOOTSTRAP" == "true" ]] && sub+=(--bootstrap)
            [[ "$_MS_FULL_BUNDLE" == "true" ]] && sub+=(--full-bundle)
            [[ "${_MS_AUTOMATIONS:-false}" == "true" ]] && sub+=(--include-automations)
            (( min_ram > 0 )) && sub+=(--min-ram "$min_ram")
            [[ -n "$kind_filter" ]] && sub+=(--kind "$kind_filter")
            [[ -n "${_MS_AS:-}" ]] && sub+=(--as "$_MS_AS")
            [[ -n "${AINISH_MACHINES_FILE:-}" ]] && sub+=(--machines-file "$AINISH_MACHINES_FILE")
            [[ -n "${AINISH_LINKS_FILE:-}" ]] && sub+=(--links-file "$AINISH_LINKS_FILE")
            sub+=(--"$_MS_DIRECTION")
            [[ "$_MS_FF_PEERS" == "true" ]] && sub+=(--ff-peers) || sub+=(--no-ff-peers)
            (( ${#explicit[@]} > 0 )) && { local e0; for e0 in "${explicit[@]}"; do sub+=(--machine "$e0"); done; }
            ( machine_sync "${sub[@]}" ) || failed=$((failed + 1))
        done
        (( failed == 0 )) || { _ms_err "$failed linked repo(s) failed"; return 1; }
        return 0
    fi

    [[ -n "$repo" ]] || repo="$(pwd)"
    if ! git -C "$repo" rev-parse --git-dir >/dev/null 2>&1; then
        _ms_err "not a git repository: $repo"
        return 1
    fi
    repo="$(git -C "$repo" rev-parse --show-toplevel 2>/dev/null)"

    if ! _ms_load_registry "$AINISH_MACHINES_FILE"; then
        _ms_err "no machine registry at $AINISH_MACHINES_FILE"
        _ms_info "Create it with one line per machine, for example:"
        _ms_info "  $( _ms_kind )-$(_ms_ram_gb)gb=self"
        _ms_info "  windows-128gb=windows-128gb:D:/Code"
        return 1
    fi

    _MS_SELF="$(_ms_self_name)"
    local repo_name
    repo_name="$(basename "$repo")"

    # Which peers does this run cover?
    local -a peer_names=() peer_specs=()
    # Checkout identities already synced this run. Two registry entries can be one working tree
    # (a Windows path and its WSL view of the same NTFS volume), and syncing it twice both
    # double-counts the machine and doubles the transfer.
    local -a _seen_checkouts=()
    local i name spec
    for i in "${!_MS_NAMES[@]}"; do
        name="${_MS_NAMES[$i]}"
        spec="${_MS_SPECS[$i]}"
        [[ "$name" == "$_MS_SELF" ]] && continue
        if (( ${#explicit[@]} > 0 )); then
            local want=false e
            for e in "${explicit[@]}"; do [[ "$e" == "$name" ]] && want=true; done
            [[ "$want" == "true" ]] || continue
        fi
        if [[ -n "$kind_filter" && "${name%%-*}" != "$kind_filter" ]]; then continue; fi
        # --linked-only restricts the run to peers this repo is actually linked to. The git hook uses
        # it: a commit in one repo must not push that repo to every machine in the registry, only to
        # the machines the operator linked it to.
        if [[ "$linked_only" == "true" ]]; then
            [[ -n "$(_ms_linked_path "$repo" "$name")" ]] || continue
        fi
        local ram
        ram="$(_ms_name_ram "$name")"
        if (( min_ram > 0 )); then
            if [[ -z "$ram" ]] || (( ram < min_ram )); then continue; fi
        fi
        peer_names+=("$name")
        peer_specs+=("$spec")
    done

    if (( ${#peer_names[@]} == 0 )); then
        _ms_err "no peers selected (registry: $AINISH_MACHINES_FILE)"
        return 1
    fi

    # Publish what the helpers need. `_ms_latest` asks peers directly, so it must see the same
    # selection and overrides this run resolved rather than re-deriving them.
    _MS_PEER_SELECTED=("${peer_names[@]}")
    _MS_PEER_SELECTED_SPECS=("${peer_specs[@]}")
    _MS_OVERRIDES=(${overrides[@]+"${overrides[@]}"})

    # `--latest` is a read-only report and answers a question about every peer, so it runs before any
    # snapshot, bundle, or peer mutation.
    if [[ "$do_latest" == "true" ]]; then
        _ms_latest "$repo"
        return $?
    fi

    if ! _ms_quiet; then
        _ms_head "machine-sync — $repo_name on $_MS_SELF"
        printf '  repo:     %s\n' "$repo"
        printf '  peers:    %s\n' "${peer_names[*]}"
        printf '  direction:%s\n' "$_MS_DIRECTION"
    fi

    # Snapshot uncommitted work once, so every peer receives the same commit.
    local branch self_ref wip_state="clean"
    branch="$(git -C "$repo" rev-parse --abbrev-ref HEAD 2>/dev/null || echo "detached")"
    [[ "$branch" == "HEAD" ]] && branch="detached-$(git -C "$repo" rev-parse --short HEAD 2>/dev/null)"
    self_ref="refs/machine-sync/${_MS_SELF}/${branch}"
    if [[ "$dry" == "true" ]]; then
        if [[ -n "$(git -C "$repo" status --porcelain 2>/dev/null)" ]]; then wip_state="uncommitted work present"; fi
    else
        local snap rc=0
        # Fire-and-forget: an edit that only exists in a working tree is one disk failure from gone,
        # and "commit first, then sync" is the step both operators and agents skip. Committing makes
        # the work a normal commit the peer fast-forwards onto; the snapshot below stays as the
        # safety net for anyone who does not want history touched.
        if [[ "$_MS_AUTO_COMMIT" == "true" ]] && [[ -n "$(git -C "$repo" status --porcelain 2>/dev/null)" ]]; then
            # The message names what changed. A bare "wip(<machine>)" repeated a dozen times is
            # unreadable in `git log`, and this history is published: the subject stays scannable and
            # the body carries the paths. The commit is still ONE commit per synced burst.
            #
            # Squashing these later is deliberately refused: `merge-base --is-ancestor` decides every
            # fast-forward and `--latest` attributes branches by SHA, so rewriting a delivered commit
            # would leave each peer with a tip that no longer exists in its own history.
            local _ac_paths _ac_count
            _ac_paths="$(git -C "$repo" status --porcelain 2>/dev/null | awk '{print $2}' | head -10)"
            _ac_count="$(git -C "$repo" status --porcelain 2>/dev/null | wc -l | tr -d ' ')"
            local _ac_msg
            # MACHINE IDENTITY, not the operator's. `git commit` with no `-c user.*` inherits whatever
            # the operator has configured, so every unattended cycle authored commits as them — which
            # AGENTS.md rule 4 forbids. The contract's permitted form for forced authorship is
            # `Nanoboozhoo embodied by: {machine}`.
            _ac_machine="$(hostname -s 2>/dev/null || echo machine)"
            _ac_name="Nanoboozhoo embodied by: ${_ac_machine}"
            _ac_email="$(git -C "$repo" config --get user.email 2>/dev/null || echo 'nanoboozhoo@localhost')"
            _ac_msg="wip(${_ac_machine}): synced by --auto-commit"$'\n\n'"changed ${_ac_count} path(s):"$'\n'"${_ac_paths}"
            (( _ac_count > 10 )) && _ac_msg="${_ac_msg}"$'\n'"... and $((_ac_count - 10)) more"
            if git -C "$repo" add -A 2>/dev/null && \
               git -C "$repo" -c "user.name=${_ac_name}" -c "user.email=${_ac_email}" \
                   commit -q -m "$_ac_msg" 2>/dev/null; then
                _ms_ok "committed working-tree edits on $(git -C "$repo" rev-parse --abbrev-ref HEAD) as ${_ac_name}"
            else
                _ms_err "auto-commit failed; the snapshot below still carries the work"
            fi
        fi
        snap="$(_ms_wip_snapshot "$repo" "$branch" "$self_ref")" || rc=$?
        case "$rc" in
            0) wip_state="snapshot $snap" ;;
            3) wip_state="clean"; _ms_drop_stale_snapshot "" "$repo" "$self_ref" ;;
            *) wip_state="snapshot FAILED"; _ms_err "could not snapshot the working tree; nothing leaves this machine" ;;
        esac
        # Also snapshot uncommitted work inside active linked worktrees so parallel agent worktrees
        # cross to peers on `refs/machine-sync/<self>/<wt-branch>` without disturbing those worktrees.
        if [[ "$rc" != "1" ]]; then
            local wt_path wt_br wt_ref wt_snap wt_rc wt_snaps=0
            while IFS=$'\t' read -r wt_path wt_br; do
                [[ -n "$wt_path" && -n "$wt_br" ]] || continue
                wt_ref="refs/machine-sync/${_MS_SELF}/${wt_br}"
                wt_rc=0
                wt_snap="$(_ms_wip_snapshot "$wt_path" "$wt_br" "$wt_ref")" || wt_rc=$?
                if (( wt_rc == 0 )); then
                    wt_snaps=$((wt_snaps + 1))
                elif (( wt_rc == 3 )); then
                    _ms_drop_stale_snapshot "" "$repo" "$wt_ref"
                fi
            done < <(_ms_worktree_entries "$repo")
            if (( wt_snaps > 0 )); then
                wip_state="${wip_state} (+${wt_snaps} worktree snapshot(s))"
            fi
        fi
        if ! _ms_quiet; then
            printf '  wip:      %s\n' "$wip_state"
        fi
        [[ "$rc" == "1" ]] && return 1
    fi

    local -a failures=()
    local bundle
    bundle="$(mktemp "${TMPDIR:-/tmp}/ainish-ms-bundle.XXXXXX" 2>/dev/null)" || { _ms_err "mktemp failed"; return 1; }
    rm -f "$bundle"

    if [[ "$status" != "true" && "$dry" != "true" && "$_MS_DIRECTION" != "pull" ]]; then
        if ! _ms_quiet; then printf '  bundling…\n'; fi
        local brc=0
        _ms_bundle_create "$repo" "$bundle" || brc=$?
        case "$brc" in
            3) bundle="" ;;
            0) : ;;
            *) _ms_err "bundle creation failed"; rm -f "$bundle"; return 1 ;;
        esac
    fi

    local k
    for k in "${!peer_names[@]}"; do
        name="${peer_names[$k]}"
        spec="${peer_specs[$k]}"

        if ! _ms_parse_spec "$spec"; then
            failures+=("$name")
            continue
        fi

        local host="" path=""
        host="$_P_HOST"
        if [[ "$_P_LOCAL" == "true" && -z "$_P_ROOT" ]]; then
            _ms_skip "$name — self entry with no root; nothing to sync"
            continue
        fi
        # An explicit --peer-path wins; then a recorded link; last, the name-based guess. The links
        # file is what makes "link this repo to that machine" a one-time statement — without it the
        # guess is `<peer code root>/<repo name>`, wrong whenever two machines keep the repo in
        # different trees.
        path="$(_ms_override_for "$name")"
        local path_from=""
        if [[ -z "$path" ]]; then
            path="$(_ms_linked_path "$repo" "$name")"
            [[ -n "$path" ]] && path_from="link"
        fi
        if [[ -z "$path" ]]; then
            path="${_P_ROOT%/}/${repo_name}"
            path_from="code root"
        fi

        if [[ "$json" != "true" && "$_MS_QUIET" != "true" ]]; then
            printf '\n%b%s%b  (%s%s)\n' "${BRIGHT_CYAN:-}" "$name" "${RESET:-}" \
                "$([[ -n "$host" ]] && echo "ssh $host" || echo local):$path"
            [[ -n "$path_from" && "$path_from" != "code root" ]] && _ms_info "path from $path_from"
        fi

        # De-duplicate by checkout identity, not by name. Only meaningful for peers that answer;
        # an unreachable peer keeps its own slot so its failure is still reported.
        if _ms_peer_reachable "$host" "$path"; then
            local _ck
            _ck="$(_ms_checkout_id "$host" "$path")"
            local _prev _same=""
            for _prev in ${_seen_checkouts[@]+"${_seen_checkouts[@]}"}; do
                if [[ "${_prev%%|*}" == "$_ck" ]]; then _same="${_prev#*|}"; break; fi
            done
            if [[ -n "$_same" ]]; then
                _ms_skip "$name — same checkout as $_same ($_ck); syncing once"
                _ms_report_peer "$repo" "$name"
                continue
            fi
            _seen_checkouts+=("${_ck}|${name}")
        fi

        if [[ "$status" == "true" ]]; then
            _ms_report_peer "$repo" "$name"
            continue
        fi

        if [[ "$dry" == "true" ]]; then
            if _ms_peer_reachable "$host" "$path"; then
                local _fc_branch
                _fc_branch="$(git -C "$repo" rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
                _ms_peer_forecast "$host" "$path" "$_fc_branch"
            else
                _ms_skip "dry-run — peer unreachable at $path; nothing would cross"
            fi
            _ms_skip "dry-run — would sync $_MS_DIRECTION with $path"
            continue
        fi

        local _probe_rc=0
        _ms_probe_peer "$host" "$path" || _probe_rc=$?
        if (( _probe_rc == 2 )) && [[ "$_MS_BOOTSTRAP" == "true" ]]; then
            # Fresh peer / cloud compute node: clone from our bundle on first sync.
            if [[ -z "$bundle" || ! -f "$bundle" ]]; then
                _ms_bundle_create "$repo" "$bundle" || true
            fi
            if _ms_bootstrap_peer "$host" "$path" "$name" "$bundle" "$branch"; then
                _probe_rc=0
            else
                failures+=("$name")
                continue
            fi
        fi
        if (( _probe_rc != 0 )); then
            if (( _probe_rc == 2 )); then
                _ms_err "$name — SSH reachable, no git repository at $path (re-run with --bootstrap to initialize it, or link the actual path with: ainish-coder --machine-link \"$repo\" --peer $name --peer-path <remote-path>)"
            else
                _ms_err "$name — SSH unreachable or transport failed (host: ${host:-local}, path: $path)"
            fi
            failures+=("$name")
            continue
        fi

        # Start optimistic per direction: a direction that was not requested cannot fail.
        local sent=true recv=true
        if [[ "$_MS_DIRECTION" == "push" || "$_MS_DIRECTION" == "both" ]]; then
            if [[ -n "$bundle" ]]; then
                if _ms_push "$repo" "$host" "$path" "$name" "$bundle"; then sent=true; else sent=false; fi
            else
                sent=true   # nothing to send
            fi
        fi
        if [[ "$_MS_DIRECTION" == "pull" || "$_MS_DIRECTION" == "both" ]]; then
            local prc=0
            _ms_pull "$repo" "$host" "$path" "$name" "$bundle" || prc=$?
            case "$prc" in
                0|3) recv=true ;;
                *) recv=false ;;
            esac
        fi

        if [[ "$_MS_FF_PEERS" == "true" && "$sent" == "true" && ( "$_MS_DIRECTION" == "push" || "$_MS_DIRECTION" == "both" ) ]]; then
            _ms_fast_forward_peer "$host" "$path" "$branch"
        fi
        if [[ "$_MS_FF_PEERS" == "true" && "$recv" == "true" && ( "$_MS_DIRECTION" == "pull" || "$_MS_DIRECTION" == "both" ) ]]; then
            _ms_fast_forward_local "$repo" "$name" "$branch"
        fi

        # Turn delivered refs into real branches symmetrically on BOTH sides:
        #   - push: materialise our branches on the peer
        #   - pull: materialise peer branches locally from refs/remotes/<peer>/*
        if [[ "$make_branches" == "true" && "$sent" == "true" && ( "$_MS_DIRECTION" == "push" || "$_MS_DIRECTION" == "both" ) ]]; then
            _ms_materialize_branches "$repo" "$host" "$path" "$name"
        fi
        if [[ "$make_branches" == "true" && "$recv" == "true" && ( "$_MS_DIRECTION" == "pull" || "$_MS_DIRECTION" == "both" ) ]]; then
            _ms_materialize_local_branches "$repo" "$name"
        fi

        # Exchange gitignored, agent-read-only `.agents/federation/{date}.md` CoD ledgers inside
        # PQC envelopes (ML-KEM-768 + ML-DSA-65 + AES-256-GCM; fails closed on fingerprint mismatch).
        if [[ "$sent" == "true" && "$recv" == "true" ]]; then
            if ! _ms_sync_federation "$repo" "$host" "$path" "$name" "$_MS_DIRECTION" "$_P_ROOT"; then
                sent=false
            fi
        fi

        if [[ "$sent" == "true" && "$recv" == "true" ]]; then
            _ms_ok "$name synced"
            if [[ "$make_branches" == "true" && -n "$_MS_MAT_CREATED" ]]; then
                local _mb
                while IFS= read -r _mb; do
                    [[ -n "$_mb" ]] && _ms_info "  branch created on $name: $_mb"
                done <<< "$_MS_MAT_CREATED"
            fi
            if [[ "$make_branches" == "true" && -n "$_MS_MAT_DIVERGED" ]]; then
                _ms_skip "$name — diverged branches left untouched (see above); merge them by hand"
            fi
            if [[ "$make_branches" == "true" && -n "$_MS_MAT_LOCAL_DIVERGED" ]]; then
                _ms_skip "local — diverged branches from $name left untouched (see above); merge them by hand"
            fi
            _ms_report_peer "$repo" "$name"
            [[ -f "${repo}/bin/ainish-coder" ]] && _ms_smoke_peer "$host" "$path" "$name"
        else
            _ms_err "$name — sync failed (sent=$sent received=$recv)"
            failures+=("$name")
        fi
    done

    if [[ "$json" == "true" ]]; then
        printf '{"repo":%s,"self":%s,"direction":%s,"wip":%s,"peers":[' \
            "$(_ms_json_str "$repo")" "$(_ms_json_str "$_MS_SELF")" \
            "$(_ms_json_str "$_MS_DIRECTION")" "$(_ms_json_str "$wip_state")"
        local first=true p
        for p in "${peer_names[@]}"; do
            [[ "$first" == "true" ]] || printf ','
            first=false
            printf '{"name":%s,"ram_gb":%s,"ok":%s}' "$(_ms_json_str "$p")" \
                "$( [ -n "$(_ms_name_ram "$p")" ] && printf '%s' "$(_ms_name_ram "$p")" || printf 'null')" \
                "$( _ms_in_list "$p" "${failures[@]:-}" && printf false || printf true )"
        done
        printf ']}\n'
    fi

    rm -f "$bundle"
    if (( ${#failures[@]} > 0 )); then
        _ms_err "failed peers: ${failures[*]}"
        return 1
    fi
    return 0
}

# _ms_smoke_peer <host> <path> <name> — prove the peer can EXECUTE what it just received.
#
# Delivering a ref is not delivering a working project: a peer can hold the right commits and still
# be unable to run them (stale binary, missing toolchain, wrong architecture). This runs a bounded,
# read-only probe on the peer and reports it per machine.
#
# It never fails the sync. A peer that cannot answer is reported as "unverified", not as failed
# delivery — a missing toolchain on one machine must not read as a broken federation.
_ms_smoke_peer() {
    local host="$1" path="$2" name="$3"

    local root
    root="$(_ms_remote "$host" "git -C '$path' rev-parse --show-toplevel" 2>/dev/null | tr -d '\r\n' || true)"
    [[ -n "$root" ]] || { _ms_info "smoke: $name — no checkout found (unverified)"; return 0; }

    # Pick the launcher the PEER can actually execute. Local runs execute inside this bash session, so
    # invoking `cmd /c` under MSYS2 would rewrite `/c` and hang in an interactive cmd prompt.
    local cli="" win_root
    if [[ -z "$host" ]]; then
        if [[ ! -f "${root%/}/bin/ainish-coder" ]]; then
            _ms_info "smoke: $name — no ainish-coder CLI in checkout (unverified)"
            return 0
        fi
        cli="bash '${root%/}/bin/ainish-coder'"
    else
        case "$root" in
            [A-Za-z]:[\\/]*)
                win_root="$(printf '%s' "$root" | tr '/' '\\')"
                cli="cmd /c \"${win_root}\\bin\\ainish-coder.cmd\""
                ;;
            *)
                cli="'${root%/}/bin/ainish-coder'"
                ;;
        esac
    fi

    local version="" rules=""
    # `|| true` on every probe: the caller runs under `set -e`, and a peer whose launcher is missing
    # (exit 127), not executable, or absent must read as "unverified" — which is what this function
    # promises — rather than aborting a sync that already delivered its refs.
    version="$(_ms_remote "$host" "$cli --version" 2>/dev/null | tr -d '\r' | head -1 || true)"
    rules="$(_ms_remote "$host" "$cli --rules-status --json" 2>/dev/null | tr -d '\r' | head -c 120 || true)"

    # --plan-check is only meaningful inside a git repo with a plan; a non-zero rc is a real answer,
    # not a transport failure, so the probe reports the code rather than judging it. The exit status
    # comes from ssh itself — putting `>/dev/null` in the remote command would be a syntax error
    # under PowerShell, which is the login shell on a Windows peer.
    local plan="" plan_rc=0
    _ms_remote "$host" "$cli --plan-check ." >/dev/null 2>&1 || plan_rc=$?
    plan="$plan_rc"

    local verdict="unverified"
    if [[ -n "$version" ]]; then
        verdict="ok"
        [[ -n "$plan" ]] && verdict="ok (plan-check rc=$plan)"
    fi

    _ms_info "smoke: $name — $verdict"
    [[ -n "$version" ]] && _ms_info "        version: $(printf '%s' "$version" | tr -d '\n' | cut -c1-70)"
    [[ -n "$rules" ]] && _ms_info "        rules-status: $(printf '%s' "$rules" | tr -d '\n' | cut -c1-70)"
    return 0
}

_ms_override_for() { # name -> the override value, empty when absent
    local n="$1" ov
    # _MS_OVERRIDES mirrors the caller's local `overrides` so helpers (notably _ms_latest) can resolve
    # a peer path without every one of them taking the array as a parameter.
    for ov in "${_MS_OVERRIDES[@]:-}" ${overrides[@]+"${overrides[@]}"}; do
        [[ -z "$ov" ]] && continue
        [[ "${ov%%=*}" == "$n" ]] && { printf '%s\n' "${ov#*=}"; return 0; }
    done
    printf '\n'
}

_ms_in_list() { # needle haystack...
    local needle="$1"; shift
    local x
    for x in "$@"; do [[ "$x" == "$needle" ]] && return 0; done
    return 1
}

# _ms_linked_path <repo> <peer> — the peer path recorded by `--machine-link`, empty when unlinked.
#
# Reads the links registry directly rather than calling into machine_link.sh: sync must work on a
# machine whose links file was copied over, and on one where only this file is loaded.
_ms_linked_path() {
    local repo="$1" peer="$2"
    local links_file="${AINISH_LINKS_FILE:-$HOME/.config/ainish-coder/links.txt}"
    [[ -f "$links_file" ]] || return 0
    local repo_posix=""
    repo_posix="$( (cd -P "$repo" 2>/dev/null && pwd) || printf '%s' "$repo" )"
    local line r p path r_posix
    while IFS= read -r line || [[ -n "$line" ]]; do
        [[ "$line" != \#* && "$line" == *"|"* ]] || continue
        IFS='|' read -r r p path <<< "$line"
        r="$(printf '%s' "$r" | sed 's/[[:space:]]*$//')"
        p="$(printf '%s' "$p" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
        path="$(printf '%s' "$path" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
        [[ "$p" == "$peer" ]] || continue
        if [[ "$r" == "$repo" || "$r" == "$repo_posix" ]]; then
            printf '%s\n' "$path"
            return 0
        fi
        if [[ -d "$r" ]]; then
            r_posix="$( (cd -P "$r" 2>/dev/null && pwd) || true )"
            if [[ -n "$r_posix" && "$r_posix" == "$repo_posix" ]]; then
                printf '%s\n' "$path"
                return 0
            fi
        fi
    done < "$links_file"
    return 0
}
