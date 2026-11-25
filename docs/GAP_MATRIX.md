# Gap matrix — requirement → implementation → evidence
Status: ✅ done & tested · 🟡 implemented, needs live/cloud verification · ⏳ needs owner action/approval · ❌ not started

| Area | Requirement (spec) | Implementation | Status |
|---|---|---|---|
| Universe | NASDAQ common stocks, exclude ETF/warrants/rights/units | `universe.py`, `tests/test_universe.py` | ✅ |
| Delisting | archive metadata, retain bars/alerts | `refresh_universe` | ✅ |
| Eligibility vs candidates | distinct shared eligibility | `scan.is_eligible/is_candidate` | ✅ |
| Formulas | RVOL, slot RVOL, spike, momentum, close-loc, CMF/MFI/AD; unavailable ≠ 0 | `indicators.py` | ✅ |
| Calendar | holidays, early close, DST | `market_calendar.py` | ✅ (🟡 cross-check vs Alpaca live) |
| Collector | checkpoints, overlap, caps, mixed batch, backoff, auth vs symbol, 429 | `collector.py`, `alpaca.py` | ✅ (🟡 live Alpaca) |
| Feed | SIP delayed, no IEX fallback, labels | `alpaca.py`, API status | ✅ (⏳ verify entitlement with real key) |
| Schema | versioned additive migrations, WAL, busy 30 s, unique keys, idempotent upserts | `db.py`, `migrations/` | ✅ |
| API | auth data endpoints, minimal health, docs protected | `api.py` | ✅ |
| Dashboard | candidates, history, watchlist, alerts, timestamps, delay, worker health; WS 30 s | `static/` | ✅ (browser smoke-tested with synthetic data) |
| Workers | no concurrent runs, start disabled, timers | `workers.py`, systemd | ✅ / 🟡 on VM |
| Backup/restore | SQLite backup API, integrity, SHA256, retention, private bucket, restore to scratch | `backup.py` | ✅ local / ⏳ bucket + licence |
| CI | py3.12, pytest, gitleaks, pinned deps/actions, docs-only skip, bounded runtime | `.github/workflows/ci.yml` | ✅ (🟡 first run on GitHub) |
| Releases | immutable, reproducible, SHA256 | `release.yml`, `build_release.sh` | ✅ |
| Deploy | manual, forced commands, pinned host key, market-hours guard, backup+rehearsal, auto code rollback | `deploy.yml`, `deploy/vm/*` | 🟡 ⏳ needs VM |
| Read-only verify | separate identity | `verify.yml`, `scanner-verify` | 🟡 ⏳ |
| OCI bootstrap | Always Free only, live limit check, stop on limits, approvals | `deploy/oci/cloudshell_setup.sh` | ⏳ owner runs |
| Quotas/licence | verify official quotas & data licence | `docs/FREE_TIER_LIMITS.md` | 🟡 researched; ⏳ owner console checks |
| Monitoring | freshness, worker failures, backup age | `health.py`, scheduled `verify.yml` | ✅ code / ⏳ live |
| Restore drill | scratch environment | `scanner.cli restore-check` | ✅ local / ⏳ cloud |
| Roadmap 5 | dedupe/quality, backtesting, evaluation, monitoring | partial (dedupe/quality labels) | ❌ see DEVELOPMENT_ROADMAP.md |
