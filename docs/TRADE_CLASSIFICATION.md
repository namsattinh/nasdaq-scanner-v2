# Trade classification — estimated buyer / seller-initiated executed trades (v0.14.0, method `lr1`)

Code: `scanner/flow.py`, migration `0008_trade_flow.sql`, tests `tests/test_flow.py`.

## Data used (Alpaca Basic, $0)
- **Endpoints**:
  - `GET /v2/stocks/{symbol}/trades` (price `p`, size `s`, exchange `x`, conditions `c`, time `t`);
  - `GET /v2/stocks/{symbol}/quotes` (bid/ask price `bp`/`ap`, sizes `bs`/`as`, exchanges, time).
- **Feed**: always `feed=sip`, historical data ≥ 20 minutes old. There is no IEX fallback.
- **Aggressor side**: Alpaca does **not** provide an exchange-reported aggressor side, and no free legal source of one
  was found (`docs/FREE_DATA_SOURCES.md`). Every buy/sell count is therefore an **estimate**.
- **Access check**: `flow.probe` runs once per 20 h after an API (re)start. It fetches 2 minutes of AAPL trades and quotes and
  stores the fields it saw in `kv flow.probe`. The read-only Verify status shows it under `flow.probe`. No data is kept.

## Method (priority order)
1. Exchange-reported aggressor side: **not available** on the free feed.
2. **Quote rule** against the NBBO in force at the trade time. That is the latest quote with `t_quote ≤ t_trade`; a later
   quote is never used. Midpoint = (bid + ask) / 2: above it means buyer-initiated, below it seller-initiated.
3. A trade exactly at the midpoint uses the **tick rule** (Lee-Ready).
4. When there is no usable quote — none yet, older than 5 s, zero, or locked/crossed (`ask ≤ bid`) — the tick rule is used:
   an uptick means a buyer, a downtick a seller, and a zero tick keeps the previous direction. With no prior trade the trade is **unknown**.
5. If quotes cannot be fetched (budget) the remaining trades use the tick rule. Without any detail data, the daily
   OHLCV proxy (close location / CMF) remains the fallback, labelled "all trades".

Two partitions are stored per 5-minute bucket:
- `lr_*`: Lee-Ready-style (quotes plus tick);
- `tick_*`: tick rule only, always computable from trades, ~10× cheaper.

Ratios use Lee-Ready only when quotes covered ≥ 80 % of the trades in the current **and** the baseline windows (≥ 10
sessions). Otherwise they use the tick rule. The method used is shown with every figure.

**Conditions** (SIP letters as returned by Alpaca; verify against Alpaca's condition table when it changes):
- excluded, as not regular-way at print time: `T U Z W 4 7 9 H P`;
- counted but **unknown** side (auction prints): `O Q M 6 5`.

**Session**: regular session only (09:30–16:00 ET, early closes and DST from the exchange calendar).

**Not handled**: trade corrections or cancellations published after the fact (Alpaca's historical endpoint is assumed to
return final records), and off-exchange venue nuances.

## Metrics (session so far, from the open to the latest complete bucket)
- **Ratios**:
  - RTC = trades / mean(trades of the same window in up to 20 prior sessions);
  - BRTC = estimated buyer-initiated / mean of the same;
  - SRTC = estimated seller-initiated / mean of the same.
- **Shares and imbalance**:
  - buy % = buy / total; sell % = sell / total; unknown % = unknown / total;
  - imbalance = (buy − sell) / (buy + sell).
- **Quality**: classification coverage (buy + sell) / total, quote coverage, and baseline size.
- **Missing values**: `None` when fewer than 10 comparable prior sessions exist, or when the baseline mean is 0. No infinite or
  invented ratios. Only sessions holding every bucket up to the same slot are compared (same feed, method and window).
- These are counts of **executed trades (prints)**, not submitted orders, share volume or dollar volume.

## Two-stage collection (1 OCPU / 1 GB VM)
- **Stage 1**: the daily scan of all ~3,158 NASDAQ common stocks (bars and total trade count `n`).
- **Stage 2** symbols, in priority order:
  1. NASDAQ holdings;
  2. current BUY/SELL/HOLD/WATCH ideas;
  3. the top `FLOW_TOP_N` = 30 by daily relative trade count.
- **Intraday**: every 15 min, today's buckets with quotes, ≤ `FLOW_LIVE_PAGES` = 300 API pages per run.
- **After the close**:
  - completes today and scans up to 60 prior sessions, newest first, to build a same-time-of-day baseline;
  - metrics use the latest 20 complete comparable sessions from that wider 60-session lookback (minimum 10 required);
  - quotes for holdings, tick rule for the rest;
  - ≤ `FLOW_DAILY_PAGES` = 12,000 pages and time-boxed to end by 19:05 ET (before the 19:20 ET backup), resumable through `kv flow.cp.*`. It runs after the daily scan and backtest.
- **Resources**: streaming page by page with bounded memory. Only aggregates are stored (~78 rows per symbol per session).
- **Baseline build-up**: recent sessions can be incomplete at the comparison time or still downloading. The collector therefore scans beyond them, but the nightly page/time budget means historical backfill may take multiple nights. A symbol stays "being measured" until at least 10 comparable sessions have actually been collected.

## Historical replay (`flow.study`, kv `flow.study`)
- **Events**: every 15 minutes per symbol and session. Only data up to that bucket and baselines from earlier sessions are used.
- **Entry**: the open of the first 5-min bar ≥ bucket end + 25 min (data delay plus processing), i.e. when the owner could
  actually act.
- **Horizons**: 5, 15, 30, 60 and 120 min, and the session end. Returns are net of the Sharesies round-trip cost assumption.
- **Groups compared**:
  - all events (baseline);
  - total RTC ≥ 2;
  - BRTC ≥ 2 with buy imbalance (Lee-Ready, tick);
  - SRTC ≥ 2 with sell imbalance, measured as downside avoided.
- **Reliability**: n < 100 is flagged as insufficient. Events overlap, so t-stats are indicative only.
- The first results appear after the first nights of back-fill. Next-day, 3-day and 5-day horizons use the daily
  backtest engine, which already runs on ~1 year of real history.

## Limits
- No ground truth for the aggressor side is available for free, so accuracy cannot be measured directly. Published
  academic studies report roughly 75–90 % agreement for Lee-Ready on US equities, lower for fast markets. This is not verified here.
- Quote/trade timestamps come from different SIP processors, so sub-millisecond ordering is approximate.
- An estimate of buying pressure is **not** a prediction that the price will rise.
