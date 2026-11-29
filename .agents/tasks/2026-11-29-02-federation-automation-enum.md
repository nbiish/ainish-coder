# Task: Show repo jobs + machine automations in `.agents/federation/`

- status: done — PR #40 open, CI green (5 pass / 1 skip), awaiting human approval to merge
- pr: https://github.com/nbiish/ainish-coder/pull/40
- scope: `src/automation_enum.py` (new), `src/federation_pqc.py`, `src/machine_sync.sh`,
  `src/templates/AGENTS.FEDERATION.md`, `bin/ainish-coder`, `src/help.sh`,
  `src/context/tests/test_automation_enum.py` (new), `src/context/tests/test_federation_pqc.py`,
  `scripts/test-machine-sync.sh`
- objective: `.agents/federation/` should show the repo-specific jobs from `.agents/jobs/` and
  the machine-wide cron/automation surface, synced BOTH across the local repo fleet like
  `--rules` AND across machines like `--machine-sync`, with a redacted-class-only grammar.
- branch: `feat/federation-automation-enum` (based on `fix/federation-scrub-hardening`)
- worktree: `/Users/nbiish/code/ainish-coder-wt-fedenum`
- plan: `.agents/plans/2026-11-29-02-federation-automation-enum.md`

## What changed

1. `dba2cdd3` **fix(federation): scrub hardening.** `_SENSITIVE_PATH_RE` was end-anchored and
   applied only at the generate-side call sites, so a RECEIVED peer entry naming `vault.pqc`,
   `*.key`, `tunnel.cred` or `lr-inference.token` merged into the OS-locked ledger verbatim.
   Now matched anywhere in text and routed through `scrub_text` (both directions). Added
   secret-flag / host:port / internal-hostname / IPv6 / URL patterns; the IPv6 pattern needs
   3+ colons so ISO-8601 entry stamps survive.
2. `25649edb` **feat(federation): enum-only automation census, opt-in.** New
   `src/automation_enum.py` enumerates launchd, in-app (hermes) cron, user crontab, git hooks
   and repo job frontmatter, and emits only closed-vocabulary class tokens. `- jobs:` joins
   the federation entry allowlist behind `validate_jobs_line`; a line that fails is DROPPED on
   send and on receive, never truncated. State blocks replace by (machine, UTC date); CoD
   event blocks keep union-append. `--include-automations`, default OFF, forwarded through the
   `--all` fan-out.
3. `605f9952` **feat(automations): local full-detail inventory.** `--automations-status`
   (`--json`, `--write`) — the operator's own view at
   `~/.config/ainish-coder/automations.local.json` (0600 in a 0700 dir, outside every repo so
   `git add -A` snapshots cannot carry it). Operational fields only; `prompt`, `last_failure`
   and chat/user ids are dropped.

## Verification (real results)

- `python3 -m unittest src.context.tests.test_federation_pqc src.context.tests.test_automation_enum`
  -> **26/26 OK** (baseline on `origin/main`: 3 tests).
- `bash scripts/test-machine-sync.sh` -> **100 passed, 0 failed** (baseline 89/0). New section
  19b proves between two hermetic peers: census absent by default; crosses the envelope when
  opted in; the peer-held file contains no label/path/vendor token; every `- jobs:` line
  validates; replace-by-key on re-run; ledger still OS-locked; CoD entries coexist.
- `bash scripts/test-pqc-dist.sh` -> 467 passed, **9 failed**, and the identical 9 fail on an
  untouched `origin/main` worktree (`git diff` of the failure sets is empty). Pre-existing,
  not caused by this branch.
- `bash -n` clean on `src/machine_sync.sh`, `bin/ainish-coder`, `src/help.sh`,
  `scripts/test-machine-sync.sh`.
- `--automations-status --write` on this host: 19 launchd + 7 in-app cron, 12.5 KB, `-rw-------`.

## Deliberately not done

- **No transmission to peers.** Building and verifying the code is local and reversible;
  pushing automation data to `windows-128gb` / `wsl-94gb` is irreversible and touches a remote.
  `--include-automations` is default-OFF for exactly this reason. First transmission needs the
  operator's word.
- **No sudo.** Root crontabs stay `root-cron=unknown` (an emitted sentinel, never silence).
- **No PR opened yet** — pending the adversarial review pass and the local-fleet leg.
- **Fleet leg not implemented.** `.agents/jobs/` is still seed-once in `bin/ainish-coder:312-325`
  and absent from `managed_paths`, so the measured drift (2 versions of `sync-fleet.md`, 12 of
  14 repos missing the `--context-digest` section) is unfixed.

## Findings that outlive this task (to be filed as suggestions)

- `test-pqc-dist.sh` has 9 **pre-existing** failures on `origin/main` (pair render, signed-vault
  refusal, pi roles in PRD, digest exclusion, retrieval questions). They predate this branch.
- `machine_sync.sh:1268` peer-side temp staging deletion is `|| true`; a failed delete is silent.
- `.agents/canonical/AGENTS.sig` re-signs (timestamp only; `sha256` of `AGENTS.md` unchanged)
  whenever a tool touches the contract in a worktree. Immutable-flagged; left untouched and
  unstaged rather than unlocked to "clean up".
- `ainish-coder` post-commit currently carries the IDENTITY GUARD block 13 times; the census
  surfaces this as `integrity-guard n=12`, which is how the duplication was noticed.

## First failure expected if this is wrong

A `- jobs:` line carrying a raw label or path survives the grammar and is signed and
union-merged into a peer's locked ledger, where it cannot be recalled. That is what
`validate_jobs_line` on both sides and the sealed-ledger leak probe exist to prevent.


## Adversarial review (23 findings, all addressed)

A four-lens review with per-finding adversarial verification raised 23 findings.
16 were confirmed by execution against a pinned commit; 2 were refuted because they
were already fixed in the worktree when verified; 5 more landed after the first pass.
Every one is addressed across commits `012dc5bf`, `8a924045`, `888c0940`, and the
hooksPath fix:

- **critical** — `- jobs:` bypassed `scrub_text`; a secret-shaped token (`record=sk-proj-…`)
  merged verbatim into the signed ledger. Now routed through `scrub_text`, vocabulary
  genuinely closed (sentinel enum, shared `is_safe_record_name` on send+receive,
  credential-shape and vendor-token rejection).
- **critical** — replace-by-key trusted the peer-supplied header, so a peer could
  overwrite another machine's census. Incoming state blocks are now bound to the
  authenticated sender; state requires an ISO timestamp; existing blocks are never
  filtered (a first attempt did and deleted the census it protected).
- **important** — `classify_domain` emitted `finance-private`, out of vocabulary, so
  the whole census raised and `machine_sync`'s `|| true` swallowed it, taking the
  root-cron sentinel with it. Aligned to `finance` + a `_vocab_check()` at import.
- **important** — vendor names (`cloudflared`, `localrouter`, …) reached peers as
  record names; now blocked on both sides.
- **important** — scrub over-matches corrupted real content (`--keychain flag`,
  `feat/my.home`, MAC addresses) while missing compressed IPv6 and bare
  `--db-password`. Fixed and locked with two-direction regression tests.
- **important** — a malformed plist crashed the whole census; empty launchd dir read
  as unreadable; `@reboot/@daily` crontab lines dropped silently; cron hour
  lists/steps mis-bucketed; `StartCalendarInterval` always daily; two IP-named
  machines collided on `<ip>`; header-only blocks grew the ledger; quoted/folded YAML
  degraded to unknown; `core.hooksPath` ignored.
- **minor** — dotted machine names scrubbed to `<host>`, collapsing identities.

## Local fleet leg ("syncs like --rules")

The fleet commit makes the five reference job files managed.
`bin/ainish-coder` repairs drift in `_template.md`, `llms.txt`,
`consolidate-record.md`, `learn-harness.md`, `sync-fleet.md` and leaves every other
job record seed-once, so a target's own jobs and the `goal-first-trillion` schema fork
survive. `deploy_rules_sync.sh` lists them in `managed_paths`, adds
`source_jobs_sha256` to the manifest and the refresher, widens
`_ainish_rules_refresher_needs_upgrade`, and fires the root hook on edits to those
five files only. Source and refresher digests are proven byte-identical.

## Final verification

- `python3 -m unittest test_federation_pqc test_automation_enum` -> 35/35 OK.
- `bash scripts/test-machine-sync.sh` -> 100 passed, 0 failed.
- `bash scripts/test-pqc-dist.sh` -> 474 passed; the 8 failures are the pre-existing
  batch on `origin/main` (verified by running the same proof on a clean worktree:
  identical failure set), none in jobs or managed code. 6 new jobs assertions pass.
- `bash -n` clean on all six shell surfaces.


## Merge precondition (do not skip)

The fork-protection fix and the hook widening are in the same branch, which is
correct — but the **installed** root hooks in the main checkout
(`/Users/nbiish/code/ainish-coder/.git/hooks/post-commit` and `post-merge`) still
carry the old regex with no `.agents/jobs` clause. A worktree cannot arm them: its
`.git` is a FILE, so `install_root_rules_sync_hook` returns early.

So after this PR merges, and **before** any `--rules-sync --all`, run once from the
main checkout:

    cd /Users/nbiish/code/ainish-coder && ./bin/ainish-coder --rules .

That arms the jobs clause in the hooks and performs the first fleet deploy. The
first fleet deploy is safe now because the copier checks provenance: verified against
the real 14-target fleet, 13 targets repair 18 genuinely stale files and
`goal-first-trillion` keeps all 5 of its forked files. Running `--rules-sync --all`
*before* that step, against a checkout that does not yet contain the fork guard,
would repair nothing (the guard is absent from the source that deploy reads only
once merged — but if any other machine has an older pull, do not sync from it).

Verify after arming:

    grep -c 'agents/jobs' .git/hooks/post-commit   # want >= 1
    ./bin/ainish-coder --rules-status              # gft should be STALE (fork) not overwritten

## Residual limitation

The refresher's staleness test hashes only the SOURCE. A target that locally drifts
a managed file is repaired when a source change triggers a deploy, not on
target-side change alone. Detecting target-side drift would re-deploy + re-sign a
fork on every hook forever, since POSIX sh cannot persist fork state. Documented at
the test site. A future version could record a per-target `jobs_managed: false`
opt-out in the manifest to make this explicit.


## Round 2 (2026-11-29): sender attribution — `7e9a4eda`

Follow-on from re-reading `open_envelope` before proceeding. Its comment promised a
"verified sender fingerprint" stamp on every received entry; **nothing wrote one**, and
`- pqc:` was an allowed line with no producer. A peer could put any machine name in an
entry header and the ledger recorded it under that name. The context engine surfaces the
newest block under the header's name as evidence, so this reached the next agent as
"machine X said…".

- Every received entry carries `- pqc: sender=<signer> sig=<fpr> of=<digest>`, plus a
  `CLAIM-MISMATCH` flag when the header names someone else. The engine renders a mismatch
  as `UNSIGNED-ATTRIBUTION: entry names X but was signed by Y`.
- Two positions: the impersonated machine **refuses** the entry (and a peer echoing my
  own entry back is dropped the same way); a bystander **keeps** it, stamped and flagged.
- The stamp is bound to its entry (`of=`), so one copied to another entry or written in
  by hand is discarded on every path, and is never forwarded under this host's signature.

**An unsafe attempt, reverted.** To let relayed entries keep an "origin" I first trusted
canonical-looking stamps from payload text. That let a peer forge an origin outright —
strictly worse than no stamp, because it carried a false attestation. Probed, confirmed,
reverted; the `of=` binding is what makes it safe instead.

**Three bugs visible only on the real sync path** (unit tests were green throughout):
the stamp validator demanded 17+ hex while fingerprints are exactly 16, so it rejected
every real identity; `split_federation_doc` parsed the protocol's own documented example
as an entry and cut the header on prose mentioning `</PROTOCOL>`; a stamped census block
stopped being recognised as state. The shell discards the engine's stderr, so all three
surfaced as the same message: "PQC verification failed".

### Verification (this round)

- 7 context modules: **229 tests, 1 failure** — the pre-existing `test_gate_ready`
  failure. `origin/main` baseline re-measured this round: 183 tests, the same failure.
- `bash scripts/test-machine-sync.sh` → **108 passed, 0 failed** (was 100/0).
  New 19c/19d prove over real envelopes: stamps cross the wire; an honest exchange flags
  nothing; own entries are never echoed back; the impersonated machine refuses; a
  bystander records + flags + does not misattribute; every stamp on both peers is
  canonical, single, and bound to its entry.
- `bash scripts/test-pqc-dist.sh` → 475 passed, the same 8 pre-existing failures.
- CI on `7e9a4eda`: 5 pass, 1 skip.

### Still true from round 1

`--include-automations` remains OFF; nothing has been transmitted to any peer. The
post-merge hook-arming step above still applies.
