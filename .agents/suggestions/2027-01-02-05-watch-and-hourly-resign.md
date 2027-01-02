# Suggestion — Follow-Up Background Daemon & Upstream License-Sync Hygiene

- date: 2027-01-02
- hour: 05
- status: open
- source: chore/single-source-iteration-and-sprawl-guards (Masters Council audit)

## Findings

1. **Upstream hardened `license-sync.yml` to `nbiish/license-for-all-works` (Master 8 Preserved Dissent):** This repository already ships the rolling `license-sync/canonical` workflow. The canonical source repo still creates timestamped `license-sync/$(date -u +%Y%m%d-%H%M%S)` branches. Per `critical.md` §7 and single-repo isolation, this needs a separate operator-approved PR in `nbiish/license-for-all-works`.
2. **Hourly `:50` job dirtying `.agents/canonical/AGENTS.sig`:** `src/agents_protection.sh` `snapshot_canonical_contract` parsed `AGENTS.md.sha256` with `tr -d '[:space:]'`, so `"<digest>  AGENTS.md"` never compared equal to the digest and every sync re-signed. The worktree fix uses `awk 'NR==1 {print $1}'`. Confirm after merge that an unchanged contract leaves `AGENTS.sig` untouched.
3. **`ai.nanoboozhoo.ainish-machine-watch` persistent retry errors (`watch.log`):**
   - Linked target `goal-first-trillion` is a valid git repo. Watcher `--auto-commit` currently fails closed because the staged pre-commit OpSec hook reports 4 `opsec-local-filesystem-path` findings in `STATE/opportunity-radar.csv`. Do not scrub that business CSV without operator consent; the operator must choose CSV path scrubbing or `.agents/no-watcher-autocommit`.
   - Federation CoD receive from `windows-128gb` still fails on this Mac's live `main` engine: truncated `2026-11-25.md` leaks the protocol example `### [<ISO-8601-UTC>] <machine>`, and `sender_stamp` raises `CLAIM-MISMATCH: header says <machine>`. The worktree parser drops that template and sanitizes non-canonical claim tokens. The live watcher keeps retrying until the fix is on the installed checkout.
