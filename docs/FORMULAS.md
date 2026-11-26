# Formulas, defaults and assumptions (clean-room)

All values are **proposed explicit defaults** (SCANNER_SPEC). They were not copied from the legacy system; differences from legacy are unknown by design (the old repository was not accessed). Each is covered by tests in `tests/`.

## Universe and eligibility
| Item | Default | Code |
|---|---|---|
| Source | Nasdaq Trader `nasdaqlisted.txt` (public) | `scanner/universe.py` |
| Common stock | name contains "Common Stock/Shares" or "Ordinary Shares"; not ETF/test/NextShares; no warrant/right/unit/preferred/notes/fund markers; 5-letter symbols ending W/R/U excluded | `classify()` |
| ADRs | **excluded** by default (`INCLUDE_ADR=false`), conservative | config |
| Unknown names | excluded (conservative), reported as `unknown` | |
| Truncation guard | refuse refresh if new list < 50% of active symbols, or footer missing | `refresh_universe()` |
| Delisting | metadata archived to `symbol_archive`, `active=0`; bars and alerts retained | |
| **Global eligibility** (ranking/scanner/websocket/alerts) | common stock AND price ≥ 1 AND avg20 volume ≥ 100,000 | `scan.is_eligible()` |

## Daily candidates (subset of eligible)
price 1–100 USD, completed daily volume ≥ 500,000, RVOL ≥ 1.5, |move| ≥ 3%, avg20 volume ≥ 100,000.
- **Daily RVOL** = completed session volume / mean volume of the previous 20 **exchange sessions** (calendar-based).
- If any of those 20 sessions has no bar (halt, new listing) → RVOL and avg20 are **unavailable** (None), the symbol cannot be a candidate.
- **Move** = close / previous session close − 1; unavailable if the previous session bar is missing.
- **Rank**: RVOL desc, then |move| desc, then symbol.
- Unfinished current daily bar is never ingested or ranked (session close must be ≤ now − 20 min).
- Intraday top N = first ≤10 ranked candidates, used for the **next** session.

## Intraday (5-minute bars, regular session only)
- **Slot RVOL** = completed 5-min bar volume / mean of the same ET slot over up to 20 prior sessions; needs ≥10 samples.
- **Spike** = bar volume / mean of the up to 12 preceding bars in the same session; needs ≥6.
- **Momentum** = close / close of the bar 15 minutes earlier (same session) − 1.
- **Close-location pressure proxy** = (2·close − high − low)/(high − low); None if range is zero. This is an OHLC proxy, **not** trade-side buy/sell volume.
- **CMF20, MFI14, A/D**: standard Chaikin/MFI formulas. Zero-range bars contribute 0 money-flow multiplier (standard convention); zero total volume → None.
- Alert `intraday_volume`: eligible AND slot RVOL ≥ 3.0 AND (spike ≥ 2.0 or spike unavailable). Thresholds via env.
- Alert quality label: `low_price` (<$2), `low_liquidity` (bar volume < 5,000), else `normal`. Alerts are filtered/suppressed, **never deleted**.
- Alert cooldown (v0.3.0): an `intraday_volume` alert for a symbol whose last *shown* alert in the same session is less than `INTRADAY_ALERT_COOLDOWN_MIN` (default 30) minutes earlier (by bar time) is still stored, but auto-suppressed with `details.suppressed_reason`. The scanner metrics and thresholds are unchanged. Set the value to 0 to disable.
- Signal evaluation (v0.3.0, `scanner/evaluate.py`): point-in-time re-application of the daily candidate rule over the stored history, using only bars ≤ the signal session.
  - Entry = next session open; exit = close h ∈ {1, 5, 10} sessions after the signal; return = exit/entry − 1.
  - A missing bar or an incomplete horizon gives `None`, never 0.
  - Groups: all candidates, up-move, down-move. Baseline: all eligible symbol-sessions (mean, hit rate, stdev; no median, to keep memory bounded).
  - Includes archived/delisted symbols that have bars.
  - Limitations: residual survivorship, today's classification, no costs or slippage.
  - Runs after every daily scan; also `scanner evaluate`.

## Feed
- Alpaca Basic, **SIP historical only**, `completed_end = now − 20 min`. No IEX fallback anywhere (client rejects any other feed). Every run/alert stores `feed` and `realtime=false`.
- Dashboard refresh: WebSocket push every 30 s (no Alpaca streaming, because Basic realtime is IEX-only — assumption, verify).

## Collector
- Checkpoint `scan_state.last_ts` advances only inside the same transaction that stores the bars.
- Overlap 3 days; caps: daily 365 days, intraday 60 days (initial intraday 45 days).
- Mixed batch: symbols whose start dates are within 35 days share one request; window starts at the earliest.
- Failed multi-symbol batch → retried per symbol over each symbol's full window.
- Backoff cycles 0,0,1,3,7 × cadence (daily 1 day, intraday 15 min), capped at 6 h.
- 401/403 = `AuthError`: aborts run, not counted as symbol failure. 429/5xx: up to 5 attempts, exponential, honours Retry-After, ≤60 s each.

## Calendar
Rule-based NYSE/Nasdaq holidays (incl. Juneteenth from 2022, Good Friday, Saturday-New-Year rule), early closes (Jul 3, day after Thanksgiving, Dec 24), ad-hoc closures list, DST via `zoneinfo`. `scanner.cli calendar-check` stores Alpaca calendar differences as overrides, which take precedence.

## Configuration
All thresholds above can be overridden with env variables in `/etc/nasdaq-scanner-v2/scanner.env`: `SCAN_PRICE_MIN`, `SCAN_PRICE_MAX`, `SCAN_VOLUME_MIN`, `SCAN_RVOL_MIN`, `SCAN_ABS_MOVE_MIN`, `SCAN_AVG20_VOLUME_MIN`, `SCAN_BASELINE_SESSIONS`, `ELIG_PRICE_MIN`, `ELIG_AVG20_VOLUME_MIN`, `INCLUDE_ADR`, `INTRADAY_RVOL_ALERT`, `INTRADAY_SPIKE_ALERT`, `INTRADAY_ALERT_COOLDOWN_MIN`. The defaults are the owner-approved MVP rules (2026-11-25).
