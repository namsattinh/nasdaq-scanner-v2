# CLAUDE.md — instructions for any Claude Code session on this repo

Read first: `PROJECT_HANDOVER.md` (current state), `DEVELOPMENT_ROADMAP.md` (next work), then the 7 blueprint files (`START_HERE.md`, `PROMPT.md`, `ARCHITECTURE.md`, `SCANNER_SPEC.md`, `DATA_AND_OPERATIONS.md`, `ROADMAP.md`, `CLEANUP.md`). The owner has retired the old project: **do no old-project cleanup work.**

## Hard rules
- Zero cost: Oracle Always Free only (never PAYG), GitHub Free, Alpaca Basic. If a step could cost money, stop and ask.
- Browser-only operations; no dependency on Windows, local files or Remote Control.
- Never commit secrets, keys, `.env`, databases or real market data. Tests use synthetic fixtures only (`feed='synthetic'`).
- No production deploy, provisioning, backup upload, worker activation, merge or deletion without explicit owner approval.
- No trading functionality.
- Communicate with the owner in **Vietnamese**; owner times in Pacific/Auckland, market times America/New_York, technical UTC.
- Work on the assigned `claude/...` branch; commit with clear messages; don't open PRs unless asked.

## Dev commands
```bash
uv venv -p 3.12 .venv && . .venv/bin/activate
uv pip sync requirements.txt requirements-dev.txt    # hash-pinned
python -m pytest                                     # all tests (synthetic, ~1 s)
SCANNER_DB_PATH=/tmp/demo.db python -m scanner.cli seed-synthetic
SCANNER_DB_PATH=/tmp/demo.db SCANNER_API_TOKEN_SHA256=<sha> uvicorn --factory scanner.api:app_factory --port 8765
bash deploy/release/build_release.sh v0.0.0          # reproducible tarball in dist/ (gitignored)
```
To change dependencies: edit `requirements*.in`, then `uv pip compile -p 3.12 --exclude-newer <date ≥2 weeks ago> --generate-hashes`.

## Code map
`scanner/config.py` (env settings) · `db.py` (SQLite, migrations, upserts) · `migrations/NNNN_*.sql` (first line `-- additive: true|false`) · `market_calendar.py` · `indicators.py` · `universe.py` · `alpaca.py` (SIP only) · `collector.py` · `scan.py` (daily/intraday/alerts) · `workers.py` (locks, enable flags) · `backup.py` · `api.py` + `static/` · `cli.py` · `synthetic.py`.
Ops: `health.py` (selftest, health-check). Deploy: `deploy/oci/cloudshell_setup.sh` (single resumable setup), `deploy/vm/*` (forced commands, installer, `scanner-admin`, Caddy), `deploy/systemd/*`, `deploy/oci/*`, `deploy/release/*`. Workflows: `.github/workflows/{ci,release,deploy,verify}.yml`.

## Conventions
- New schema change = new migration file. Keep it additive where possible and mark non-additive ones `-- additive: false` (this blocks code-only rollback).
- Insufficient data returns `None`, never 0. Document every formula default in `docs/FORMULAS.md` and test it.
- Scanner rules are env-configurable (`SCAN_*`, `ELIG_*` in `scanner/config.py`); approved MVP defaults: ADR excluded, RVOL needs 20 complete sessions, regular-session 5-min bars, delayed SIP.
- GitHub Free private repo: use repository secrets (no environments). Deploy only from `master`.
- Every `rm` in `deploy/` must be on the allowlist in `tests/test_validation.py`.
- Update `PROJECT_HANDOVER.md` and `DEVELOPMENT_ROADMAP.md` at the end of every session.
