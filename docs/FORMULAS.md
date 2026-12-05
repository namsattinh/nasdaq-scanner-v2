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
- **CMF20, MFI14, A/D**: standard Chaikin/MFI formulas. Intraday (v0.11.0): computed from the **current session's** 5-min bars only (no overnight gap mixed in); `None` until 20 / 15 bars exist. Zero-range bars contribute 0 money-flow multiplier (standard convention); zero total volume → None.
- Evaluation coverage (v0.10.0): every completed 5-min bar of the current session that was not evaluated before is checked (checkpoint `kv intraday.last_eval.<SYMBOL>`). Before, only the newest bar of each 15-minute run was checked, so 2 of 3 bars were never considered for alerts. The ranking still describes each symbol's newest bar.
- Alert latency (v0.10.0): `details.bar_end_utc`, `details.detected_at`, `details.detect_latency_s` = scan time − bar end (≥ 20 min by the SIP delay).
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

## Advanced signals and composite score (v0.5.0, `scanner/signals.py`)
Inputs: the signal session's bar plus the prior completed sessions in its 20-session baseline window. Nothing after the session is used. Missing or insufficient data gives `None`, never 0.

| Signal | Formula | Default |
|---|---|---|
| Gap | open / previous close − 1; `gap_up` ≥ +3 %, `gap_down` ≤ −3 % | 3 % |
| ATR14 % | mean of the last 14 true ranges / close; TR = max(H−L, \|H−Cprev\|, \|L−Cprev\|) | 14 |
| Volume z-score | (V − mean(prior 20 V)) / sample stdev(prior 20 V); `unusual_volume` = z ≥ 3. Stdev 0 → None | 20, 3σ |
| Volume acceleration | mean volume of the last 3 sessions (incl. today) / mean of the prior 20 | — |
| Price acceleration | ROC5 now − ROC5 ending 5 sessions ago (ROC5 = C / C₋₅ − 1) | 5 |
| Breakout | `breakout_up`: close > max(high) of the prior 20; `breakout_down`: close < min(low) of the prior 20 | 20 |
| Consolidation | high−low range of the prior 10 sessions / ATR14 ≤ 2.5 → `consolidating` | 10, 2.5 |
| Trend | close / SMA20(prior closes) − 1 | 20 |
| Extension (v0.10.0) | (close − SMA20(prior closes)) / ATR14; `extension_atr_prev` = same for the previous close. **v0.11.0:** `overextended_up` = extension ≥ +3 **and** previous ≥ +2 (multi-day stretch); `overextended_down` mirrored. A first-day breakout out of a tight base is no longer flagged (audit finding). **Information only: not part of the score** | 3 / 2 ATR |
| Liquidity | avg20 dollar volume = mean(close × volume) of the prior 20 | — |
| VWAP (intraday) | **v0.11.0, same rule on backend and Android chart:** Σ(p × volume) / Σvolume over the session's regular 5-min bars, p = the bar's feed VWAP (Alpaca `vw`) when present, else typical price (H+L+C)/3; zero-volume bars add nothing; `price_vs_vwap` = price / VWAP − 1 | — |

**Composite score (0–100):** a heuristic rank of unusual activity, built from published components. **It is not a probability of success.**
- Direction d = sign of today's move. Directional parts count in that direction, so strong down-moves rank like strong up-moves.

| Component | Points |
|---|---|
| RVOL | 25 · clamp(RVOL / 5) |
| Unusual volume | 10 · clamp(z / 4) |
| Move | 15 · clamp(\|change\| / 10 %) |
| Close location | 10 · clamp((CL·d + 1) / 2) |
| Breakout in the move's direction | 15 |
| Volume acceleration | 10 · clamp((VA − 1) / 2) |
| Money flow | 10 · clamp(CMF20·d / 0.3) |
| Liquidity (avg20 dollar volume ≥ $5 M) | 5 |

- A missing input gives 0 points and lowers `coverage` (the share of weights that had data).
- The API returns every component, so each rank can be explained.
- The past behaviour of each score band is measured in the weekly evaluation (`score_buckets`: forward returns by score band, point-in-time).
- The daily candidate rule (MVP) is unchanged. The score only adds a second, documented ordering (`/api/ranking`).

## Alert severity and notification rules (Android 0.4.0, `android/core/.../Alerts.kt`)
Severity is derived on the phone from server fields; the server's alert rules are unchanged.

| Alert | Severity |
|---|---|
| `daily_candidate` | Info |
| `intraday_volume` | Warning |
| `intraday_volume` with slot RVOL ≥ 8 (`details.rvol_slot`, else `score`) or `details.spike` ≥ 6 | Critical |
| Critical alert whose quality is not `normal` (low price or low liquidity) | capped at Warning |
| Unknown kinds | Info |
| Missing values | never raise severity |

A new alert (id above the last notified id) becomes a notification only if ALL of these hold:
- it is not suppressed;
- daily candidates are enabled, when it is one;
- its severity ≥ the minimum severity (default Warning);
- slot RVOL ≥ the user threshold (default 0 = server rule only);
- it is on the watchlist, when "watchlist only" is set;
- it falls outside quiet hours (default 22:00–07:00 NZ). The window wraps past midnight, and Critical alerts bypass it by default;
- that symbol had no notification within the cooldown (default 30 min), on top of the server cooldown.

Unread state: ids ≤ "read up to", plus at most 500 individually read ids.

## Ranking order and missing scores (v0.11.0)
- `/api/ranking` and the app: rows **with** a score first (score desc), then rows **without** a score (RVOL desc), then symbol.
- A missing score is never treated as 0. Before v0.11.0 a real score of 0.0 was sorted as missing, and a scan made by a backend older than the score (v0.5.0) was ordered alphabetically.
- The response carries `scored` (rows with a score). When it is 0, the note explains that the run predates the score.

## Daily feature snapshot (v0.11.0, table `daily_features`)
- One row per **eligible** symbol and session, with `feature_version` "1", `score_version`, `computed_at`, `data_through`, `coverage`, `candidate`, and the compact features JSON (6 significant digits; missing = null).
- `INSERT OR IGNORE`: the first computation is the point-in-time record; re-scans never rewrite it.
- Purpose: out-of-sample validation and the Phase 6 data set. Size is about 1,800 rows/day, about 0.6 KB each.

## Setups — experimental research layer (R2, v0.12.0, `scanner/setups.py`, SETUP_VERSION "x1")
Computed in the daily scan for every eligible symbol, from the same point-in-time window (signal session + 20 prior sessions).

These are **research labels**:
- not trading instructions;
- not probabilities;
- not used by the default ranking;
- `validation: NOT VALIDATED` until the backtest (flags `early:*`, `state:*`) says otherwise.

Unavailable data is listed and never guessed: quote/spread, float, market cap, fundamentals, news/earnings calendar.

**Early / risk flags** (None when inputs are missing):

| Flag | Rule |
|---|---|
| volatility_contraction | ATR5 / ATR14 < 0.7 |
| volume_dry_up | volume < 0.6 × avg20 while consolidating |
| near_resistance | close ≥ 97 % of the 20-session high, no breakout today |
| quiet_accumulation | \|move\| < 3 %, CMF20 > 0.05, volume acceleration ≥ 1.2, consolidating, close location > 0, at/above SMA20 |
| early_volume_expansion | RVOL ≥ 2 with \|move\| < 2 % |
| improving_money_flow | CMF10 now − CMF10 five sessions earlier > 0.1 |
| pre_breakout_setup | near_resistance AND (volatility_contraction OR consolidating) AND CMF20 ≥ 0 |
| breakout_confirmation | yesterday closed above its prior 19-session high, and today still closes ≥ that level on volume ≥ avg20 |
| failed_breakout | yesterday broke out, and today closes back below the level |
| gap_fade | gap ≥ +8 % and close location ≤ −0.3 |
| trend_continuation | close > SMA20, rising SMA (last 10 vs first 10), higher lows, not overextended |
| distribution_proxy | ≥ 3 high-volume closes in the bottom quarter of the range in 10 sessions |
| chase_risk | overextended_up, OR (MFI ≥ 85 AND extension ≥ 2.5 ATR AND ≥ 8 % above SMA20) |
| pullback_retest | **not computed** (needs a lookback longer than the 20-session window): always None |

**Chase-risk explanation shown in Android stock details:** current close and SMA20 are displayed with distance = close / SMA20 − 1. Reference bands are LOW < 5%, MEDIUM 5–8%, HIGH ≥ 8%; an extension of ≥ 3 ATR also raises the band to HIGH, and ≥ 2.5 ATR raises it to at least MEDIUM. These are transparent caution bands, not statistically calibrated probabilities or buy/sell rules. The existing chase-risk detection and BUY exclusion remain unchanged.

**Scores (0–100 each, heuristic):**
- **bullish / bearish:** mirrored components: trend 15, close location 10, money flow (CMF) 15, breakout/breakdown 15, setup 15, acceleration 10, move 10, volume confirmation on an up/down day 10.
- **strength** (how unusual, direction-free) = 40·RVOL/5 + 30·z/4 + 30·(VA−1)/2.
- **risk:**
  - liquidity: $ volume < $1M → 25; < $5M → 15;
  - low price: < $2 → 25; < $5 → 15;
  - volatility: ATR% > 8 % → 15; > 5 % → 8;
  - chase: 20, or 8 when extension ≥ 2.5;
  - gap: > 10 % → 10, plus 15 for a gap fade;
  - abnormal move: RVOL ≥ 10 and \|move\| ≥ 30 % → 15;
  - capped at 100.
- **coverage** = share of bullish components with data.

**States** (first match wins): INSUFFICIENT DATA → AVOID → FAILED SETUP → CHASE RISK → BEARISH SETUP → EXIT WATCH → BULLISH SETUP → TREND CONTINUATION → SETUP FORMING → EARLY WATCH → none.

| State | Condition |
|---|---|
| INSUFFICIENT DATA | fewer than 20 prior sessions, or bullish coverage < 0.6 |
| AVOID | price < $2, OR $ volume < $1M, OR risk ≥ 60 |
| FAILED SETUP | failed_breakout or gap_fade |
| CHASE RISK | chase_risk |
| BEARISH SETUP | bearish ≥ 60 and bearish > bullish + 15 |
| EXIT WATCH | previous state BULLISH SETUP / TREND CONTINUATION AND (close < SMA20 OR distribution_proxy) |
| BULLISH SETUP | breakout_confirmation, OR (breakout_up AND bullish ≥ 60) |
| TREND CONTINUATION | trend_continuation AND bullish ≥ 45 |
| SETUP FORMING | pre_breakout_setup (or pullback_retest) |
| EARLY WATCH | quiet_accumulation, OR early_volume_expansion, OR (volume_dry_up AND near_resistance) |

**Each state carries:**
- supporting reasons, contradicting reasons and risks;
- the invalidation rule and level (breakout level, SMA20, or breakout level − 1 ATR);
- `since`, `age` (consecutive sessions in that state) and the previous state.

**Storage and alerts:**
- Stored once per (session, symbol, version) in `signal_states` (migration 0004).
- A `setup` alert is created only on a transition **into** BULLISH SETUP, SETUP FORMING, FAILED SETUP, CHASE RISK, EXIT WATCH or BEARISH SETUP.
- **API:** `/api/setups` (latest session, counts per state; filter `state`) and `/api/symbols/{s}/setup` (latest + 20-session history).

## Trade count — executed trades, not orders (v0.13.0, FEATURE_VERSION "2")
Alpaca bar field `n` (stored in `bars.trade_count`) is the number of **executed trades (prints)** in the bar. It is
**not** the number of orders: order count, order flow and order book are not available on Alpaca Basic.
- `relative_trade_count` = trades(session) / mean(trades of the 20 prior complete sessions). `None` unless all 20
  baseline sessions have a trade count (never 0-filled).
- `trade_count_z` = (trades − mean20) / stdev20 (`None` if stdev = 0 or baseline incomplete).
- `trade_count_accel` = trades(session) / mean(trades of the 5 prior sessions).
- `avg_trade_size` = volume / trades; `relative_trade_size` = avg_trade_size / mean20(avg_trade_size).
  Low relative trade size with high relative trade count can indicate broad (retail-like) participation; it is a
  descriptive statistic, not evidence of who traded.
- Intraday: `rel_trade_count_slot` = trades in this 5-minute slot / mean of the same slot in prior sessions (needs ≥ 10).
- Backtest flags: `rel_trade_count_ge_2`, `trade_count_accel_ge_1_5`.

## Portfolio (v0.13.0, `scanner/portfolio.py`)
- Average-cost method in trade currency (USD). BUY: shares += q, cost += q·price + fee.
  SELL: realised += q·price − fee − q·avg_cost; cost −= q·avg_cost. Fractional shares supported (EPS 1e-9).
- Unrealised = shares · last price − cost basis; `None` when no price exists (never 0). Total return = realised + unrealised.
- `invested_nzd` uses each transaction's own NZD/USD rate plus its FX fee; `None` if any buy lacks a rate.
  Current NZD value is not shown: no live USD/NZD rate on the data feed.
- A sell larger than the recorded shares is reported in `problems` and capped (no negative holdings).
- Market: NASDAQ (or unknown, for manual entries) is `scanner_coverage = true`; other US markets are held but not scanned.
- Holdings older than `STALE_DAYS` (14) since the last import/confirm are **not** used for SELL/HOLD.

## Decisions — BUY / SELL / HOLD (v0.13.0, `scanner/decisions.py`, DECISION_VERSION "d1")
Built on the R2 research state, scores and trade-count features of the latest session.
- **BUY** (not held): state ∈ {BULLISH SETUP, SETUP FORMING, TREND CONTINUATION, EARLY WATCH}; coverage ≥ 0.6;
  no chase-risk / overextended flag; risk < 40; avg $-volume ≥ $5M; bullish ≥ bearish + 10; bullish ≥ 50
  (EARLY WATCH instead needs relative trade count ≥ 1.5 or trade-count acceleration ≥ 1.5).
  Stage: EARLY WATCH/SETUP FORMING = early, BULLISH SETUP = confirming, TREND CONTINUATION = established.
- **SELL** (held only), first match: SELL ALL = FAILED SETUP, BEARISH SETUP or AVOID with risk ≥ 60;
  REDUCE = EXIT WATCH, distribution proxy, or bearish ≥ 50 and > bullish + 10 below SMA20;
  TAKE PROFIT = position up ≥ 10 % and chase-risk / overextended. Ranked by priority (SELL ALL > REDUCE > TAKE PROFIT).
- **HOLD** (held only, no SELL condition): state ∈ {BULLISH SETUP, TREND CONTINUATION, SETUP FORMING}, or above SMA20
  with bullish ≥ 50 and > bearish + 10. Otherwise the stock is shown in Portfolio only (no default HOLD).
- **Validation gating**: backtest flags `decision:buy|sell|hold` (holdings-independent conditions; ENGINE_VERSION 5).
  Official only if the verdict at the chosen horizon is CONSISTENT OUT-OF-SAMPLE **and** in the expected direction
  (BUY/HOLD excess > 0, SELL excess < 0). Otherwise shadow mode. Intraday horizon: no validation yet (always shadow).
- **Expected net return** (validated only) = backtest mean net at the horizon − Sharesies round-trip cost.
  Win rate and CIs come from the same backtest group. **Risk-adjusted** = expected net / (risk + 10).
- **Sharesies costs (assumptions, env-configurable)**: brokerage per order = min(1.9 % × value, US$5)
  (`SHARESIES_US_FEE_PCT`, `SHARESIES_US_FEE_CAP_USD`); FX 0.5 % each way (`SHARESIES_FX_FEE_PCT`); slippage
  10 bps each way (`IDEAS_SLIPPAGE_BPS`); reference order US$500 (`IDEAS_ORDER_USD`). Round trip =
  2·brokerage/value + 2·FX + 2·slippage. The 1.9 % / US$5 cap is consistent with the owner's Sharesies transaction report (2026-11-28); the FX fee is not in that report and stays an assumption.
- **Levels** (detail screen): stop reference = invalidation level if below price, else price − 1.5·ATR14;
  targets = 1R/2R/3R scenarios from that stop. References, not forecasts.
- **Alerts**: kind `idea`, only when an official idea appears or changes action (one per symbol per session).

## Dynamic states (v0.13.0, `scanner/ideas_state.py`, strategy s1)
See `docs/SIGNAL_STATE_MANAGEMENT.md` §3 for the full table.
- Entry BUY (`buy_rule`):
  - bullish ≥ 50 and ≥ bearish + 10;
  - risk < 40, avg $-volume ≥ $5M, coverage ≥ 0.6;
  - no chase/overextension;
  - close location ≥ −0.3.
- EARLY WATCH entry also needs relative trade count or acceleration ≥ 1.5, **plus** bullish ≥ 45 and change ≥ 0.
- Keep BUY (`buy_keep`):
  - bullish ≥ 45 and ≥ bearish + 5;
  - risk < 45, $-volume ≥ $5M;
  - not stretched.
- WATCH (`watch_rule`):
  - research state ∈ {EARLY WATCH, SETUP FORMING, BULLISH SETUP, TREND CONTINUATION, CHASE RISK};
  - bullish ≥ 40, risk < 60, $-volume ≥ $1M;
  - not invalidated.
- Invalidation (`invalidated`, immediate exit):
  - research state ∈ {FAILED SETUP, BEARISH SETUP, AVOID, INSUFFICIENT DATA};
  - or coverage < 0.6, or risk ≥ 60;
  - or a delayed intraday close below `invalidation_level`.
- Keep HOLD (`hold_keep`): bullish ≥ 45, trend vs SMA20 > −2 %, coverage ≥ 0.6.
- Soft exits need `EXIT_CONFIRMATIONS` = 2 evaluations on distinct data. Expiry: data older than 5 days.
- Strength alert: the same state, with |Δ strength| ≥ 15 on new data.
