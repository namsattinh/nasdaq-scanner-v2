# Project handover — NASDAQ Scanner V2

_Last updated: 2026-11-25 ~18:30 NZDT (Pacific/Auckland) · branch `claude/adoring-planck-jfr8de`_

## Status summary
- **Milestone 1 (Scanner MVP code): done in development.** It has a collector, DB and migrations, scanner, API, dashboard, alerts, watchlist, monitoring status, and backup/restore. 79 deterministic tests pass on synthetic data (Python 3.12). A local browser smoke test passed: login, candidates, intraday, symbol chart, alerts, WebSocket, with no console errors.
- **Milestone 2 (CI/release): code written.** CI, gitleaks (passed locally, no leaks), a reproducible release build (verified locally), and an immutable Release workflow. CI has passed on GitHub: run 45552214998 had 79 tests, gitleaks, and a reproducible sha256 matching on two builds. The Release, Deploy and Verify workflows are `workflow_dispatch` only, so they show up in the Actions UI only after this branch is merged into the default branch `master`. That merge needs owner approval.
- **Milestone 3 (cloud): scripts written, nothing provisioned.** The OCI dry-run provisioning script, host setup, forced-command deploy and verify identities, and systemd units with timers (installed **disabled**) exist but have never been run against a VM.
- **Milestones 4–5:** not started. Production is **disabled**: `DEPLOY_ENABLED` is unset, and every worker defaults to disabled.

## Decisions taken (conservative defaults, changeable)
- SQLite single file on the VM, plus Caddy (auto-HTTPS on `<ip>.sslip.io` unless the owner has a domain).
- Rule-based exchange calendar, with Alpaca calendar overrides available.
- ADRs are excluded from "common stock" by default (`INCLUDE_ADR=false`).
- A daily RVOL baseline needs all 20 prior sessions; otherwise it is unavailable.
- 5-minute bars cover the regular session only.
- No Alpaca streaming: the dashboard WebSocket pushes a DB snapshot every 30 s, because Basic realtime is IEX-only and SIP is required.
- The API uses one bearer token, and only its SHA256 is stored on the server. API docs are disabled.
- Backups go to a private OCI bucket using instance principal. Upload is off until licence review and approval.

## Blockers / needs owner
1. Verify the free quotas and Alpaca data licence in the consoles (`docs/FREE_TIER_LIMITS.md` is UNVERIFIED because this session's network blocked the docs sites).
2. Approve OCI provisioning (Always Free only) and run the steps in `docs/RUNBOOK.md` §1–3 in Cloud Shell. This needs owner authentication and secret entry.
3. Approve the first release, deploy, and worker activation (separately).

## Evidence
- GitHub Actions CI run 45552214998 (commit 73bf818) passed every job.
- `python -m pytest` → 79 passed (2026-11-25).
- gitleaks v8.30.1 full-history scan → no leaks.
- `build_release.sh` produced identical SHA256 hashes on two builds.

## Not done yet
See `DEVELOPMENT_ROADMAP.md`.
