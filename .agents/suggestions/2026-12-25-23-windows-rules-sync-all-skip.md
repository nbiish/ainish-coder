# Windows `--rules-sync --all` skipped a live stale target

- date: 2026-12-25
- hour: 23
- status: open
- topic: rules-sync

On `windows-128gb`, after `ainish-coder` reached `056e87f87`, `ainish-coder --rules-sync --all` reported `2 checked` and left `/d/Code/lr-reasoning-policy` STALE. An explicit `ainish-coder --rules-sync /d/Code/lr-reasoning-policy` then made it CURRENT. `--all` should visit every live registry path, or name the skip reason.
