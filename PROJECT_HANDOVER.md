# Project handover — NASDAQ Scanner V2

_Last updated: 2026-12-06 NZDT (Pacific/Auckland)_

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

## Status
- **M1 Scanner MVP: complete in development.** There are 105 automated tests: unit, hand-computed formula values, calendar edge cases, crash recovery, idempotency, a data-safety static scan, and a CLI end-to-end pipeline. Browser e2e also passed: auth rejection, candidates, watchlist add, alert suppress/unsuppress, mobile layout, WebSocket.
- **M2 CI/release: green on GitHub.** That covers pytest, ShellCheck, the reproducible build and gitleaks. pip-audit found no known vulnerabilities. The Release, Deploy and Verify workflows run from `master`; the owner approved the merge on 2026-11-25.
- **M3 cloud: ready, not yet executed.** One resumable Cloud Shell script, `deploy/oci/cloudshell_setup.sh`, does the whole job: zero-cost gate, VM, HTTPS, secrets, GitHub secrets, release, deploy, selftest, activation and verification. **No OCI resources exist yet.** Claude cannot reach OCI or Alpaca from its sandbox, so the owner runs the one-paste block in `docs/RUNBOOK.md` §1.
- **M4 production:** happens inside the same script, after the "DEPLOY" and "ENABLE" approvals.

## Owner-approved decisions (2026-11-25)
- ADRs are excluded.
- RVOL needs 20 complete sessions.
- Intraday uses regular-session 5-minute bars only.
- Data is delayed SIP (cut-off now − 20 min), labelled `realtime=false`.
- Rules stay env-configurable (`SCAN_*`, `ELIG_*`).

## Key facts and decisions since the first session
- sslip.io is **not** on the Public Suffix List, so the domain default is now a free DuckDNS subdomain.
- Oracle A1 Always Free may now be 2 OCPU / 12 GB. This comes from community reports, not official docs. The VM is 1 OCPU / 6 GB, and the script checks live availability.
- GitHub Free private repos have no environments or required reviewers, so the workflows use repo secrets, a typed approval phrase, master-only deploys and the release SHA256.
- Off-VM backup upload is disabled and no bucket is created until the Alpaca data licence and Object Storage free limits are verified.
- An existing (old) VM is never modified by the script. If it blocks Always Free capacity, the script stops and lists it for an owner decision.

## 2026-11-25 evening update
- Owner confirmed: Oracle Promo (trial) account, not PAYG; GitHub Free with $0 budgets; Alpaca Basic. The old VM `nasdaq-scanner-vm` (Sydney, A1 1 OCPU / 8 GB) is still running and must NOT be deleted before the new VM is verified.
- New VM sizing: **1 OCPU / 4 GB**, so tenancy-wide A1 = 2 / 12. That is the conservative Always Free allowance; exceeding it at trial end would disable all A1 VMs.
- An **Alpaca licence gate** is in code. Daily/intraday collection is blocked until `licence-confirm`. The licence is still unverified.
- `cloudshell_setup.sh` now asks for approval before creating anything (including the compartment; a simulated test found this ordering bug), reports Usage API cost, and has a licence step. Gate tests run against a stubbed `oci` (`tests/test_cloudshell_gate.py`).

## 2026-11-26 decision: deploy on the EXISTING E2.1.Micro VM (1 GB RAM)
- The owner corrected the VM facts: `nasdaq-scanner-vm` is VM.Standard.E2.1.Micro (x86-64, 1 GB RAM), Always Free, not resizable. It is kept. **No new VM, no terminate.**
- Access: the owner uploads the old key `ssh-key-2026-11-22.key` to Cloud Shell once. The script installs a Cloud Shell admin key, shreds the upload, can optionally revoke the old key, and enables the Bastion plugin as a free recovery path.
- Namespace: V2 uses `nsv2*` users and units and `/opt|/var/lib|/etc/nasdaq-scanner-v2`, so it cannot overwrite old-project files. setup_host refuses to reuse paths it did not create. Old services are only stopped with approval, never deleted.
- Low memory:
  - SQLite with an 8 MB cache and no mmap; the daily scan is streamed per symbol; batches of 25.
  - A single global heavy-job lock; uvicorn runs 1 worker with ≤20 connections.
  - systemd MemoryMax limits; a 1 GiB swap file.
  - Python 3.12 is installed via uv (OS-independent). Caddy is a static binary.
  - Releases bundle x86_64 wheels built on GitHub Actions; the VM installs offline.
- Measured at full scale (3,500 symbols × 1 year, synthetic): peak RSS ≤ 72 MB per phase. CI job `memory-budget` enforces it in real cgroups.
- Monitoring adds RAM, swap, load, disk and OOM-kill counters to status and health-check.
- The A1 provisioning code was removed from `cloudshell_setup.sh` (`tests/test_cloudshell_gate.py` asserts no launch/terminate/delete).

## 2026-11-26 pre-merge hardening (PR #2, merge approved by owner)
- `nsv2.slice` caps all V2 services at 600 MB, so roughly 400 MB of the 1 GB VM stays for the OS, sshd and the Oracle agent.
- New CI jobs:
  - `vm-e2e`: runs the real `setup_host.sh` on a systemd runner; deploys twice over SSH forced commands, then rolls back; checks Caddy HTTPS, the worker units and the licence gate; runs the full-scale benchmark inside the slice while the API is under load; asserts zero OOM kills and no private key text in logs or files.
  - `os-compat`: Ubuntu 20.04, 22.04 and 24.04 containers limited to 1 GB.
- Release archives are rejected if any file contains private-key material.
- `cloudshell_setup.sh` changes:
  - OS gate: only CI-tested Ubuntu releases are accepted.
  - The uploaded old key is shredded right after the new admin key is verified.
  - The old key can only be revoked after a real OCI Bastion managed-SSH login succeeds. Until then Bastion is "not verified" and the old key stays as the recovery path.
  - If the licence is not confirmed, the script continues to verification without collecting any Alpaca data.
- FIXED (2026-11-26): intermittent API 500s. FastAPI ran a request's SQLite dependency and its endpoint on different pool threads, which triggered `sqlite3.ProgrammingError` (same-thread check). API connections now use `cross_thread=True`; each connection is still used by one request only. A regression test (8 threads × 100 requests) fails on the old code and passes now. This was also the cause of the earlier intermittent `memory-budget` and `os-compat` failures.

## 2026-11-26 official deployment configuration (owner)
- Domain `nst-nasdaq-scanner.duckdns.org` (existing DuckDNS name, reused) → dashboard https://nst-nasdaq-scanner.duckdns.org. VM `nasdaq-scanner-vm`, 159.13.63.133, ap-sydney-1.
- The owner has uploaded `ssh-key-2026-11-22.key` to Cloud Shell (`/home/namsattinh`) and verified login.
- `cloudshell_setup.sh`:
  - The domain is built in and never asked for. DNS is checked automatically; nothing is updated when it already points at the VM, and no token is needed.
  - Old web/TLS setup is inventoried read-only. Units holding 80/443 (or old scanner jobs) are stopped and disabled, never deleted, and the undo command is saved in Cloud Shell state.
  - A valid old Caddy certificate for the domain is copied (not moved) and reused. Certbot files are left untouched; otherwise V2's Caddy issues its own free certificate.
  - V2's API moved to 127.0.0.1:8731 to avoid old-project port clashes.
  - There is ONE consolidated `DEPLOY` approval before any OCI/VM change.

## PRODUCTION LIVE (2026-11-26 ~12:40 NZDT)
- The owner ran `cloudshell_setup.sh`. Release v0.1.0 was built, and Deploy succeeded over the GitHub forced command.
- Dashboard https://nst-nasdaq-scanner.duckdns.org: `/healthz` ok, `/api/status` returns 401 without a token.
- The valid old Caddy certificate for the domain was reused (copied). The VM already had a 2 GB `/swapfile`, so no new swap was made.
- The owner confirmed the Alpaca licence in the script (`LICENCE OK`) and approved `ENABLE`.
  - The universe, daily, intraday and backup timers are active.
  - The first daily run collected 3,160 symbols and 756,544 bars in about 2 minutes with 0 failures, and found 53 candidates for session 2026-11-25.
- VM after the backfill: 520 MB RAM available, 52 MB swap used, 0 OOM kills, load 0.3, 39 GB disk free.
- Re-run (2026-11-26, afternoon NZDT), all issues fixed in v0.1.1:
  - Release v0.1.1 ✓, Deploy run 45724900131 ✓, Verify run 45725069673 ✓ (green), CI on `master` (69de3e8) ✓.
  - Host scripts were resynced (HOST_HASH). The installer now records the previous release correctly.
  - OCI Bastion managed-SSH login was TESTED and works. This is the verified recovery path.
  - The old Windows key `ssh-key-2026-11-22.key` was REVOKED after Bastion was verified, and admin login was re-verified with the Cloud Shell RSA key. Windows is no longer needed.
- Current state: v0.1.1 live; workers active; scheduled Verify runs read-only health checks.

## v0.2.0 (was live 2026-11-26 13:20–13:44 NZDT; superseded by v0.3.0)
- Automatic restore drill after every backup. A failed drill fails `health-check` and Verify.
- Dashboard: sortable columns, CSV export, auto/light/dark theme, phone layout.
- No schema change (code-only, rollback-compatible); no formula change.
- W5 rollback drill on production passed: v0.2.0 → v0.1.1 → v0.2.0 through the Deploy workflow, with data kept.
- The owner granted Claude full deploy authority (2026-11-26), so deploys and rollbacks no longer need a separate approval. The hard limits still apply.

## v0.3.0 (LIVE since 2026-11-26 ~13:44 NZDT; Deploy run 45730628544, Verify run 45730815706 green)
- Point-in-time signal evaluation (backtest of the daily candidate rule):
  - Runs after each daily scan, plus `scanner evaluate`.
  - Shown in the dashboard tab "Evaluation" and served at `/api/evaluation`.
- Intraday alert cooldown: repeats are stored auto-suppressed, never deleted.
- No schema change; scanner metrics and thresholds unchanged.

## v0.3.1 / Master instruction (2026-11-26)
- The owner's MASTER PROJECT INSTRUCTION and standing authorization are stored in `docs/MASTER_INSTRUCTION.md`. `CLAUDE.md` points to it; it wins over older docs.
- `docs/GAP_MATRIX.md` re-checked against it: every requirement is done and live, except two items.
  - Intraday: waiting for the first real session.
  - Off-VM backup bucket: optional, owner decision.
- Dashboard now labels buy/sell pressure explicitly as an estimate.

## v0.5.0 (LIVE since 2026-11-26 ~14:25 NZDT; Deploy run 45735452285, Verify run 45735645545 green)
- Advanced signals and the explainable composite score: `scanner/signals.py`, FORMULAS §Advanced signals.
- New APIs: `/api/market`, `/api/ranking`, `/api/symbols?q=`. The weekly evaluation now includes score bands.
- v0.4.0 (off-VM backup code) is included. The owner's one Cloud Shell run creates the bucket and the write-only credential.

## Android app (Phase 3)
- **2026-11-26 (owner confirmed): `android-v0.1.0` was downloaded from GitHub Releases, installed and runs on a real Android phone.** The signing key and the off-VM backup setup were run by the owner, and the release was published at 03:04 UTC.
- Code in `android/` (Kotlin + Jetpack Compose). CI is `.github/workflows/android.yml`. Install steps are in RUNBOOK §7.
- Signed releases need the one-time `deploy/oci/android_signing_setup.sh`. The owner runs it in the same Cloud Shell block as the off-VM backup setup. It starts the first release, `android-v0.1.0`.

## Phase 5 (started 2026-11-26)
- Requirements: `docs/PHASE_5_REQUIREMENTS.md`. Acceptance and status: `docs/PHASE_5_ACCEPTANCE.md`.
- Order:
  1. Release A (Android professional UI, flash, auto refresh, settings, about);
  2. Release B (backtesting engine, dashboards, charts);
  3. Release C (alerts, monitoring, update check).

## Phase 5 progress (2026-11-26 NZDT)
- **Release A** is live:
  - backend v0.6.0 (ETag/304, market day type);
  - `android-v0.2.0`: professional UI, Smart Value Flash, 30 s auto refresh, Settings, About.
- **Release B**:
  - backtest engine v0.7.0 (`scanner/backtest.py`), weekly, memory 80 MB at full scale;
  - web Backtesting/About tabs and Android 0.3.0 Backtesting screen; backend v0.8.0 carries the web UI.
- **Release C** is live:
  - backend v0.9.0 (`/api/app/latest` from `scanner/app_release.json`);
  - `android-v0.4.0`: alert center (severity, read/unread, filters, badge), optional background alert notifications (JobScheduler about every 15 min, no paid push or Firebase), quiet hours, cooldown, thresholds, sound/vibration channels, update check, interactive chart (zoom, pan, crosshair, SMA20, session VWAP).
- **Next**:
  - owner real-device check of 0.4.0 notifications;
  - intraday verification in a real session;
  - Phase 6 readiness once backtests have out-of-sample history.

## Comprehensive audit (2026-11-26 NZDT)
- Files:
  - `docs/COMPLETE_SYSTEM_AUDIT.md`, `CURRENT_TECHNICAL_SPEC.md`, `TRADING_SIGNAL_ASSESSMENT.md`, `CURRENT_ANDROID_APP_SPEC.md`, `RECOMMENDED_IMPROVEMENTS.md`;
  - the single-file review `NASDAQ_SCANNER_V2_COMPLETE_REVIEW.md`;
  - the package `docs/review/NASDAQ_SCANNER_V2_REVIEW_PACKAGE.zip`.
- Key findings:
  - No signal or score is validated yet. Backtest and evaluation have not run on real data.
  - Intraday has never run live, and its scan checks only the newest bar every 15 min.
  - The score is direction-less and rewards stocks that already moved.
  - The strategy backtest goes long on falling candidates too.
  - There is no decision-support or risk layer.
- P0 next work:
  - read the first backtest;
  - add a daily point-in-time feature snapshot;
  - evaluate every intraday bar;
  - live intraday check and latency;
  - direction-aware score with an overextension flag.

## Post-audit P0 fixes (v0.10.0 / Android 0.5.0)
- Intraday checks every new 5-min bar, not only the newest bar of each run.
- Alerts store the detection latency.
- `extension_atr` / `overextended_*` is added as an information-only flag; the score weights are unchanged.
- The backtest strategy is long-only on up-move candidates (engine v2).
- The audit docs describe the v0.9.0 state; these fixes close audit items P0 #4 (flag part), #5 and #6 (instrumentation).

## Decision-support upgrade, R1 (v0.11.0 / Android 0.5.1): P0 validation and scanner fixes
- **Ranking**: a missing score is no longer equal to 0. The production run of 25 Nov predates the score; the next daily scan recomputes it.
- **VWAP**: one rule for backend and app.
- **Intraday CMF/MFI**: computed within the session only.
- **Overextension**: needs a multi-day stretch.
- **`daily_features`**: point-in-time snapshot (migration 0003, additive).
- **Backtest engine v3**:
  - Newey-West session-clustered tests, BH-FDR verdicts, out-of-sample signs;
  - excess vs QQQ (QQQ collected as benchmark);
  - cost and spread sensitivity, rolling walk-forward;
  - split detection with a dollar-volume check.
- **Status**: `scanner.cli status` → `workers.backtest` carries a compact summary readable via Verify.
- **Next**:
  - R2: directional/risk scores (experimental), early-setup flags, state machine;
  - R3: Android UI redesign;
  - R4: intraday discovery study;
  - R5: market-context sources (licence check first).

## Trade Ideas — BUY / SELL / HOLD (v0.13.0 / Android 0.7.0; owner requirement 2026-11-26)
- **Trade count**: Alpaca `n` = executed trades (not orders). Features: relative trade count, z-score, acceleration, trade size, intraday slot ratio (FEATURE_VERSION 2).
- **Portfolio** (`scanner/portfolio.py`, migration 0005, additive): Sharesies CSV import (dry run, then confirm; dedupe) and manual entry; average cost, realised/unrealised P/L, fees, FX; fractional shares; holdings older than 14 days pause SELL/HOLD. The owner sent the holdings SUMMARY report (totals per market, no stocks); it is recognised and rejected with a hint. The transaction-report format is confirmed (docs/PORTFOLIO_INTEGRATION.md); NYSE holdings import with scanner_coverage=false; migration 0006 adds `market`.
- **Decisions** (`scanner/decisions.py`, d1): BUY for any eligible stock; SELL (SELL ALL / REDUCE / TAKE PROFIT) and HOLD only for real holdings. Backtest engine 5 adds `decision:*` flags. Official lists show only out-of-sample-validated decisions; everything else is **shadow mode**. Expected return and win rate appear only when validated, net of the Sharesies fee/FX/slippage assumptions (env `SHARESIES_*`, `IDEAS_*`).
- **API**: `/api/ideas`, `/api/symbols/{s}/idea`, `/api/portfolio` (+ `/transactions`, `/import`, `/confirm`). `bars` now include `trade_count`. Alerts of kind `idea` fire only for validated transitions.
- **Android 0.7.0**: tabs Home · Ideas · Scan · Portfolio (Holdings + Watchlist) · Alerts; Settings in the top bar. Colours: up/positive green, down red, HOLD blue, always with a symbol or text. Decision analysis on the detail screen, with a trade-count chart.
- **Not done yet**: web-dashboard Trade Ideas page; an intraday decision horizon backed by validation (intraday is always shadow); Sharesies CSV mapping confirmed against a real file.
- Docs: `docs/MASTER_INSTRUCTION.md` §15, `docs/FORMULAS.md` (Trade count, Portfolio, Decisions), `docs/PORTFOLIO_INTEGRATION.md`, `docs/FREE_DATA_SOURCES.md`.

## Dynamic signal states (v0.13.0, owner requirement 2026-11-28)
- `scanner/ideas_state.py` + migration 0007 (additive): `idea_states` (one state per mode/horizon/symbol, enforced
  by the primary key), `idea_transitions` (history, 730-day retention), `portfolio_imports` (import history and undo).
- Re-evaluation runs after the daily scan, each intraday run, and every portfolio or watchlist change, each in one transaction.
- Behaviour:
  - hysteresis: strict entry, looser keep, 2 confirmations for soft exits;
  - SELL and invalidation are immediate;
  - intraday invalidation applies to holdings and BUY ideas, which are added to intraday monitoring.
- `idea` alerts fire per transition type (deduplicated). Android lets the owner toggle each type and include or exclude experimental ones.
- **API**:
  - `/api/ideas?mode=validated|experimental` (now includes `watch`);
  - `/api/ideas/version`;
  - `/api/symbols/{s}/history`;
  - `/api/portfolio/imports` and `/imports/{id}/rollback`.
- **CLI**: `ideas-evaluate`.
- **Backtest**: engine 6 adds `state_transitions`, a replay of the live state machine.
- **Web dashboard**: new Trade Ideas and Portfolio tabs (CSV upload with check, import history, undo).
- **Android 0.7.0**:
  - WATCH tab and Experimental switch;
  - version-driven auto refresh;
  - Signal history timeline;
  - import history with undo.
- Docs: `docs/SIGNAL_STATE_MANAGEMENT.md`, `docs/CSV_IMPORT_GUIDE.md`, MASTER_INSTRUCTION §16.
- membench (3,500 symbols): daily 105 MB (budget 150), API 80 MB (120), intraday 63 MB.
- The repo is **public** since 2026-11-28 (owner decision), so Actions minutes are free. Secrets stay in repository secrets.

## Aggressor-side trade counts + simple app (v0.14.0 / Android 0.8.0, 2026-11-29)
- `scanner/flow.py` + migration 0008 `trade_flow`: per 5-min bucket estimated buy/sell/unknown counts (Lee-Ready
  and tick rule), stage-2 symbols only, page budgets `FLOW_*`. Covered in `docs/TRADE_CLASSIFICATION.md`.
- The API start runs `flow.probe` (Alpaca trades/quotes access) and the result shows in status `flow.probe`. The daily worker runs the
  back-fill, then `flow.study` (kv `flow.study`).
- WATCH is split into BUY WATCH / SELL WATCH (`idea_states.action`); lists are ranked by BRTC/SRTC; top 5 by default.
- `/api/app/latest` reads this public repo's GitHub releases (6 h cache), so the update check is right without a deploy.
- Portfolio covers NASDAQ only and hides sold-out positions.

## Live acceptance, first daily run on v0.14.2 (session 2026-11-30; Verify run 46538769098, 2026-11-30 23:42 UTC)
- Version 0.14.2, schema 8, integrity OK, `problems: []`, 300 MB RAM available, 0 OOM kills.
- **Backtest engine 6** finished in 1,271 s:
  - 233 sessions, 440,780 events;
  - verdicts: 87 CONSISTENT OUT-OF-SAMPLE, 207 NOT VALIDATED;
  - `daily_candidate` 5-day mean net −0.97% (CI −1.29% to −0.66%), win rate 43.6%;
  - score IC out-of-sample −0.0065;
  - the strongest consistent effects are negative (gap fade, MFI ≥ 80, gap up).
  - So the official (validated) lists stay empty unless a `decision:*` flag validates; everything else is shown as experimental.
- **Flow back-fill** was still running at 23:42 UTC: 48,122 buckets, 127 symbols, 6 sessions. It is time-boxed to 19:05 ET.
- **Final result of that daily run** (finished 00:06:34 UTC; v0.14.3 deployed 00:31 UTC; Verify run 46546215365 green, 473 MB RAM available):
  - scan: 3,159 symbols fetched, 1,864 eligible, 101 candidates;
  - Trade Ideas (experimental): 45 BUY, 53 BUY WATCH, 2 holdings states;
  - validated lists: empty. `decision:sell` is CONSISTENT OUT-OF-SAMPLE at 1/10/20 days; buy, hold and watch are NOT VALIDATED at every horizon;
  - flow back-fill: 5,874 of the 12,000-page budget used before the 19:05 ET deadline, 1,776 symbol-sessions deferred, 0 errors; 127 symbols over 8 sessions. The deadline, not the page budget, is the binding limit (≈100 pages/min).
- **v0.14.3** adds `workers.ideas` to status: counts per group and the `decision:*` verdict per horizon, **never symbols**, and holdings
  as one combined count, because the Verify logs of this public repo are public.

## Android 0.9.0 — Vietnamese UI (2026-12-02, owner request)
- Released as android-v0.9.0 (signed APK on the GitHub release).
- **How it works:**
  - `core/I18n.kt` holds an English → Vietnamese table, matched exactly first, then by multi-word phrases. Single words match only exactly, so tickers and numbers pass through. It is tested in `I18nTest`.
  - `ui/LocalizedText.kt` defines a package-level `Text()`; the ui files no longer import material3 `Text`, so every screen is translated through this one function.
  - Settings → Appearance → "Language / Ngôn ngữ" (default `vi`, Prefs `lang`).
  - Notifications are localized as well.
- **Not yet translated:** server-generated reason lines (why/risks/one_line), old release notes, and the web dashboard.
- Owner guide: `docs/guides/Huong_dan_Trade_Ideas.pdf` (synthetic screenshots).

## Blockers / owner actions
- Resolved 2026-11-28: the owner made the repo public, so Actions minutes are free. The history below is kept for reference.
- **Still blocked on 2026-11-28 04:59 UTC** (Verify runs 16–18 failed in ~3 s).
- **2026-11-26 23:36 UTC: GitHub Actions jobs fail within 1–2 s with no log** (Android release run, the master push run and Verify).
  - Most likely the private repo's monthly free minutes (2,000) are exhausted and the $0 budget blocks further jobs, so no money is spent. The owner must confirm under Settings → Billing → Usage.
  - Effect: no CI, release, deploy or Verify until the quota resets. Production keeps running v0.10.0, because the VM timers do not depend on Actions.
  - Pending once the quota is back: deploy v0.11.0, then v0.12.0 and v0.13.0 (each a separate tag/deploy; v0.13.0 adds migration 0005, additive); release Android 0.7.0 (0.6.0 can be skipped: 0.7.0 contains it); update `app_release.json`.
  - The Android app module cannot be compiled in this sandbox (Google Maven is blocked). Only `:core` is tested locally (47 tests), so the first CI run of 0.7.0 is the first app compile.
  - Fix applied: `ci.yml` now runs on PRs plus master pushes only (no duplicate branch-push runs), and the 3-OS matrix runs on master/dispatch only. This cuts usage per PR by about 2–4×.
- None right now. Later: decide on off-VM backup storage (only after the licence and free limits are checked).
- If a scheduled Verify email turns red, open the run log, or re-run the Cloud Shell block (it is resumable and idempotent).

## Evidence
- 2026-11-26 GitHub Actions run 45584063513 `memory-budget` (real cgroups, no swap, 3,500 symbols): backfill 45 MB, daily 48, intraday 62, backup 39, API 75 MB; offline install from release wheels OK.
- Local: `python -m pytest` → 115 passed. ShellCheck 0.11.0 (warning level) clean. pip-audit clean. gitleaks v8.30.1 clean.
- GitHub Actions CI run 45552214998 was green (first push). Later runs: see the Actions tab.


## 2026-12-04 continuation check (Pacific/Auckland)
- Repository inspected from `master`; latest commit at check: `378377cab2c018a569d6640d27e81aadeaa5a492` (2026-12-02 14:00:41 UTC), merge of PR #38. Development branches observed: `master`, `claude/adoring-planck-jfr8de`, `ui-renders`.
- No open pull requests at check time. `HANDOVER.md` and `CHANGELOG.md` do not exist; the active handover is this file (`PROJECT_HANDOVER.md`).
- CI run 46897723826 on master: success. Production Verify run 46941673061 (2026-12-02 18:33:46 UTC): success; release/current version `v0.14.3`, schema 8, integrity OK, `problems: []`, API and universe/daily/intraday/backup timers active, 418 MB available RAM, 0 OOM kills, 37,608 MB disk free. Backup restore drill passed; backup upload reported true.
- Production dataset at Verify: 5,611 symbols, 1,021,610 bars, 974 alerts, 1 watchlist entry, 3,155 active common stocks. Daily run 2026-12-01: 3,159 requested/3,159 successful, 0 failures; 101 candidates. Intraday run completed 65/65 with 0 failures.
- Backtest evidence remains cautionary: daily_candidate 5-session mean net -0.9729%, win rate 43.6%, score IC out-of-sample -0.0065; BUY/HOLD/WATCH remain unvalidated and experimental. SELL is validated at selected horizons only. Do not present experimental ideas as validated recommendations.
- Android release `android-v0.9.0` is published (2026-12-02), signed APK SHA256 recorded on GitHub Release. Found stale `scanner/app_release.json` still advertising 0.7.0. Corrected source metadata to 0.9.0 on branch `claude/sync-android-090-release-metadata`; this metadata is not production-active until included in a backend release and deployed.
- Android UX follow-up implemented on PR #39 (not yet merged/released): first successful alert sync marks only the pre-existing alert backlog as read when no read-state preference exists; alerts remain stored/visible and later alerts remain unread. Notification monitoring retains its independent first-run ID baseline. Added Vietnamese translations for the observed dynamic fragments (About/multipliers, Intraday top-N, slot RVOL, alert kind “idea”, Pre-open) and common server-generated setup/decision reason phrases; numeric values and tickers pass through unchanged. Added I18n unit assertions. CI/Android build must pass and the app still needs real-device confirmation before a new APK release. Additional unknown server reason phrases may need future table entries.
- Infrastructure/data safety: preserve existing Oracle VM `nasdaq-scanner-vm` (1 GB E2.1.Micro, IP 159.13.63.133), existing production DB and configuration; no VM changes or production deployment were made during this inspection. NZD 35,000 vehicle budget is unrelated and remains a hard user planning constraint outside scanner scope.

## 2026-12-04 Android usability follow-up
- Added Compose text selection to the main app content so users can long-press/select and copy visible text, including data shown in screen content. This does not expose credentials or change stored/server data.
- Shortened the Ideas navigation/app-bar title to the localized `Ideas` label (`Ý tưởng`) to prevent the former `Ý tưởng giao...` truncation; the Ideas page heading remains descriptive.
- Expanded Vietnamese phrase coverage for dynamic Ideas labels/reasons and added I18n regression assertions. The generic phrase translator still deliberately leaves unknown English text unchanged rather than guessing; further real-device review is required to identify any remaining server phrases.
- These changes are on PR #39 and are not merged/released. GitHub Actions have not yet produced runs for the latest commit(s), so no test/build success is claimed for this follow-up. No production deploy, Oracle VM change, DB/data mutation, or APK publication was performed.

## 2026-12-05 — Quantified chase-risk explanation (in progress)
- Owner approved improving the existing “price stretched far above its 20-day average (chase risk)” explanation.
- Existing detection, BUY exclusion and scoring rules are preserved. Backend state detail now adds current close, prior-20-session SMA20, percentage distance, ATR extension, risk band and a plain-language wait/pullback suggestion when chase risk is active.
- Reference bands: LOW < 5%, MEDIUM 5–8%, HIGH ≥ 8%; extension ≥ 3 ATR raises to HIGH and ≥ 2.5 ATR raises to at least MEDIUM. These are transparent caution labels, not calibrated probabilities or buy/sell rules.
- Android stock-detail Setup card renders the price, SMA20, distance, ATR extension, risk level and guidance; Vietnamese translations and backend/Android decoding tests were added.
- Changes are on branch `claude/chase-risk-explanation`; CI and Android build are pending. New detail fields appear after the next daily scan computes a new setup state.
- No merge, production deployment, APK release, production data/configuration change, Oracle VM operation or live-market-data collection was performed.


---

## 2026-12-06 — Handover update for Claude (verified against GitHub)

### Repository snapshot
- Repository: https://github.com/namsattinh/nasdaq-scanner-v2
- Default branch: `master`
- Verified master HEAD at handover: `8c380f8eb2080938b2cdd7869d9274d804134daa` (PR #43 merge).
- Android workflow #67 ran on this exact SHA; do not assume later branch changes are included in that APK.
- Branches present at check: `master`, `release/0.14.4`, `fix/trade-flow-baseline-backfill`, `claude/chase-risk-explanation`, `claude/sync-android-090-release-metadata`, `claude/adoring-planck-jfr8de`, `fix/android-release-check-cache`, `ui-renders`. Inspect each branch before deleting or reusing it.
- No open PRs were returned by the repository snapshot. PR #43 is merged.

### Completed work (verified)
1. **PR #41 — trade-flow baseline backfill**
   - PR: https://github.com/namsattinh/nasdaq-scanner-v2/pull/41
   - Root cause fixed: collector previously looked back only 20 sessions before filtering incomplete sessions, so valid complete sessions could be excluded.
   - Now searches up to 60 sessions, filters incomplete sessions first, then selects the latest 20 complete comparable sessions.
   - `FLOW_BACKFILL_SESSIONS` default raised from 20 to 60; regression test added.
   - Merge SHA: `55ad8b5f1517ea2253c62770207a3b5862fd1177`.
   - Post-merge CI run `47451700243`: all 8 jobs passed.

2. **PR #42 — backend v0.14.4 release preparation**
   - PR: https://github.com/namsattinh/nasdaq-scanner-v2/pull/42
   - Version synchronized to 0.14.4 in `scanner/__init__.py` and `pyproject.toml`.
   - PR CI run `47473047828`: required jobs passed; OS compatibility was skipped on the PR run.
   - Post-merge master CI run `47476144729`: all 8/8 jobs passed, including Ubuntu 20.04/22.04/24.04 compatibility.
   - Merge SHA: `f7865d4838c4989327203480264ef26c261c3b67`.

3. **PR #43 — explain chase risk**
   - PR: https://github.com/namsattinh/nasdaq-scanner-v2/pull/43
   - Merged into master at `8c380f8eb2080938b2cdd7869d9274d804134daa`.
   - Preserves existing chase-risk detection, score and BUY exclusion.
   - Adds current price, SMA20, percentage distance, ATR extension, LOW/MEDIUM/HIGH caution bands, and plain-language wait/pullback guidance to setup-state detail.
   - Adds Android stock-detail rendering, Vietnamese labels/translations, backend synthetic tests and Android JSON/translation regression tests.
   - Reference bands: LOW <5% above SMA20; MEDIUM 5–8%; HIGH >=8%; ATR extension >=3 raises to HIGH, >=2.5 raises to at least MEDIUM. These are caution bands, **not probabilities or buy/sell rules**.
   - New details are populated when a subsequent daily scan computes a new setup state; historical existing states may not immediately contain them.

4. **Android APK 0.9.2**
   - Release: https://github.com/namsattinh/nasdaq-scanner-v2/releases/tag/android-v0.9.2
   - APK: https://github.com/namsattinh/nasdaq-scanner-v2/releases/download/android-v0.9.2/nasdaq-scanner-0.9.2.apk
   - Android workflow run #67 / run ID `47589038563`: completed, conclusion success, on master SHA `8c380f8eb2080938b2cdd7869d9274d804134daa`.
   - Build job succeeded: Gradle wrapper checksum check, unit tests, lint, debug build, APK security checks and artifacts.
   - Release job succeeded: version validation, signing key loaded from GitHub Secrets, signed release APK build, signature/checksum verification, GitHub Release publication and removal of temporary key material.
   - APK size: 7,656,320 bytes. GitHub asset SHA-256: `fe6d97c376d6a6b3e0066492bebb901071bb3bfb7db6545dbf63f8cf422e2f91`.
   - SHA256 sidecar asset published. Signing certificate expected to remain the existing certificate fingerprint recorded in earlier Android releases; verify release notes/certificate when checking an install.
   - The workflow was manually dispatched by the owner. Assistant verified the completed run and release; assistant did not independently operate the owner's phone.
   - **Not yet verified:** installation/update on the owner's physical phone, real-device Vietnamese UI, live backend payload rendering, and the new chase-risk values after a subsequent daily scan.

### Still incomplete / blockers
1. **Backend v0.14.4 release has not been published (at last verification).**
   - `.github/workflows/release.yml` is `workflow_dispatch` only.
   - Required inputs: select branch `master`, enter `v0.14.4`.
   - The GitHub connector available to the previous assistant exposed read/commit/file/PR operations but did not expose workflow dispatch. The owner may need to trigger the workflow in GitHub Actions, or Claude Code with authenticated GitHub CLI may be able to do it.
   - Do not report a backend release until the tag/release exists with tarball, `.sha256` and JSON manifest, and checksum is verified.

2. **Production backend was last known to be v0.14.3, schema 8.**
   - v0.14.4 is code/release preparation only; it has NOT been deployed to production.
   - A newer Android APK does not update the backend.
   - Do not deploy based on this handover alone. Current owner instruction for this workstream requires the exact approval phrase `I APPROVE deploy 0.14.4` after the release SHA256 is verified. No such approval is recorded here.
   - Protect production database, configuration, existing Oracle Always Free VM and running services.

3. **Android update metadata was stale at the time of handover.**
   - `scanner/app_release.json` previously still advertised 0.9.0 despite the published 0.9.2 APK.
   - This handover commit updates the repository metadata to 0.9.2. This file change is only in GitHub; production `/api/app/latest` will continue serving the deployed backend's copy until backend v0.14.4 is released and deployed through the approved process.
   - Do not claim the in-app update checker advertises 0.9.2 in production until verified against the live API.

4. **User-visible app issues / acceptance still needed**
   - Owner previously reported incomplete Vietnamese localization (including Trade Ideas tab/reasons and clipped tab labels) and inability to copy some app information.
   - PR #43 specifically adds Vietnamese chase-risk explanation; it does not prove every older untranslated phrase or copy interaction is fixed.
   - On-device acceptance must check: Vietnamese setting across all tabs/reasons/status labels; long tab/title clipping; copy/share of relevant information; update checker; stock-detail chase-risk panel; and fresh data after a daily scan.
   - Capture exact reproduction steps and fix remaining defects in a focused PR; do not assume the entire app has been localized from PR #43 alone.

### Corrections / process lessons for the next agent
- Do not confuse Android release success with backend release/deployment. They are separate workflows and artifacts.
- Do not say "deployed", "updated production", or "available in update checker" unless the live production API/VM has been checked.
- Previous status messages sometimes described work as ongoing without an actual background process. There is no persistent background execution between chat sessions; Claude must inspect GitHub Actions/PRs directly on each session and continue work rather than imply a task kept running.
- Do not infer physical-device QA from a green GitHub Actions build. Robolectric renders and CI tests are not screenshots or tests on the owner's phone.
- Do not claim a backend release exists merely because version files say 0.14.4 or a release branch exists.
- Historical docs may contain older states. This dated section is the latest verified snapshot; refresh live GitHub and production state before acting.

### Immediate next actions for Claude
1. Read `docs/MASTER_INSTRUCTION.md`, this file, `CLAUDE.md`, `DEVELOPMENT_ROADMAP.md`, `docs/RUNBOOK.md`, `docs/GAP_MATRIX.md`, `docs/FORMULAS.md`, and the Phase 5 acceptance docs.
2. Re-check master HEAD, all branches/PRs, CI and the Android 0.9.2 release.
3. Trigger or guide the owner through backend Release workflow for `v0.14.4`; verify all three release assets and SHA256.
4. Wait for exact owner approval phrase before backend deployment; then deploy only from master via the documented Deploy workflow and verify production read-only health/version/schema.
5. Update `scanner/app_release.json` is now 0.9.2 in source; ensure it is included in the backend release artifact.
6. Continue real-device acceptance and fix remaining Vietnamese/copy/clipping issues. Keep all code changes in focused PRs with tests and green master CI.

## 2026-12-06 — Claude session (verified)
- Full CI on master `a515938` (workflow_dispatch run 47591012745): 8/8 jobs green (test, vm-e2e, memory-budget, os-compat ×3, gitleaks, changes).
- **Backend release `v0.14.4` published** (Release run 47591741914) from `a515938`; assets `nasdaq-scanner-v0.14.4.tar.gz` (4,401,533 bytes),
  `.sha256`, `.json`. SHA-256 `99a66e624dff71abc8578568be3946c2c40a3c189de8f6d0cadf4b9e259b1e6e` downloaded and verified (`sha256sum -c` OK);
  the tarball contains `__version__ = "0.14.4"` and `app_release.json` latest 0.9.2.
- **Not deployed.** Production per the latest read-only Verify (run 47480268817, 2026-12-05 04:44 UTC): v0.14.3, schema 8, integrity ok,
  daily/intraday/backup ok, 0 OOM kills, 492 MB available. Deploy waits for the owner's approval (`I APPROVE deploy v0.14.4`).
- PR #44 `claude/vi-i18n-fixes` (CI + Android build green, not merged in this session): whole-word phrase replacement (fixes
  "giá đóng cửa yếus"), mid-sentence lower-casing, `{n}`/`{s}` templates, ~70 Vietnamese entries for server reasons and UI texts.
- Copy/selection: `SelectionContainer` wraps the whole content since PR #39; long-press inside clickable cards / across list items is a
  known Compose limitation. Needs the owner's exact screens before a fix (no device access here).

## 2026-12-06 afternoon — v0.14.5 LIVE, Android 0.9.3 published (Claude, verified)
- Root cause of "Check for updates says up to date on 0.9.1": production v0.14.3 served `app_release.json` latest **0.7.0**.
- PR #44 (Vietnamese i18n + no ellipsis on reasons), #45 (in-app release notes 0.9.1–0.9.3), #46 (backend 0.14.5 = 0.14.4 + metadata 0.9.3) merged by the owner.
- **Android 0.9.3** published (run 47599852488, master `6c529ba`): APK SHA-256 `683383dcb7d90dbc9ede649f567867e1564fbe4eeb10f2fa6835ba854e2c26e2`, signing cert `cab36a68…` (same as before), checksum re-verified.
- **Backend v0.14.5** released (run 47601867506, master `f734dcf`, tarball SHA-256 `1e5f52699950a7e05c630e341ee5eca8daf414c1215eeb55998fdb70b0347b46`, verified)
  and **deployed with the owner's approval** "I APPROVE deploy v0.14.5" (Deploy run 47601963897): pre-deploy backup + restore drill ok, migration rehearsal ok,
  schema 8 unchanged, `deploy v0.14.5 OK`, public `/healthz` ok.
- Post-deploy Verify (run 47602342520): version 0.14.5, integrity ok, all timers active, 496 MB available, 0 OOM kills, 35 GB disk free; flow.probe ok (aggressor_side not provided by Alpaca).
- v0.14.4 release exists but was never deployed (superseded by 0.14.5).
- Open: real-device check of 0.9.3 (owner); copy-text issue needs the owner's exact screens; flow.study needs a dashboard token to read.
- **v0.14.6 LIVE** (owner-approved 2026-12-06): release SHA-256 `6272548755566875fe5502e2b2c51af81687f4f9e42fe36b2f99b35eae78fdae`, deploy run 47622084758 OK (pre-deploy backup + restore drill OK, integrity OK, schema 8).

## 2026-12-06 evening — Android 0.9.5: reliable in-app update (Claude)
- Owner: updating from inside the app failed for every version. Causes: the app trusted only the server's stale (6 h) release info, and the button only opened a browser link.
- 0.9.5 (PR #52, release android-v0.9.5): the app also reads the public GitHub releases list directly (`core/AppUpdate.kt`, newer of server/GitHub wins); "Update now" downloads the APK in-app, verifies `.apk.sha256` and the signing key, opens Android's installer via FileProvider (`cache/updates/`); start-up prompt once per version; `REQUEST_INSTALL_PACKAGES` added. 0.9.5 itself had to be installed once by browser; later versions update in-app.

## 2026-12-07 — backend v0.14.7: dashboard also at /nasdaq (Claude)
- Owner: serve the web dashboard at `https://nst-nasdaq-scanner.duckdns.org/nasdaq` (no trailing slash; `/nasdaq/` → 308 to `/nasdaq`). `/` keeps working.
- http → https: Caddy's automatic HTTPS already redirects port 80 (opened by setup_host.sh / security list); no Caddy change.

## 2026-12-08 — backend v0.15.0: web accounts; /nasdaq removed (Claude)
- Owner: keep the web private, but sign in with named accounts (username + password, show/hide password) and manage
  accounts in a new web "Cài đặt" tab (list existing accounts, create account, delete, change own password).
- `scanner/accounts.py` + migration `0009_accounts.sql` (additive): scrypt password hashes (stdlib), session tokens stored
  only as SHA-256 (30 days), roles admin/member (only admins manage accounts), sign-in limited to 5 failures per
  username and 20 per address per 15 min. The existing API access token still works (Android app) and acts as admin:
  the owner signs in with it once ("Đăng nhập bằng mã truy cập") to create the first account.
- Owner chose NOT to make the site public (private portfolio data; Alpaca redistribution terms unverified).
- `/nasdaq` path (v0.14.7) removed again at the owner's request; the dashboard is at `/` only.

## 2026-12-08 — backend v0.15.1: no username/password rules; server-side account-set (Claude)
- Owner: no rules for usernames or passwords (only "not empty"); lost the access token, so accounts can now be created
  or reset on the VM with `sudo nsv2-admin account-set <user> --role admin` (password on stdin; RUNBOOK "Web accounts").

## 2026-12-08 — backend v0.15.2: admins change other accounts' passwords (Claude)
- Settings tab: new "Đổi mật khẩu cho tài khoản" form (pick account + new password, show/hide) and a per-row
  "Đổi mật khẩu" button. API `POST /api/accounts/{id}/password` (admin only); the target account is signed out
  everywhere except the admin's own browser when resetting their own password. Self-service "Đổi mật khẩu" unchanged.

## 2026-12-08 — Android 0.9.7: web dashboard accounts from the phone (Claude)
- The owner lost the web access token and has no laptop; Claude cloud sessions cannot reach the VM over SSH (port 22
  refused from the sandbox), and an AI session must not hold a VM private key.
- So Settings → "Web dashboard accounts" in the app uses the access token the app already stores (it acts as admin):
  list accounts, create (username, password with Show/Hide, Admin/Member), change any account's password, delete.
  Uses the existing backend endpoints (v0.15.2). Server error details (e.g. "Tên đăng nhập đã tồn tại") are now shown.

## 2026-12-09 — Android 0.9.8: layout for large phone fonts (Claude)
- Owner report: with a large system font, label/value rows (MetricLine), button rows and account rows squeezed text into
  single-letter columns with large blank areas. New `AdaptiveRow` (Components.kt): side by side when it fits, otherwise the
  value/buttons move below. Used by MetricLine, LinkRow, card headers, detail header, alert header, chart controls and Ideas
  rows; button/chip rows are FlowRow. LayoutMatrixTest has a `webaccounts` render; renders checked at 320–412 dp, font 1.0–2.0.
