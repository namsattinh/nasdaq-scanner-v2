# Gap matrix — requirement → implementation → evidence
Checked against `docs/MASTER_INSTRUCTION.md` on 2026-11-26 (NZDT). Production runs v0.3.0.

Legend:
- ✅ done, tested and live
- 🟡 live, but waiting for its first real trading session
- ⏳ needs an owner decision

| Area | Requirement | Implementation | Status / evidence |
|---|---|---|---|
| Universe | NASDAQ common stocks; exclude ETF/warrants/rights/units/ADR | `universe.py` | ✅ live: 5,609 listed / 3,160 common |
| Delisting | archive metadata, keep bars/alerts | `refresh_universe`, `symbol_archive` | ✅ |
| Historical data | SIP daily (365 d) + 5-min (60 d); checkpoints, overlap, resume, backoff, 429 | `collector.py`, `alpaca.py` | ✅ live: 3,160/3,160 symbols, 756,544 bars, 0 failures |
| Daily scanner | RVOL (20 complete sessions), move, price/volume filters, ranking | `scan.py` | ✅ live: 1,835 eligible, 53 candidates (2026-11-25) |
| Intraday scanner | top-10, slot RVOL, volume spike, 15-min momentum | `scan.py`, `nsv2-worker@intraday` timer | 🟡 timer active; first session Fri 2026-11-27 ET |
| Buy/sell pressure | labelled as an estimate (OHLC close-location proxy, not trade-side volume) | `indicators.close_location`, dashboard "Buy/sell pressure (est.)" | ✅ |
| CMF / MFI / A/D | unavailable → None, never 0 | `indicators.py`, `docs/FORMULAS.md` | ✅ |
| Ranking / watchlist / alerts | dedupe, quality labels, cooldown, suppress (never delete) | `scan.py`, `api.py` | ✅ (cooldown v0.3.0) |
| Historical analysis | point-in-time backtest/evaluation, no look-ahead | `evaluate.py`, Evaluation tab | ✅ v0.3.0 (first real report after the next daily scan) |
| Dashboard | HTTPS + token auth, delay/realtime=false badge, worker health, sorting, CSV, theme, phone | `static/`, Caddy | ✅ https://nst-nasdaq-scanner.duckdns.org |
| Data policy | delayed SIP only, no IEX fallback, delay shown, no market data in git | `alpaca.py`, gitleaks, `.gitignore` | ✅ |
| Licence | storage permission before collecting | licence gate (kv) | ✅ confirmed by the owner 2026-11-26 |
| Low memory | 1 GB: batches, streaming, one heavy job, cgroup limits, OOM watch | `nsv2.slice` 600M, membench CI | ✅ VM 530 MB free, 0 OOM; CI budgets green |
| Monitoring | RAM/CPU load/swap/disk/OOM, freshness, worker failures, backup age, restore drill | `health.py`, scheduled `verify.yml` (e-mails on failure) | ✅ |
| Backup / recovery | daily local backup, integrity, SHA256, retention 7, automatic restore drill | `backup.py` | ✅ first production drill passed |
| Off-VM backup | private Always Free bucket | `upload_par` (write-only PAR, MD5, no overwrite), `deploy/oci/offsite_backup_setup.sh` | ⏳ code live in v0.4.0; owner runs the block once |
| CI/CD | tests, gitleaks, ShellCheck, reproducible build, memory budget, VM e2e, Ubuntu 20.04/22.04/24.04 at 1 GB | `.github/workflows/ci.yml` | ✅ |
| Releases / deploy / rollback | immutable releases, forced-command SSH, market-hours guard, pre-deploy backup | `release.yml`, `deploy.yml`, `deploy/vm/*` | ✅ rollback drill v0.2.0→v0.1.1→v0.2.0 on production |
| Security | least privilege, no secrets in chat or git, recovery path before revoking old key | forced commands, sudoers, Bastion | ✅ old key revoked after Bastion was verified |
| Browser-only | GitHub, Actions, OCI Console/Cloud Shell, dashboard | — | ✅ no Windows dependency |
| Zero cost | Always Free / GitHub Free / Alpaca Basic / DuckDNS / free TLS | `docs/FREE_TIER_LIMITS.md` | ✅ no new resources |
| Automated trading | forbidden | — | ✅ none |
