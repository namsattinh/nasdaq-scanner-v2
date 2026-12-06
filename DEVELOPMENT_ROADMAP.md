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
- [x] Live validation (first real run, session 2026-11-25, Verify run 45725069673): universe 5,609 listed / 3,160 common stocks; daily 3,160 requested, 3,160 ok, 0 failed, 756,544 bars in 2 min 6 s; 3,032 with a bar, 1,835 eligible, 53 candidates, 15 without an RVOL baseline (returned None, not 0); backup 33 MB gz, integrity ok, 22 s; VM 502 MB RAM free, 0 OOM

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
- [x] W4 local backup running on the VM (first backup 2026-11-25 23:55 UTC, integrity ok)
- [x] W4 automatic restore drill after every backup (v0.2.0, deployed 2026-11-26)
  - First production drill passed (2026-11-26 00:43 UTC): backup 33 MB, integrity ok, every table count matched
- [ ] Off-VM backup bucket (v0.4.0 code + `deploy/oci/offsite_backup_setup.sh`): private bucket, write-only PAR, 30-day retention, free-limit guard. Waiting for the owner's one Cloud Shell run.
- [x] W5 rollback proven on production from GitHub Actions (2026-11-26 NZDT): deploy v0.2.0 (run 45727793103) → rollback v0.1.1 (run 45728038747, 23 s) → `rollback v0.2.0` forward again. Re-`deploy` of an installed release is refused by design, because releases are immutable.

## M4 Production activation (each step separately approved)
- [x] universe → daily (3,160 symbols, 0 failures) → intraday → backup enabled
- [ ] Live-session acceptance: feed freshness, labels, alerts, worker health (first trading session after go-live: Fri 2026-11-27, early close 13:00 ET; Thu 26 is Thanksgiving)

## M5 Proposals (not legacy) — DEFERRED until the MVP is stable on the 1 GB VM
Resource-heavy items (backtesting over full history, signal evaluation, larger intraday universe) must pass `scripts/membench.py` budgets first; consider running them on GitHub Actions with synthetic data only.
- [x] Alert cooldown across bars (repeats within 30 min stored auto-suppressed, never deleted; env `INTRADAY_ALERT_COOLDOWN_MIN`) + existing quality labels (v0.3.0)
- [x] Backtesting with a point-in-time rule: no look-ahead (tested), archived/delisted symbols included; residual survivorship documented (v0.3.0)
- [x] Historical signal evaluation: 1/5/10-session forward returns of candidates vs the eligible baseline. Runs after each daily scan; dashboard tab "Evaluation"; 3,500 symbols × 365 days = 10.5 s, 48 MB peak (v0.3.0)
- [x] UI: sortable columns, CSV export (formula-injection safe), auto/light/dark theme, phone layout (v0.2.0)
- [x] Monitoring: scheduled Verify fails on stale data / worker failures / backup age / failed restore drill / low memory or OOM, and GitHub e-mails the owner (no extra service)
- [x] Periodic automated restore drill (every backup, v0.2.0; covered by the CI memory budget)
- [x] Free-VM benchmark: real backfill of 3,160 symbols took 2 min 6 s with 502 MB RAM still free

## Phase 3 — Android app "NASDAQ Scanner" (started 2026-11-26)
Native Kotlin + Jetpack Compose. It talks only to the existing backend at https://nst-nasdaq-scanner.duckdns.org: no new VM or backend, and no Alpaca keys in the app. It is built, tested, signed and released on GitHub Actions, and the owner downloads the APK from GitHub Releases. No Android Studio, Windows or Play Store is needed.
- [x] MVP `android-v0.1.0`: installed and running on the owner's real phone (2026-11-26).
- [x] (was) MVP:
  - login (token stored encrypted with an Android Keystore AES-GCM key);
  - market status and data freshness (delayed SIP, never shown as realtime);
  - daily scanner, ranking by score, intraday top 10, stock details with candlestick and volume charts;
  - search, watchlist, alerts, advanced filters, historical signal analysis;
  - dark/light theme, auto-refresh, loading/offline/error states.
- [x] CI: build, unit tests, Android lint, then a signed release APK with SHA256 and release notes on GitHub Releases. The workflow runs only when `android/**` changes, to keep Actions minutes low.
- [x] Signing key: generated once in OCI Cloud Shell and stored as a GitHub secret, with a recovery copy in Cloud Shell and the private bucket.

## Phase 4 — Advanced NASDAQ scanner
- [x] Signals (v0.5.0), each with a formula, tests and docs in FORMULAS:
  - gap up/down, ATR %, volume z-score (unusual volume), volume and price acceleration;
  - breakout, consolidation, SMA20 trend, liquidity, intraday VWAP.
- [x] Explainable composite score 0–100 (not a probability), with per-component points and coverage. `/api/ranking`.
- [x] Historical performance of each score band in the point-in-time evaluation (`score_buckets`). The full pass now runs weekly, to save the burstable CPU.
- [x] Light mobile endpoints: `/api/market` (no table scans), `/api/symbols?q=` search, and table counts cached for 60 s.
- [ ] Multi-timeframe view in the app (daily score + intraday slot RVOL/VWAP for the top 10).
- [ ] Signal confidence from measured history (only once enough sessions exist; never shown as a probability before that).

## Phase 5 — Advanced backtesting (5A) + professional app and web (5B)
Full requirements: `docs/PHASE_5_REQUIREMENTS.md`. Item-by-item status: `docs/PHASE_5_ACCEPTANCE.md`.
- [x] Release A (Android 0.2.0, backend v0.6.0):
  - design system (dark default, blue up / red down), branding, icon, splash;
  - navigation: Dashboard / Scanner / Watchlist / Alerts / Settings;
  - Dashboard, Smart Value Flash, Auto Refresh 30 s, Settings page, About, release notes.
- [x] Release B (backtest engine v0.7.0, web v0.8.0, Android 0.3.0):
  - backtesting engine: holding periods 1/2/3/5/10/20, MFE/MAE, costs, CIs, benchmark, strategy vs signal;
  - signal analytics, backtest dashboards (web + app), advanced charts.
- [x] Release C (backend v0.9.0, Android 0.4.0; real-device notification check pending): alerts (severity, read/unread, quiet hours, thresholds), background monitoring (free push evaluation), update check.

## Post-audit priorities (see docs/RECOMMENDED_IMPROVEMENTS.md §25)
- [ ] P0:
  - first production backtest review;
  - `daily_features` point-in-time snapshot;
  - evaluate every new intraday bar;
  - live intraday validation and end-to-end latency;
  - direction-aware score v2 with an overextension/chase flag;
  - Alpaca licence evidence (owner).
- [ ] P1:
  - QQQ/SPY benchmark, relative strength and breadth;
  - early-setup rules;
  - confirmed/failed breakout;
  - decision states with invalidation;
  - ATR risk references;
  - liquidity/pump-risk flags;
  - multiple-testing control;
  - simpler app mode.

## R4/R5 — Trade Ideas BUY / SELL / HOLD (v0.13.0 / Android 0.7.0)
- [x] Executed-trade-count features + backtest flags
- [x] Portfolio: Sharesies CSV import (dry run) + manual entry, average cost, P/L, fees, FX
- [x] Decision engine d1 with validation gating and shadow mode; `idea` alerts on validated transitions only
- [x] Android: Trade Ideas tab (Top N, horizon, sort, shadow toggle), Portfolio tab, decision analysis, green-up colours
- [ ] CI compile + release of Android 0.7.0 and deploy of v0.11 → v0.13 (blocked: GitHub Actions quota)
- [ ] Confirm the Sharesies CSV columns against an owner sample
- [x] Web dashboard Trade Ideas + Portfolio pages
- [x] Dynamic exclusive states (WATCH↔BUY, BUY→HOLD, HOLD↔SELL, closed positions), history, transition alerts, import undo
- [ ] After a few weeks of live data: read `state_transitions` + `decision:*` verdicts; tune thresholds only with out-of-sample evidence
- [ ] Measure notification delivery latency on the phone (live)
- [ ] First weekly backtest with engine 5: read the `decision:*` verdicts (BUY/SELL/HOLD separately)
- [ ] Next free sources after a licence check: SEC EDGAR shares outstanding; an earnings calendar

## R6 — Aggressor-side trade counts + simple app (v0.14.0 / Android 0.8.0)
- [x] Trade classification engine (quote rule, tick rule, Lee-Ready-style), BRTC/SRTC, same-time-of-day baselines
- [x] Two-stage collection with page budgets; nightly back-fill; data-access probe; flow study (intraday horizons)
- [x] BUY/SELL/HOLD/BUY WATCH/SELL WATCH ranked by BRTC/SRTC; NASDAQ only; sold positions hidden
- [x] Android 0.8.0: simple Trade Ideas, plain-language detail, no refresh flicker, banner, working update check
- [ ] Read `flow.probe` (Verify) and the first `flow.study` after a few nights of back-fill
- [ ] Extend daily history to 3 years (disk/backup check first) for stronger next-day..5-day validation
- [ ] P2: paper trading of the decision rules (no real orders); keep checking for an official Sharesies API

## NEXT app update — Vietnamese follow-ups (owner, 2026-12-02: "ghi nhớ sửa cho lần cập nhật sau")
Seen on the owner's phone (0.9.0):
- Untranslated app fragments:
  - "About 2.1× … and 2.2× …" on the stock screen;
  - the partial "met" line;
  - "Intraday (top N)" and "slot RVOL N×" on Home;
  - "idea" as the alert kind label (should read e.g. "Ý tưởng: WATCH → BUY");
  - "Pre-open" in the status bar.
- Server-generated reason lines (why / evidence against / risks / one_line, e.g. "negative money flow proxy (CMF20); price stretched far…") are English:
  - add a Vietnamese rendering, either a server `lang=vi` parameter or app-side templates for the fixed reason phrases;
  - keep the numbers exact.
- The alert badge showed 99+ after the first evaluation (100 transitions). Consider not notifying the initial bulk creation of states (baseline run).

## Phase 6 — AI & machine learning
- [ ] Only after Phase 5 has enough out-of-sample history. Models must be small enough for the 1 GB VM or run offline in CI. No predictions shown as probabilities without calibration. No automated trading.

## 2026-12-05 — Chase-risk explanation
- [x] Preserve existing chase-risk detection and BUY exclusion.
- [x] Add price, SMA20, percentage distance and ATR extension to the active chase-risk state detail.
- [x] Add transparent LOW / MEDIUM / HIGH caution bands and plain-language pullback/consolidation guidance.
- [x] Render the breakdown on Android stock details and localize it in Vietnamese.
- [x] Add synthetic backend and Android parser/translation regression tests.
- [ ] Await CI, backend test suite and Android build on PR; no merge or release yet.
- [ ] After authorized release/deploy, verify the next daily scan populates the new details and confirm on the owner's physical Android device.


---

## 2026-12-06 status correction (supersedes stale pending notes above)

### Completed since the previous roadmap update
- [x] PR #41 trade-flow baseline backfill fix merged; post-merge CI 8/8 passed. See `PROJECT_HANDOVER.md`.
- [x] PR #42 synchronized backend package version to 0.14.4; post-merge master CI 8/8 passed, including OS compatibility.
- [x] PR #43 chase-risk explanation merged to master (SHA `8c380f8eb2080938b2cdd7869d9274d804134daa`); backend synthetic tests and Android parsing/translation tests are included in the PR.
- [x] Android signed release 0.9.2 published; workflow #67 succeeded, signature/checksum verification and GitHub Release publication succeeded.

### Still pending (do not mark complete until verified)
- [ ] Publish backend release `v0.14.4` using Actions → Release on `master`; verify tar.gz, SHA256 and JSON manifest.
- [ ] Production backend remains last known at `0.14.3`, schema 8; deployment requires exact owner phrase `I APPROVE deploy 0.14.4` after checksum verification. No production deployment is recorded by this handover.
- [ ] Verify `scanner/app_release.json` 0.9.2 reaches the live `/api/app/latest` endpoint only after the approved backend release/deploy.
- [ ] Physical Android device acceptance for 0.9.2: update install, Vietnamese coverage across all screens/reasons, clipping, copy behavior, chase-risk details, update check and fresh daily-scan data.
- [ ] Review `flow.probe` and first `flow.study` after sufficient backfill nights; do not assume baseline is populated just because code is merged.
- [ ] Live-session acceptance for feed freshness, alert behavior, worker health and latency remains an operational check, not established by CI.
- [ ] Continue outstanding Phase 4/5 priorities from the roadmap only after checking current production health and available history.

### Known scope limitations
- Chase-risk bands are explanatory caution labels, not calibrated probabilities or automatic trading instructions.
- Android CI/Robolectric output is not physical-device QA.
- Android 0.9.2 and backend 0.14.4 are independent releases; publishing one does not publish or deploy the other.
