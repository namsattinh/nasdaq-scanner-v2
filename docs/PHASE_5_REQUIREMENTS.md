# Phase 5 requirements (owner instruction, 2026-11-26 NZDT)

The owner's complete Phase 5 instruction, kept here so that future sessions keep every agreed function, design and rule. `docs/MASTER_INSTRUCTION.md` and the hard limits in `CLAUDE.md` still apply. Status of each item is in `docs/PHASE_5_ACCEPTANCE.md`.

Owner confirmation recorded with this instruction:
- Android app v0.1.0 was downloaded, installed and runs on a real Android phone.
- Backend v0.5.0 is live.

## 5A — Advanced backtesting and signal optimisation

### Engine
- Historical signal replay and historical candidate reconstruction.
- Forward returns over holding periods of **1, 2, 3, 5, 10 and 20** trading days.
- Per holding period:
  - win rate, average, median and return distribution;
  - MFE and MAE;
  - max drawdown, profit factor, expectancy;
  - risk-adjusted performance; Sharpe and Sortino where the method is valid;
  - signal frequency, sample size and confidence intervals;
  - benchmark comparison;
  - transaction costs and slippage simulation.
- Keep two things apart:
  - **signal evaluation**: price moves after a signal;
  - **strategy backtest**: explicit entry, exit, position sizing and capital rules.
- Never apply portfolio or strategy metrics to signal-only data.

### Data integrity
- No future data and no look-ahead.
- Check survivorship bias, selection bias and data leakage. Control overfitting.
- Handle splits and corporate actions, missing data, holidays, early closes and DST.
- Simulate the Alpaca Basic delay. Never fill at the close of the signal bar when that close was not tradable yet.
- Use only data that was knowable at the signal time.
- Check that historical results match the production scanner.
- Never assume the historical universe is exact when only today's list exists; report limits on delisted stocks and the point-in-time universe.
- Never present a backtest as a guarantee of future profit.

### Signal performance
- Evaluate each signal alone and in combination. Signals:
  - RVOL, volume spike, volume acceleration, unusual volume;
  - buy/sell pressure estimate;
  - price momentum, price acceleration;
  - CMF, MFI, A/D;
  - breakout, consolidation, gap up/down;
  - VWAP, SMA20, ATR, liquidity, volatility;
  - composite score.
- Break results down by:
  - signal type and combination;
  - score range, price range, RVOL range, volume range, liquidity range, volatility range;
  - holding period;
  - market regime and market direction;
  - time of day, if intraday history allows.
- Identify:
  - which signals predict well, which do not, and which combinations work better;
  - which market conditions matter;
  - whether the composite score separates quality.
- No strong conclusions from small samples.

### Composite score optimisation
- Methods:
  - feature importance suited to the method;
  - correlation and redundancy;
  - weight sensitivity, threshold optimisation, calibration;
  - walk-forward and out-of-sample validation;
  - benchmark comparison and robustness checks.
- Keep the optimisation data and the evaluation data separate.
- Version the configurations and the results.
- Never change production weights without reliable out-of-sample evidence.
- The score is a **ranking, not a probability**, unless a calibrated, validated model exists.

### Backtesting dashboard (web + Android)
- Show:
  - total signals, win rate, average and median return, profit factor;
  - drawdown and equity curve (simulated strategy only);
  - return distribution;
  - results by score range, signal type, combination, holding period and regime;
  - benchmark comparison;
  - sample size, confidence intervals, data coverage;
  - last calculation time, configuration and known limitations.
- Filters for period and holding period.
- Results come only from real, permitted data, or are labelled synthetic/demo. Never show made-up numbers as real results.

### Performance on the 1 OCPU / 1 GB VM
- Efficient SQLite, streaming, batches, incremental work, checkpoint and resume.
- Indexes, precomputed aggregates, pagination and caching.
- Memory caps; never load the full history into RAM.
- One heavy job at a time under the global lock. The API and the production scanner come first.
- Jobs can stop, resume and recover.
- Never run heavy backtests when someone opens a screen: the apps read stored results.

## 5B — Professional Android app and web dashboard

### Design system
- Modern financial dashboard look.
- Themes: **dark by default**, light, system.
- Colours: **blue = up, red = down**, neutral = unchanged. Never colour alone: add arrows or signs.
- Professional typography with numbers aligned; professional icons; consistent spacing.
- Compact but readable; responsive for small and large phones.
- Gentle animation and accessibility.
- Skeleton loaders plus empty, offline and error states.
- Restore the earlier agreed features: About, Smart Value Flash, Auto Refresh, Background Monitoring, Emergency Alerts. Do not claim an exact copy of the old UI without references.
- Never copy another app's logo or branding.

### Branding
- Name: **NASDAQ Scanner**. Tagline: **Intelligent Market Analysis**. Author: **Johnny_Vu**.
- Own logo, adaptive icon and splash screen.
- One consistent palette, typography, chart, button and navigation style, shared by the web dashboard and the app.

### Navigation
- Bottom navigation: **Dashboard, Scanner, Watchlist, Alerts, Settings**.
- Other screens:
  - stock details;
  - daily and intraday scanner;
  - backtesting and signal analytics;
  - about and release notes.
- Keep filters, scroll position and screen state across tab switches and refreshes.

### Dashboard
- Market:
  - status: open, closed or holiday;
  - session;
  - NZ and ET clocks.
- Data and connection:
  - data freshness and feed status;
  - last successful refresh and next-refresh countdown;
  - backend connection status.
- Content:
  - totals scanned, daily candidates, intraday top 10;
  - leaders: strongest signals, volume spike, RVOL, momentum, score, breakouts;
  - active alerts, watchlist summary, backtesting summary.
- Pre-market and after-hours analytics only if they are really supported.
- Always show **"SIP Delayed — NOT Realtime"**.
- Keep these four times apart:
  - market-data time;
  - scanner computation time;
  - app fetch time;
  - last successful refresh.

### Smart Value Flash
- Values that go up flash blue; values that go down flash red; unchanged values do not flash.
- About 600 ms with a gentle fade. Only the changed cell flashes.
- No flash on:
  - the first load;
  - sorting or filtering;
  - tab switches;
  - unchanged values;
  - null ↔ value changes.
- Compare by **symbol + metric id**, never by row position.
- Applies to:
  - price, price change, % change, volume;
  - RVOL, spike, volume acceleration;
  - buy/sell pressure estimate, momentum;
  - score and similar metrics.
- The colour shows the direction of change, not good or bad.
- Settings: on/off, duration, animation preferences, reduce motion. No continuous blinking.

### Auto Refresh
- On by default, **30 s** default interval, user-adjustable within backend-safe limits.
- Show:
  - countdown, last refresh, last successful refresh;
  - connection status.
- Manual button and pull-to-refresh.
- Reconnect automatically, with exponential backoff.
- Behaviour:
  - no overlapping requests;
  - refresh only what is needed;
  - keep the scroll position, sort and filters;
  - no full-screen flicker.
- Pause in the background and resume in the foreground.
- Settings persist; use caching or conditional requests.
- Refresh only reads backend results: never trigger Alpaca or the scanner. 30 s does not mean realtime.

### Scanner screens
- Compact cards or a table showing:
  - symbol, name, price, change, volume;
  - RVOL, spike, buy/sell pressure estimate, momentum;
  - score, rank;
  - signal badges, breakout and gap status;
  - data timestamp.
- Functions:
  - sort, advanced filters, search, filter reset, saved filter presets;
  - choose which metrics to show;
  - expandable details;
  - quick add to watchlist and quick access to charts;
  - Smart Value Flash and Auto Refresh.
- The intraday top 10 keeps the production rule. Never change ranking logic for UI reasons.

### Stock details and charts
- Charts:
  - candlestick and volume, daily and 5-min;
  - zoom, pan, crosshair, OHLC tooltip, price and time axes;
  - SMA20 overlay, and VWAP where appropriate.
- Content:
  - indicator cards;
  - score breakdown and signal explanation;
  - signal history, historical performance, backtest results;
  - watchlist add/remove and alert configuration.
- Show all the metrics:
  - RVOL, spike, volume acceleration;
  - momentum, price acceleration;
  - buy/sell pressure estimate;
  - CMF, MFI, A/D, ATR;
  - breakout, consolidation, gap.
- Light on low-end phones. No paid libraries.

### Background monitoring (prefer server-side)
- Settings: on/off, status, last check, notification permission, battery-optimisation guidance, network-failure handling.
- Evaluate FCM or another free option. Use it only if it is $0, secure, licence-compliant and light on the VM.
- No constant background polling; respect Android background limits.
- If reliable push is not possible, document it and offer foreground alerts. **No fake features.**

### Emergency alerts
- Kinds of alert: emergency, normal and watchlist.
- Alert handling:
  - severity, history;
  - read/unread, hide/unhide;
  - cooldown, duplicate prevention;
  - quiet hours, configurable thresholds.
- Alert types:
  - high RVOL, extreme spike, volume acceleration, strong momentum;
  - buy/sell pressure estimate;
  - breakout, unusual volume;
  - score threshold, watchlist signal, critical signal.
- Settings: on/off, sound, vibration, notification preferences, thresholds, cooldown, quiet hours.
- Android notification channels. Tapping a notification opens the right stock or alert.
- Never claim realtime with delayed data. No trading.

### Settings page
- **Appearance**: theme (dark, light, system); Smart Value Flash on/off and duration; animation preferences; reduce motion.
- **Data & Refresh**:
  - auto refresh on/off and interval;
  - manual refresh;
  - last refresh and connection status;
  - cache management.
- **Monitoring & Alerts**: background monitoring, emergency alerts, sound, vibration, thresholds, cooldown, quiet hours, notification preferences.
- **Connection & Security**:
  - backend URL, connection status, test connection;
  - secure token management, logout.
  - Never send the token to an unverified URL.
- **Application**: app and backend versions, check for updates, automatic update check, release notes, about.
- Preferences are stored safely and survive updates.

### About page
- Logo with this text:
  - **NASDAQ Scanner**
  - **Intelligent Market Analysis**
  - **Designed & Developed by Johnny_Vu**
  - **© 2026 Johnny_Vu**
- Real versions, not hardcoded: app version, backend version, build number, release date.
- Facts:
  - provider: Alpaca; feed: SIP delayed; infrastructure: Oracle Cloud;
  - the real technology used;
  - features and release notes.
- Notices: data limitations, privacy, research/financial disclaimer.
- A designed page, not plain text.

### Automatic update check
- Check now plus an optional automatic check.
- Show:
  - current version, latest version, update indicator;
  - release date, release notes;
  - download link, last check time.
- The repo is private:
  - never put a GitHub token in the app;
  - the backend serves minimal release metadata;
  - the user signs in to GitHub to download.
- Verify the signing identity, SHA-256, application ID, version code and version name.
- Never auto-install without consent.
- Same application ID and signing key; increasing version codes. Installs over the old version keep settings.

### Web dashboard
- Look and identity:
  - the same design system, dark/light themes and branding;
  - responsive layout.
- Live data:
  - Smart Value Flash, Auto Refresh with countdown;
  - data freshness, market and connection status.
- Features:
  - advanced filters, professional stock details;
  - backtesting dashboard and signal-performance charts;
  - about page and version info.
- Same backend and logic as Android.

## Shared rules
- Production:
  - the existing VM, SQLite database, IP and domain;
  - no new VM, no PAYG, no paid resources;
  - never delete production data, watchlist or alert history;
  - keep Android preferences and the signing key;
  - no needless downtime.
- Migrations:
  - compatible, with backup and rollback;
  - the API stays compatible with Android v0.1.0.
- No loss of scanner accuracy.
- Zero cost:
  - no paid Play account, push service or AI API;
  - no Android Studio on Windows; no Windows dependency.
  - Watch Actions minutes, cache Gradle, and avoid needless builds.
  - If something is impossible for free, document it and propose a free option.
- Security and licensing:
  - no secrets in code;
  - no Alpaca or GitHub keys in the app;
  - HTTPS only; Keystore token storage; least privilege; no secrets in logs.
  - Never commit secrets or market data. Never publish market data.
  - Never extend data distribution without permission.
  - Keep verifying the Alpaca agreement from official sources.

## Parallel production tasks
- Verify intraday on a real session.
- Monitor:
  - RAM, CPU, swap, disk and OOM;
  - cost.
- Verify:
  - off-VM backups and restore tests;
  - recovery of the signing key.
- Licensing and production acceptance, plus bug fixes.

## Testing
- **Backend**:
  - unit, integration, regression;
  - backtest formulas, data integrity, look-ahead, missing data, transaction costs;
  - memory, performance, migrations, API compatibility, security.
- **Android**:
  - unit tests, lint, UI and screenshot tests where possible;
  - navigation, auto refresh, flash, settings persistence;
  - network failure, notifications, accessibility;
  - token storage, update compatibility, APK security.
- **Web**:
  - responsive, flash, refresh, backtest dashboard;
  - authentication, browsers.
- Report honestly when no emulator or real phone was used.

## Releases
- Ship each stable part on its own:
  - **A**: UI/UX, branding, icon, splash, About, Flash, Auto Refresh, Settings.
  - **B**: backtesting engine, signal performance, backtest dashboards and screens, advanced charts.
  - **C**: background monitoring, emergency alerts, sound and vibration, update check, push if feasible.
- Every release needs:
  - green CI and tests;
  - release notes and a rollback plan;
  - no production breakage and $0.
- Signed APK published to GitHub Releases, with a direct link sent to the owner each time.

## Documents
Keep these up to date:
- CLAUDE, PROJECT_HANDOVER, DEVELOPMENT_ROADMAP;
- MASTER_INSTRUCTION, RUNBOOK, FORMULAS, GAP_MATRIX, FREE_TIER_LIMITS;
- ANDROID_DESIGN_SPEC, BACKTESTING_SPEC, SIGNAL_EVALUATION, PHASE_5_ACCEPTANCE, ANDROID_RELEASE_GUIDE.

## Phase 6 readiness (after stable backtesting)
- Prepare the data:
  - historical feature, signal and label datasets;
  - point-in-time, versioned features with quality checks.
- Prepare the evaluation:
  - train/validation/test split and walk-forward;
  - leakage prevention and an evaluation framework.
- Assess:
  - ranking, success probability, patterns;
  - regime classification, anomaly detection, ML optimisation.
- No unvalidated model in production, no paid AI, no trading.
