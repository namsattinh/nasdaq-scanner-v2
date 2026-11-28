# Signal state management — dynamic BUY / SELL / HOLD / WATCH (v0.13.0, strategy s1)

Code: `scanner/ideas_state.py` (engine), `scanner/decisions.py` (rules, API views), migration `0007_idea_states.sql`.

## 1. Model
- **Exactly one state per (mode, horizon, symbol)**: table `idea_states` has primary key `(mode, horizon, symbol)` and
  `state ∈ {BUY, SELL, HOLD, WATCH}`. A symbol cannot be in BUY and WATCH (or SELL and HOLD) at the same time;
  the database rejects a second row (tested).
- Internal outcomes such as `NONE`, `EXPIRED`, `INVALIDATED`, `POSITION CLOSED`, "not evaluable" and the research
  states (`AVOID`, `INSUFFICIENT DATA`, …) are recorded in the history but are never Trade Ideas groups.
- **Modes**:
  - `experimental` (horizon `*`): every rule-based state;
  - `validated` (horizons 1, 3, 5, 10, 20): the experimental state only when that decision is
    `CONSISTENT OUT-OF-SAMPLE` at that horizon in the latest backtest (in the expected direction).
  - The intraday horizon has no validation yet (always empty in validated mode). A high score or a WATCH → BUY move
    never promotes anything to validated.
- Each row stores `first_detected`, `last_evaluated`, `last_updated`, `valid_until`, `data_through`, strength, risk,
  price, reasons and the display row. Signal age = now − `first_detected`; data delay = now − `data_through`.

## 2. When states are evaluated (no manual refresh)
| Trigger | When | What changes |
|---|---|---|
| Daily scan | after the close (~17:35 ET) | all eligible NASDAQ symbols + holdings + manual WATCH |
| Intraday run | every 15 min in market hours | freshness/expiry, intraday invalidation for holdings and BUY ideas |
| Portfolio change | CSV import, manual transaction, delete, confirm, import undo | ownership → BUY/HOLD/SELL at once |
| Watchlist change | add/remove | manual WATCH |

- Every evaluation runs in **one SQLite transaction** (`BEGIN IMMEDIATE`). Concurrent writers (API + timer) are
  serialised by SQLite, and readers always see a consistent set of lists. Evaluations are idempotent: re-running
  with the same data changes nothing and sends nothing.
- Intraday monitoring priority:
  1. the daily top-N candidates;
  2. holdings (SELL first, then HOLD);
  3. BUY ideas.

  At most `MAX_EXTRA_INTRADAY` = 15 extra symbols. New opportunities across all of NASDAQ come from the daily scan.

## 3. Rules and hysteresis (separate entry and exit thresholds)
| Situation | Rule |
|---|---|
| Not held → **BUY** | `buy_rule`:<br>• constructive research state;<br>• coverage ≥ 0.6;<br>• no chase / overextension;<br>• risk < 40;<br>• avg $-volume ≥ $5M;<br>• bullish ≥ 50 and ≥ bearish + 10;<br>• no selling pressure (close location ≥ −0.3).<br>EARLY WATCH also needs unusual executed trades **and** bullish ≥ 45 **and** a non-negative session (trade count alone is never a BUY). |
| BUY stays BUY | `buy_keep` (looser):<br>• bullish ≥ 45 and ≥ bearish + 5;<br>• risk < 45;<br>• $-volume ≥ $5M;<br>• not stretched. |
| BUY → WATCH (soft) | keep rule failed on **2 evaluations with distinct data** (`EXIT_CONFIRMATIONS`), and `watch_rule` holds. |
| BUY → removed | hard invalidation **immediately**:<br>• FAILED SETUP / BEARISH SETUP / AVOID / INSUFFICIENT DATA;<br>• risk ≥ 60;<br>• coverage < 0.6;<br>• delayed intraday close below the invalidation level.<br>Soft: no potential left after the confirmations. |
| Not held → **WATCH** | `watch_rule`:<br>• state ∈ {EARLY WATCH, SETUP FORMING, BULLISH SETUP, TREND CONTINUATION, CHASE RISK};<br>• bullish ≥ 40;<br>• risk < 60;<br>• $-volume ≥ $1M;<br>• not invalidated.<br>Or the symbol is on the **manual watchlist**. |
| WATCH → BUY | as soon as `buy_rule` holds (entry is already strict; no extra delay). |
| Held → **SELL** | `sell_rule` (SELL ALL / REDUCE / TAKE PROFIT) or a delayed intraday close below the invalidation level → **immediately**, never delayed by a cooldown. |
| Held → **HOLD** | `hold_rule` (positive evidence). A purchase alone never creates HOLD. |
| HOLD stays HOLD | `hold_keep`:<br>• bullish ≥ 45;<br>• trend vs SMA20 > −2 %;<br>• coverage ≥ 0.6.<br>Otherwise a soft exit after 2 confirmations to "not evaluable" (Portfolio only). |
| SELL → HOLD | only with `hold_rule` evidence. Without it the expired SELL is removed and the holding shows as not evaluable. |
| Sold out | the remaining shares become 0. A `POSITION CLOSED` history entry is written, the symbol leaves SELL/HOLD immediately, and position alerts stop. It may re-enter BUY/WATCH on its own merits. Partial sales keep evaluating the rest. |
| Stale data | data older than `STALE_DATA_DAYS` = 5 days, or holdings not confirmed for 14 days, remove automatic states. Manual WATCH stays, with `data_stale = true`. |

Parameters are constants in `ideas_state.py` / `decisions.py`. They are research defaults, not tuned on future
data. Their effect is measured by the backtest replay (§6).

## 4. History (`idea_transitions`)
- **What is recorded**: every change, with:
  - the previous and new state, the action and the trigger;
  - timestamps and data time;
  - price, previous and new score, risk;
  - reasons, supporting and contradicting evidence, data delay;
  - owned and validated flags;
  - the strategy version (`d1/s1`).
- **Where it is shown**: the Stock Detail timeline, and `/api/symbols/{s}/history`.
- **Retention**: entries older than 730 days are deleted after each evaluation (bounded SQLite size).

## 5. Notifications (`alerts.kind = idea`)
- **When**: only when the experimental state changes, with one alert per event and deduplication on
  (symbol, transition, action, data time). An unchanged state never re-alerts.
- **Transition types**:
  - `watch_to_buy`, `new_buy`, `buy_to_watch`, `buy_to_hold`;
  - `hold_to_sell`, `holding_risk`, `sell_to_hold`;
  - `invalidated`, `position_closed`;
  - `strength_change` (same state, strength moved ≥ 15 points on new data).
- **Content**: each alert carries the symbol, previous and new state, price, strength, risk level, reason, data time
  and delay, validated/experimental, and owned.
- **Phone settings**:
  - each type can be switched on or off; experimental ones can be excluded;
  - existing quiet hours, cooldown, sound and vibration apply;
  - holding risks are Critical and may bypass quiet hours;
  - tapping a notification opens the Stock Detail.
- **Latency**: delivery is not realtime. Data is delayed SIP (≥ 20 min), the server evaluates every 15 min in market
  hours, and Android background checks run at the OS-allowed interval.

## 6. Refresh and intervals
| Interval | Value |
|---|---|
| Market data collection | daily after the close; 5-min bars every 15 min (delayed ≥ 20 min) |
| Signal evaluation | each daily scan, each intraday run, each portfolio/watchlist change |
| UI refresh (app/web) | the existing auto-refresh interval (default 30 s); a tiny `/api/ideas/version` request (ETag) decides whether the lists reload |
| Notification delivery | Android background check interval (≥ 15 min, OS-controlled) |

- A fast UI refresh does not mean realtime market data.
- When offline, the app shows cached data with the stale warning.
- WebSocket/SSE are not used for ideas: lightweight polling with conditional requests is enough and costs nothing extra on the 1 GB VM.

## 7. Backtest replay (engine 6, report `state_transitions`)
- **Method**: the backtest replays the live state machine (`owned_step` / `unowned_step`) per symbol, one step per
  session, point-in-time. A BUY is assumed bought at the next open, then evaluated as a holding until its first SELL.
- **What it reports**:
  - counts of every transition, plus forward net returns after each transition type (1, 5, 10, 20 sessions);
  - WATCH → BUY conversion rate and mean lead time;
  - the share of short-lived BUYs (BUY ending within 5 sessions: a false-positive proxy);
  - the flip rate (A → B → A within 3 sessions);
  - the share of large 10-day movers that were BUY/WATCH beforehand (missed opportunities);
  - BUY → SELL trade returns compared with holding 20 sessions.
- **Verdicts** come from `validation` (BH-FDR, out-of-sample) for the flags `decision:buy|sell|hold|watch`.
- A transition that works technically is **not** evidence of investment value.
- Not yet measured:
  - notification delivery latency (needs live data);
  - the effect of data latency on returns (needs intraday history).

## 8. Guarantees tested (`tests/test_idea_states.py`)
- **Transitions**: WATCH → BUY; BUY → WATCH with persistence; immediate invalidation; no flicker on small moves;
  BUY → HOLD only with evidence; HOLD → SELL immediately; SELL → HOLD only with evidence.
- **Ownership**: full and partial sales; POSITION CLOSED.
- **Data and preferences**: stale data expiry; manual WATCH preservation (BUY and back); intraday invalidation.
- **Modes**: validated/experimental separation; one alert per event.
- **Integrity**: no duplicate alerts or transitions on repeated evaluation; exclusivity enforced by the schema;
  persistence across restart and concurrent connections.
- **Portfolio and alerts**: CSV import → immediate re-evaluation; import undo; version bump; strength-change alert once.

## 9. v0.14.0 changes (owner decisions 2026-11-29)
- **WATCH is split** (stored in `action`):
  - **BUY WATCH** (green): not held, potential but not yet a BUY, or manually tracked;
  - **SELL WATCH** (red): held, with risk signs that are not yet a SELL. That means bearish > bullish with bearish ≥ 40,
    a price below SMA20 with bullish < 50, or SRTC ≥ 1.5 with seller imbalance.
- **Flow inputs** (`docs/TRADE_CLASSIFICATION.md`):
  - seller-dominated trades (imbalance ≤ −0.1) veto a BUY;
  - SRTC ≥ 2 with imbalance ≤ −0.2 on a falling price means SELL (REDUCE) for a holding.
- **Ranking**: BUY / BUY WATCH by BRTC, SELL / SELL WATCH by SRTC, HOLD by BRTC, falling back to the total relative trade count
  (labelled "all trades"). The default shows the top 5 per group. A list is never filled with stocks that do not qualify.
- **Scope**: only NASDAQ-listed stocks; non-NASDAQ CSV rows are ignored. Sold-out positions are hidden (their history is kept only
  for cost basis and duplicate detection).
