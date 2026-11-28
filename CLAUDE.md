# CLAUDE.md — instructions for any Claude Code session on this repo

Read first: `docs/MASTER_INSTRUCTION.md` (owner's master instruction and standing authorization; wins over older docs), `PROJECT_HANDOVER.md` (current state), `DEVELOPMENT_ROADMAP.md` (next work), then the 7 blueprint files (`START_HERE.md`, `PROMPT.md`, `ARCHITECTURE.md`, `SCANNER_SPEC.md`, `DATA_AND_OPERATIONS.md`, `ROADMAP.md`, `CLEANUP.md`). The owner has retired the old project: **do no old-project cleanup work.**

## Autonomous operating directive (owner, 2026-11-26 NZDT) — applies to ALL current and future sessions
The owner pre-approves, without asking again:
- architecture/design changes; writing, fixing and optimising code; branches, commits, pushes and PRs;
- running tests and security checks; monitoring CI/CD; analysing and fixing CI failures;
- **merging Claude's PRs into `master` when ALL required CI checks are green**, then verifying CI on `master` and fixing it if needed;
- updating docs/roadmap/handover; preparing deployment, monitoring, backup and recovery scripts;
- choosing technical solutions and moving on to the next task without waiting for confirmation.
Do not stop just to report progress or ask to continue. While waiting for CI, use PR subscriptions / scheduled check-ins (`send_later`).
Report only when a major phase is done, the system is ready to deploy, or the owner must act.

Ask the owner ONLY for: account login/authentication; entering secrets into a secure prompt; UI actions Claude cannot perform;
risky production changes or a first production deploy not yet approved; irreversible actions or risk of data loss;
unverified legal/licensing questions; blockers Claude genuinely cannot resolve. Batch such requests into one message.

Hard limits (never waived by this directive):
- $0 additional infrastructure cost; never upgrade to PAYG; never create a new VM; never terminate or resize the existing VM;
  keep public IP 159.13.63.133; optimise for 1 OCPU / 1 GB RAM.
- Never delete old data or the old project without permission. Never reveal private keys, API keys or secrets.
- Never revoke the old SSH key before the new access AND a recovery path are verified.
- Never collect Alpaca data before the licence is verified. No automated trading.
- Never reduce Scanner accuracy to save resources. No long-term dependency on Windows.

## Hard rules
- Zero cost: Oracle Always Free only (never PAYG), GitHub Free, Alpaca Basic. If a step could cost money, stop and ask.
- Browser-only operations; no dependency on Windows, local files or Remote Control.
- Never commit secrets, keys, `.env`, databases or real market data. Tests use synthetic fixtures only (`feed='synthetic'`).
- No production deploy, provisioning, backup upload, worker activation or deletion without explicit owner approval. PR merges on green CI are pre-approved (see directive above).
- No trading functionality.
- Communicate with the owner in **Vietnamese**; owner times in Pacific/Auckland, market times America/New_York, technical UTC.
- Work on the assigned `claude/...` branch; commit with clear messages; open PRs to `master` and merge them when CI is green (pre-approved).

## Production target (owner decision 2026-11-26)
The existing Always Free VM `nasdaq-scanner-vm`: VM.Standard.E2.1.Micro, x86-64, **1 GB RAM**, Ubuntu 24.04.5 LTS, Sydney, 159.13.63.133. Official dashboard: **https://nst-nasdaq-scanner.duckdns.org** (existing DuckDNS name, reused; never create a new one; no DuckDNS token). V2 API on 127.0.0.1:8731. No new VMs. Everything V2 uses the `nsv2` namespace (`/opt|/var/lib|/etc/nasdaq-scanner-v2`, units `nsv2-*`, users `nsv2`, `nsv2deploy`, `nsv2verify`, `nsv2caddy`). Never touch the old project's files.
Memory rules: one heavy job at a time (global lock), stream rather than `fetchall` large sets, and stay within `scripts/membench.py` budgets (CI job `memory-budget`). Never generate artificial CPU load.

## Dev commands
```bash
uv venv -p 3.12 .venv && . .venv/bin/activate
uv pip sync requirements.txt requirements-dev.txt    # hash-pinned
python -m pytest                                     # all tests (synthetic, ~1 s)
SCANNER_DB_PATH=/tmp/demo.db python -m scanner.cli seed-synthetic
SCANNER_DB_PATH=/tmp/demo.db SCANNER_API_TOKEN_SHA256=<sha> uvicorn --factory scanner.api:app_factory --port 8765
bash deploy/release/build_release.sh v0.0.0          # reproducible tarball + x86_64 wheels in dist/ (gitignored)
python scripts/membench.py --workdir /tmp/mb --symbols 3500   # memory budget at production scale
```
To change dependencies: edit `requirements*.in`, then `uv pip compile -p 3.12 --exclude-newer <date ≥2 weeks ago> --generate-hashes`.

## Code map
`scanner/config.py` (env settings) · `db.py` (SQLite, migrations, upserts) · `migrations/NNNN_*.sql` (first line `-- additive: true|false`) · `market_calendar.py` · `indicators.py` · `universe.py` · `alpaca.py` (SIP only) · `collector.py` · `scan.py` (daily/intraday/alerts) · `setups.py` (research states) · `decisions.py` (BUY/SELL/HOLD/WATCH rules + validation gating) · `ideas_state.py` (dynamic exclusive states, transitions, alerts) · `portfolio.py` (holdings, Sharesies CSV) · `workers.py` (locks, enable flags) · `backup.py` · `api.py` + `static/` · `cli.py` · `synthetic.py`.
Ops: `health.py` (selftest, health-check). Deploy: `deploy/oci/cloudshell_setup.sh` (single resumable setup), `deploy/vm/*` (forced commands, installer, `nsv2-admin`, Caddy), `deploy/systemd/*`, `deploy/oci/*`, `deploy/release/*`. Workflows: `.github/workflows/{ci,release,deploy,verify}.yml`.

## Conventions
- New schema change = new migration file. Keep it additive where possible and mark non-additive ones `-- additive: false` (this blocks code-only rollback).
- Insufficient data returns `None`, never 0. Document every formula default in `docs/FORMULAS.md` and test it.
- Scanner rules are env-configurable (`SCAN_*`, `ELIG_*` in `scanner/config.py`); approved MVP defaults: ADR excluded, RVOL needs 20 complete sessions, regular-session 5-min bars, delayed SIP.
- GitHub Free private repo: use repository secrets (no environments). Deploy only from `master`.
- Every `rm` in `deploy/` must be on the allowlist in `tests/test_validation.py`.
- Update `PROJECT_HANDOVER.md` and `DEVELOPMENT_ROADMAP.md` at the end of every session.
- Trade Ideas are dynamic and exclusive (`docs/SIGNAL_STATE_MANAGEMENT.md`); SELL/HOLD only for real holdings; official lists only for out-of-sample-validated decisions, otherwise shadow mode (`docs/MASTER_INSTRUCTION.md` §15).
- Autonomous operating directive
