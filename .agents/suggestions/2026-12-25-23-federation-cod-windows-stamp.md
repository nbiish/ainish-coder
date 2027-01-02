# Federation CoD receive from windows-128gb fails closed on a non-canonical stamp

- date: 2026-12-25
- hour: 23
- status: open
- topic: federation

`ainish-coder --machine-sync --both` delivered git refs to `windows-128gb`, then failed closed while opening the peer CoD file:

```
federation CoD: failed opening 2026-11-25.md from windows-128gb: stamp is not canonical: '- pqc: sender=windows-128gb sig=0a5e85b1451dfd0e of=66cb622ffadb47c4 CLAIM-MISMATCH: header says <machine>'
```

Git sync and rules distribution still completed. The CoD ledger on this Mac did not ingest that Windows day file. Repair the Windows stamp or the receive-side parser; do not hand-edit `.agents/federation/`.

Worktree receive-side parser now drops the uninstantiated protocol example and sanitizes non-canonical claim tokens. Live `main` still fails closed. Close this finding after the parser fix is on the installed checkout and a watcher cycle reads back clean.
