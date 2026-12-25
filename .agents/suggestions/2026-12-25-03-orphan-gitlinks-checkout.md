---
date: 2026-12-25
status: open
severity: medium
topic: orphan-gitlinks-checkout
---

# Orphan gitlinks break `actions/checkout` when `persist-credentials: false`

`git ls-files -s` shows 15 gitlinks under `seven-fires-prophecy-prompt-research/.scrolls-ceremony/repos/` with no matching `.gitmodules` URL. `actions/checkout` already warns on every job (`git submodule foreach` / `No url found for submodule path ...`). With `persist-credentials: false`, that warning becomes a hard checkout failure (`actions/checkout#1358`).

Plan 2 CI therefore keeps default persisted credentials and suppresses zizmor `artipacked` on those checkout steps. The durable fix is to restore `.gitmodules` URLs or drop the orphan gitlinks; that is outside this PR's license/CI merge path.
