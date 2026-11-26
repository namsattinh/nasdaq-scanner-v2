# Development roadmap (living)

Legend: [x] done · [ ] todo · (A) needs owner approval/auth

## M0 Audit
- [x] All 7 blueprint files present and read; no old repository used
- [x] Design has no local/Windows dependency
- [x] Zero-cost research done (`docs/FREE_TIER_LIMITS.md`); official pages blocked in sandbox
- [x] (A) Owner console checks: OCI Promo/not PAYG, GitHub $0 budgets, Alpaca Basic (2026-11-25)
- [x] (A) Alpaca licence confirmed by the owner in the setup script (`LICENCE OK`, 2026-11-26)
- [x] Decision: run V2 on the existing E2.1.Micro VM (owner, 2026-11-26); low-memory profile + CI memory budget
- [x] (A) Owner ran the one-paste block: v0.1.0 deployed, HTTPS live, workers enabled (2026-11-26)
- [x] Re-run block: host-script resync + v0.1.1 + Bastion recovery tested + old key revoked (2026-11-26)

## M1 Scanner MVP
- [x] Schema v1, migrations, WAL, idempotent upserts
- [x] Universe + classification + delisting archive
- [x] Collector (checkpoints, overlap, caps, mixed batch, backoff, auth/429)
- [x] Daily scan, eligibility, intraday top-10 metrics, alerts (dedupe, suppress, quality)
- [x] API (auth, minimal health, WS 30 s), dashboard, watchlist
- [x] Backup / restore-to-scratch, synthetic seeder
- [x] `selftest` command (Alpaca SIP daily+5Min, Nasdaq directory, calendar) — runs automatically in setup
- [ ] Live validation results recorded here after first run

## M2 CI / release
- [x] Workflows written; pinned actions and hash-pinned deps; gitleaks
- [x] First CI run green on GitHub (run 45552214998)
- [x] Final validation: 105 tests, ShellCheck, pip-audit, gitleaks, browser e2e
- [x] (A) Merge into `master` (approved 2026-11-25)
- [x] (A) First release `v0.1.0`; `v0.1.1` released and live

## M3 Cloud (W2–W5)
- [x] Single resumable Cloud Shell script (`deploy/oci/cloudshell_setup.sh`)
- [x] (A) Owner runs it: VM + HTTPS + secrets + GitHub secrets + release + deploy + selftest + activation
- [x] CI rehearsal of the VM (vm-e2e) + Ubuntu 20.04/22.04/24.04 compatibility under 1 GB
- [x] W3 Verify workflow green on the real VM (run 45725069673)
- [x] Bastion recovery tested for real (cloudshell step 9), then old key revoked
- [ ] W4 local backup + restore-check drill on VM; off-VM bucket only after licence/limits verified
- [ ] W5 prove rollback from browser (deploy v0.1.1 then roll back to v0.1.0)

## M4 Production activation (each step separately approved)
- [x] universe → daily (3,160 symbols, 0 failures) → intraday → backup enabled
- [ ] Live-session acceptance: feed freshness, labels, alerts, worker health

## M5 Proposals (not legacy) — DEFERRED until the MVP is stable on the 1 GB VM
Resource-heavy items (backtesting over full history, signal evaluation, larger intraday universe) must pass `scripts/membench.py` budgets first; consider running them on GitHub Actions with synthetic data only.
- [ ] Alert dedupe across bars (cooldown) and quality scoring
- [ ] Backtesting with point-in-time universe (use `symbol_archive`, no survivorship/look-ahead)
- [ ] Historical signal evaluation report (forward returns of candidates)
- [ ] UI: sorting, CSV export, dark/light toggle, mobile layout polish
- [ ] Monitoring: stale-data alert via e-mail (OCI Notifications free tier) or GitHub issue
- [ ] Periodic automated restore drill; free-VM benchmark (memory/CPU of backfill)
