# Task — Fix Windows/WSL Rules Sync and Enroll Selected Windows Fleet Repos

- date: 2026-12-30
- hour: 21
- status: done
- branch: fix/windows-rules-sync-stdin-and-paths
- plan: .agents/plans/2026-12-30-21-windows-rules-sync-and-fleet-enrollment.md
- merged_pr: https://github.com/nbiish/ainish-coder/pull/101
- merge_commit: 7f0d75c58

## Objective

Eliminate silent skips in Windows/WSL `--rules-sync --all` (fd-0 stdin drain, CRLF/no-EOF-newline lines, and Git Bash ↔ WSL `source_repo` path divergence), add regression coverage and signed SIM `P8`, and enroll the 13 operator-approved Windows `D:/Code` repositories into the rules tooling.

## Verification Receipts

- `bash -n src/deploy_rules_sync.sh && bash -n scripts/test-pqc-dist.sh`: PASS.
- `bash scripts/test-pqc-dist.sh`: **521/521 PASS** (including stdin-draining target 1 regression, Windows CRLF + missing EOF newline `targets.txt`, POSIX `/bin/sh` `resolve_src()` cross-env fallback, strict vs. hook mode, `UNREADABLE` permission-denied target diagnostics, and SHA-256 read-back confirming zero leak to host `targets.txt`).
- `python3 -m unittest discover -s src/context/tests -p 'test_*.py'`: **182/182 OK**.
- `python3 scripts/bench-context.py --compare-baseline .agents/rag/bench-baseline.json`: **9/9 recall=1.000**, **7/7 v2 probes PASS**, Pareto `verdict=pass`.
- `./bin/ainish-context sim-validate --require-signed --json`: `ok: true`, `ainish-rag/sim/v2`, 8 problems (`P1`–`P8`), `sim_md_current: true`, `signature_status: ok` (FIPS 204 ML-DSA-65).
- Windows 13-repo enrollment: running via `windows-128gb` Git Bash (`AInishinaabe`, `all-these-politicians-suck`, `CaiD`, `comfyui-orchestration`, `goal-first-trillion`, `inference-mastery`, `job-erator`, `lastadwall-dot-com`, `nbiish-static-cloudflare`, `tts-cli`, `webdork-mcp`, `lr-vision`, `up-to-code-mi-wexford-cadillac`).
