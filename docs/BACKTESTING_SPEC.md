# Backtesting specification (Phase 5A)

Code: `scanner/backtest.py`. Tests: `tests/test_backtest.py`. Scheduling: `workers.refresh_backtest`, run weekly after the daily scan under the heavy-job lock. CLI: `scanner backtest`. API: `/api/backtest` and `/api/backtest/runs`.

## Two separate analyses
| | Signal evaluation | Strategy backtest |
|---|---|---|
| Question | What did prices do after a signal? | What would one fixed rule set have returned? |
| Unit | every eligible symbol-session (event) | non-overlapping cohorts every `hold` sessions; **long only, up-move daily candidates** (engine v2, v0.10.0). Before v2, falling candidates were bought too, which mixed momentum and mean-reversion in one result |
| Metrics | n, win rate (Wilson 95 % CI), mean / median / p10–p90, mean 95 % CI, profit factor, expectancy, MFE / MAE, excess vs all-eligible | equity curve, total return, max drawdown, period win rate, annualised Sharpe / Sortino (≥ 8 periods), benchmark |
| Portfolio metrics | **never** | yes |

## Timing (no look-ahead)
- **Decision** uses bars up to and including the signal session. This is the same `metrics_for_session` code as the production scanner.
- **Entry** is the next session's **open**. The daily scan finishes after the close plus the 20-minute SIP delay, so the signal bar's close was never tradable.
- **Exit** is the close of session t+h, for h ∈ {1, 2, 3, 5, 10, 20}.
- **MFE / MAE** are max(high) / entry − 1 and min(low) / entry − 1 over sessions t+1 … t+h.
- **Costs**: net = gross − (cost_bps + 2 × slippage_bps) / 10⁴. Defaults are 10 bps round trip and 5 bps slippage per side.

## Data integrity
- **Holidays, early closes and DST** come from the exchange calendar (`MarketCalendar`).
- **Missing bars**:
  - a missing entry bar → the event is counted as `missing_entry_bar` and has no outcome;
  - a gap inside the window → that horizon and all longer ones are `None`, never 0.
- **Splits / corporate actions** (engine v3): bars are raw (unadjusted). A window is excluded (`excluded_corporate_action`) only when an overnight ratio is within 2 % of a common split ratio (2–50, forward or reverse) **and** that day's dollar volume is 0.2–5× the prior 20-day average. A split keeps dollar volume normal; a crash does not.
  - Other jumps above 45 % are genuine moves: they are **kept** and counted as `extreme_gap_kept`.
  - Without volume context, the old conservative rule applies.
- **Survivorship**: the universe is the common stocks in this database, including archived ones. Stocks delisted before collection began are missing; this is reported in `integrity` and `limitations`.
- **Classification**: today's classification is used, not the historical one; this is reported.
- **Selection / leakage**:
  - flags and score buckets use only point-in-time data;
  - regime labels use only cross-sectional data up to that session;
  - the walk-forward split is chronological.

## Breakdowns
- By signal (`signal_flags`, defined in SIGNAL_EVALUATION.md) and by signal pair; the top 25 pairs with n ≥ 30 at 5 days.
- By composite score band, price, RVOL, volume, liquidity (average 20-day dollar volume) and volatility (ATR14 %).
- By market regime: the 20-session trend of the equal-weight mean daily change, and the direction of that session's mean change.
- Time of day is not available (no intraday history yet).

## Score analysis
- **Information coefficient**: the Spearman correlation between each feature or the score and the net return at 1, 5 and 10 days.
- **Walk-forward**:
  - the score IC and the score-band means are reported separately for the in-sample part (the first 60 % of signal sessions) and the out-of-sample part (the last 40 %);
  - the IC and walk-forward use a deterministic 10 % event sample.
- **Feature correlation** on the same sample. Pairs with |ρ| ≥ 0.8 are flagged as redundant.
- **Production weights are never changed automatically.** A change needs better out-of-sample results across several weekly runs, documented in SIGNAL_EVALUATION.md.

## Resources (1 OCPU / 1 GB)
- **Streaming**: one symbol's bars at a time.
- **Memory**:
  - statistics are running sums plus 0.25 % histogram bins (1,200 integers per group and horizon);
  - candidate events are kept for the strategy (about 50 per day);
  - the 10 % sample is kept for the IC.
- **Checkpoint**: saved every 400 symbols to `/var/lib/nasdaq-scanner-v2/backtest.checkpoint.json` and resumed when the config and data range match.
- **Storage**: results go to the `backtest_runs` table (additive migration 0002); the last 10 runs are kept.
- **Apps** only read stored results; nothing is computed on request.
- **Budget**: the membench `daily` phase includes the evaluation and the backtest at 3,500 symbols × 365 days.

Measured: 3,500 symbols × 365 days → daily phase peak 80 MB (budget 150 MB), backtest 182 s on the CI/dev machine. The VM is slower (burstable 1/8 OCPU), so expect several minutes, once a week.

## Validation section (engine v3, v0.11.0)
`report.validation` is described in SIGNAL_EVALUATION.md. It contains:
- session-clustered Newey-West t-tests, Benjamini-Hochberg q-values and verdict labels;
- out-of-sample signs;
- excess vs QQQ;
- cost and tiered-spread sensitivity;
- the rolling walk-forward of the score IC.

The strategy (engine v2+) is long-only on up-move candidates. `scanner.cli status` → `workers.backtest` carries a compact aggregate summary (no market data rows), which the read-only Verify workflow prints.
