# Signal evaluation: definitions and decision rules

## Signal flags (`scanner/backtest.signal_flags`)
| Flag | Condition (on the signal session, point-in-time) |
|---|---|
| daily_candidate | the production daily candidate rule |
| rvol_ge_3 | RVOL ≥ 3 |
| unusual_volume_z3 | volume z-score ≥ 3 |
| volume_accel_ge_2 | 3-day / 20-day average volume ≥ 2 |
| buy_pressure_est / sell_pressure_est | close-location ≥ 0.5 / ≤ −0.5 (an **estimate**, not trade-side volume) |
| momentum_up_5pct / momentum_down_5pct | daily change ≥ +5 % / ≤ −5 % |
| price_accel_pos | price acceleration > 5 % |
| cmf_pos / cmf_neg | CMF20 ≥ 0.1 / ≤ −0.1 |
| mfi_ge_80 / mfi_le_20 | MFI14 ≥ 80 / ≤ 20 |
| breakout_up / breakout_down | close above / below the prior 20-session high / low |
| after_consolidation | prior 10-session range ≤ 2.5 × ATR14 |
| gap_up / gap_down | open vs previous close ≥ +3 % / ≤ −3 % |
| above_sma20 / below_sma20 | close vs SMA20 of prior closes |
| overextended_up / overextended_down | (close − SMA20 of prior closes) / ATR14 ≥ +3 / ≤ −3 (v0.10.0; information only, not scored) |

Intraday VWAP, spike and time-of-day signals are only evaluated once enough intraday history exists. Today there is none, so they are not claimed.

## How results may be read
- A group with **n < 30** is shown with `insufficient_sample`. No conclusion may be drawn from it.
- "Predictive" means all of the following at 5 days, on net returns after costs:
  - the excess over all eligible stocks is positive and its 95 % CI excludes zero;
  - this holds in **both** walk-forward halves.
- The composite score "separates quality" only if out-of-sample band means rise monotonically with the band, and the out-of-sample IC is > 0.
- The score stays a **ranking, never a probability**, until a calibrated model is validated on out-of-sample data (Phase 6).

## Changing production weights
1. Propose new weights in a PR, with the backtest config and run ids.
2. They must beat the current weights out-of-sample in at least 3 consecutive weekly runs, with no worse drawdown in the strategy test.
3. Bump `SCORE_VERSION` in `scanner/signals.py` and document the change in FORMULAS.md.
4. Never change weights automatically.
