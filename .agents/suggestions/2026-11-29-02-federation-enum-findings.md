# Findings from the federation automation-enum task (2026-11-29)

Outliving findings, one file for this topic. None is fixed by the task; each is
worth a decision on its own.

## 1. `scripts/test-pqc-dist.sh` has 8 pre-existing failures on `origin/main`

Verified by running the identical proof on a clean `origin/main` worktree: the
failure set is byte-identical with and without this branch. The failures:
`render names the pair`, `python engine refuses to clobber a SIGNED vault ledger`,
`prd documents the pi-backed roles`, `digests are excluded from the newest plan and
task`, three retrieval-question assertions, and `orientation parses both COMMS entry
delimiters`. Separately, one of nine observed failures (`pre-upgrade target without
source_mandatory_skills_sha256 is STALE`) is flaky — it failed on both trees in one
run and passed in another, so the count moves 8↔9 run to run.

These predate this branch and are not regression evidence for any later change, but
a suite with a moving baseline is not a gate. Worth fixing or quarantining.

## 2. `machine_sync.sh` peer-side temp cleanup is silent

The peer-side staging files (`ainish-fed-in/out-<date>-$$-$RANDOM.pqc.json`) are
removed with `|| true`, so a failed delete leaves ciphertext (not plaintext) on the
peer with no report. Low severity, but it violates "verify by reading back, never by
exit code". Worth a read-back assertion.

## 3. `.agents/canonical/AGENTS.sig` re-signs on any tool that touches the contract

Running `bin/ainish-coder` in a worktree rewrote `signed_at` and `signature` in
`.agents/canonical/AGENTS.sig` while `sha256` of `AGENTS.md` stayed `3adb0a73…`. The
file carries the immutable flag, so it cannot be restored without unlocking — i.e.
bypassing the control that protects it. It was left as the tooling wrote it and
never staged. If the receipt is meant to be stable across a mere re-sign, the
signature should cover content only (it does) and the timestamp should be out of
band; otherwise document that a re-sign dirties the worktree.

## 4. The IDENTITY GUARD hook block is duplicated 13× in the post-commit hook

The census surfaced it as `integrity-guard n=12` (one real block plus duplicates),
which is how it was noticed. Each duplicate runs `commit-identity-guard.sh` again on
every commit. A cumulative-append bug in the hook installer; the census makes it
visible but does not fix it.

## 5. `scope-class` now distinguishes `network-expose`, which is a mild topology hint

The review pushed back only lightly, but note it: an agent classified
`network-expose` tells a peer that *something* on this host listens. It does not say
what, where, or with what credentials, and it is one of four `SCOPE_CLASSES`. It is
retained because "what runs" is the operator-approved signal. If a stricter reading
of "never WHERE" is wanted, collapse `network-expose` into `user-session`.


## 6. `machine_sync.sh` discards the engine's stderr, so every failure reads "PQC verification failed"

`src/machine_sync.sh` invokes `federation_pqc.py seal|open` with `>/dev/null 2>&1` and
reports any non-zero exit as `federation CoD: PQC verification failed` (pull) / `peer
rejected PQC envelope` (push). During this task three unrelated defects — a stamp
validator that rejected real fingerprints, a parser bug, and a state-recognition bug —
all surfaced as that one sentence. Nothing in that message distinguishes a genuine
key mismatch (which deserves an operator's attention) from a programming error on our
own side (which deserves a traceback). Suggest: capture stderr to a 0600 temp file,
print the last line on failure, and keep the distinct wording for an actual signature
or fingerprint mismatch.

## 7. Federation fingerprints are `sha3:` + 16 hex; nothing states or tests that format

`_sha3_fpr` returns `"sha3:" + sha3_256(x)[:16]`. A validator written from the obvious
reading of "a fingerprint" (`sha3:<hex>`, any length) rejected every real identity while
passing unit tests, because freshly generated test keys happened to look fine to it. The
format is now pinned by `_FPR_RE` and one test, inside `federation_pqc.py`. If a second
consumer ever needs the format, export that constant rather than re-deriving it.
