# Phase 5 acceptance checklist

Requirements are in PHASE_5_REQUIREMENTS.md.

Status legend:
- ✅ done and tested
- 🟡 built but not yet live or not yet verified on a device
- ⏳ planned
- ✖ not feasible within the constraints (with the reason)

## Release A (Android 0.2.0 + backend 0.6.0)
| Item | Status | Evidence |
|---|---|---|
| Dark default, light and system themes; blue up / red down with ▲▼; tabular digits | 🟡 | `ui/Theme.kt`; CI build and lint |
| Logo, adaptive/themed icon, splash | 🟡 | `ic_launcher_foreground.xml`, core-splashscreen |
| Bottom nav Dashboard / Scanner / Watchlist / Alerts / Settings; state kept | 🟡 | `ui/Main.kt`; ViewModel list states |
| Dashboard: market open/closed/holiday, NZ + ET clocks, four timestamps, leaders, summaries | 🟡 | `ui/Dashboard.kt`; `/api/market` day_type (backend test) |
| Smart Value Flash rules | ✅ logic / 🟡 UI | `core/Live.kt` FlashTracker tests |
| Auto refresh 30 s, countdown, backoff, no overlap, ETag 304, background pause | ✅ logic / 🟡 UI | RefreshPolicy and EtagTest; backend 304 test |
| Settings groups, About (real build facts, Johnny_Vu), release notes | 🟡 | `ui/SettingsAbout.kt` |
| Saved filter presets, expandable rows, quick watch / chart | 🟡 | `ui/Scanner.kt` |
| Real-device test | ⏳ | android-v0.2.0 / v0.3.0 published; owner to install |

## Release B (backtesting)
| Item | Status | Evidence |
|---|---|---|
| Engine: holding periods 1/2/3/5/10/20; next-open entry; MFE/MAE; costs and slippage; CIs; PF; expectancy; distribution | ✅ | `scanner/backtest.py`, tests/test_backtest.py |
| Signal evaluation vs strategy backtest kept separate; Sharpe / Sortino only for the strategy | ✅ | BACKTESTING_SPEC.md |
| Integrity: look-ahead test, splits excluded, missing data, calendar | ✅ | tests |
| Breakdowns: signal, pairs, score, price, RVOL, volume, liquidity, volatility, regime | ✅ | report sections |
| Score analysis: IC, walk-forward, correlation, redundancy, no automatic weight change | ✅ | `score_analysis` |
| Weekly run, checkpoint/resume, versioned storage, API | ✅ | `refresh_backtest`, migration 0002, `/api/backtest` |
| Memory at 3,500 symbols × 365 days | ✅ | The daily phase (scan + evaluation + backtest) peaks at **80 MB** of the 150 MB budget; the backtest takes 182 s locally. A first version peaked at 278 MB and was fixed (compact arrays, binary checkpoint) before merge. |
| Backtest dashboards: web (Backtesting tab) + Android 0.3.0 (Backtesting screen) | ✅ web (Chromium 1280 / 390 px) / 🟡 Android device | PR #18 |
| Advanced charts (zoom, pan, crosshair, OHLC tooltip) | ⏳ | next |

## Release C
| Item | Status | Notes |
|---|---|---|
| Alert severity, read/unread, quiet hours, thresholds, sound/vibration, channels | ⏳ | |
| Background push | ⏳ | FCM is free but needs a Firebase project (owner login) and a service-account key on the VM; to be evaluated. Fallback: foreground alerts. |
| Update check via backend metadata | ⏳ | |
