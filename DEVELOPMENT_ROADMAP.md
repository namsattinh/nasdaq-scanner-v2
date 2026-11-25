# Development roadmap (living)

Legend: [x] done · [ ] todo · (A) needs owner approval/auth

## M0 Audit
- [x] All 7 blueprint files present and read; no old repository used
- [x] Design has no local/Windows dependency
- [ ] (A) Verify OCI/Alpaca/GitHub quotas + Alpaca data licence in consoles → update `docs/FREE_TIER_LIMITS.md`

## M1 Scanner MVP
- [x] Schema v1, migrations, WAL, idempotent upserts
- [x] Universe + classification + delisting archive
- [x] Collector (checkpoints, overlap, caps, mixed batch, backoff, auth/429)
- [x] Daily scan, eligibility, intraday top-10 metrics, alerts (dedupe, suppress, quality)
- [x] API (auth, minimal health, WS 30 s), dashboard, watchlist
- [x] Backup / restore-to-scratch, synthetic seeder
- [ ] Live smoke test against Alpaca with real keys (A): `calendar-check`, one-symbol daily collect, confirm SIP entitlement and no 403

## M2 CI / release
- [x] Workflows written; pinned actions and hash-pinned deps; gitleaks
- [x] First CI run green on GitHub (run 45552214998)
- [ ] (A) Merge branch into `master` so Release/Deploy workflows become dispatchable
- [ ] (A) First release `v0.1.0`

## M3 Cloud (W2–W5)
- [ ] (A) W2 provision Always Free VM + bucket + dyn-group policy + budget alert; host setup
- [ ] W3 read-only verify workflow green; prove arbitrary commands denied
- [ ] (A) W4 backup + restore drill in scratch; bucket lifecycle (bounded retention)
- [ ] (A) W5 deploy + rollback proved from browser

## M4 Production activation (each step separately approved)
- [ ] universe → validate counts → daily (backfill 365 d) → intraday → backup
- [ ] Live-session acceptance: feed freshness, labels, alerts, worker health

## M5 Proposals (not legacy)
- [ ] Alert dedupe across bars (cooldown) and quality scoring
- [ ] Backtesting with point-in-time universe (use `symbol_archive`, no survivorship/look-ahead)
- [ ] Historical signal evaluation report (forward returns of candidates)
- [ ] UI: sorting, CSV export, dark/light toggle, mobile layout polish
- [ ] Monitoring: stale-data alert via e-mail (OCI Notifications free tier) or GitHub issue
- [ ] Periodic automated restore drill; free-VM benchmark (memory/CPU of backfill)
