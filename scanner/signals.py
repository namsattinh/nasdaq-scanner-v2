"""Advanced daily signals and an explainable composite score (Phase 4). See docs/FORMULAS.md §Signals.

All inputs are the signal session's bar plus up to 20 PRIOR completed sessions (no look-ahead).
Missing or insufficient data gives ``None``, never 0. The composite score is a heuristic RANK
(0-100) built from published components; it is NOT a probability of success. Its historical
behaviour is measured separately by ``scanner.evaluate`` (forward returns by score bucket).
"""
from __future__ import annotations

import math
from typing import Sequence

from .indicators import Bar, cmf, mean

BASELINE = 20
ATR_PERIOD = 14
CONSOLIDATION_LOOKBACK = 10
LIQUID_DOLLAR_VOLUME = 5_000_000          # avg20 close x volume, USD
SCORE_VERSION = "1"
OVEREXTENDED_ATR = 3.0                    # |close - SMA20| >= 3 ATR14: chase / stretch risk flag (not scored)
OVEREXTENDED_PREV_ATR = 2.0               # ...and the previous close was already >= 2 ATR away (multi-day stretch)
OVEREXTENDED_MIN_PCT = 0.08               # ...and >= 8 % from SMA20 (a calm uptrend with a tiny ATR is not a chase)

# component -> max points (sum = 100); see score() for each formula
WEIGHTS = {
    "rvol": 25, "unusual_volume": 10, "move": 15, "close_location": 10,
    "breakout": 15, "volume_acceleration": 10, "money_flow": 10, "liquidity": 5,
}


def _clamp01(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def true_range(cur: Bar, prev_close: float | None) -> float:
    if prev_close is None:
        return cur.high - cur.low
    return max(cur.high - cur.low, abs(cur.high - prev_close), abs(cur.low - prev_close))


def atr(bars: Sequence[Bar], period: int = ATR_PERIOD) -> float | None:
    """Simple average of the last ``period`` true ranges (needs period+1 bars)."""
    if len(bars) < period + 1:
        return None
    trs = [true_range(bars[i], bars[i - 1].close) for i in range(len(bars) - period, len(bars))]
    return sum(trs) / period


def volume_zscore(volume: int | None, prior: Sequence[int], required: int = BASELINE) -> float | None:
    """(volume - mean(prior)) / stdev(prior), sample stdev; None if < required or stdev = 0."""
    if volume is None or len(prior) < required:
        return None
    m = sum(prior) / len(prior)
    var = sum((v - m) ** 2 for v in prior) / (len(prior) - 1)
    if var <= 0:
        return None
    return (volume - m) / math.sqrt(var)


def gap_pct(open_: float | None, prev_close: float | None) -> float | None:
    if open_ is None or not prev_close:
        return None
    return open_ / prev_close - 1


def roc(closes: Sequence[float], n: int, offset: int = 0) -> float | None:
    """Rate of change over n sessions, ending ``offset`` sessions before the last close."""
    end = len(closes) - 1 - offset
    start = end - n
    if start < 0 or not closes[start]:
        return None
    return closes[end] / closes[start] - 1


def daily_signals(seq: Sequence[Bar], complete: bool) -> dict:
    """seq = prior bars (oldest first) + the signal bar last. ``complete`` = full 20-session baseline."""
    cur = seq[-1]
    prior = list(seq[:-1])
    prev_close = prior[-1].close if prior else None
    vols = [b.volume for b in prior]
    closes = [b.close for b in seq]
    out: dict = {"score_version": SCORE_VERSION}
    out["gap_pct"] = gap_pct(cur.open, prev_close)
    a = atr(seq)
    out["atr14_pct"] = (a / cur.close) if a is not None and cur.close else None
    out["volume_z"] = volume_zscore(cur.volume, vols) if complete else None
    # Volume acceleration: mean volume of the last 3 sessions (incl. today) / prior-20 average.
    if complete and len(prior) >= BASELINE:
        base = mean(vols[-BASELINE:])
        last3 = mean([b.volume for b in seq[-3:]])
        out["volume_acceleration"] = (last3 / base) if base else None
        out["avg20_dollar_volume"] = mean([b.close * b.volume for b in prior[-BASELINE:]])
        hi, lo = max(b.high for b in prior[-BASELINE:]), min(b.low for b in prior[-BASELINE:])
        out["breakout_up"] = cur.close > hi
        out["breakout_down"] = cur.close < lo
        sma20 = mean([b.close for b in prior[-BASELINE:]])
        out["trend_vs_sma20"] = (cur.close / sma20 - 1) if sma20 else None
        # Overextension (information only, NOT part of the score): distance from SMA20 in ATR units.
        out["extension_atr"] = ((cur.close - sma20) / a) if (sma20 and a) else None
        # Same distance for the PREVIOUS close (same SMA20/ATR reference). A chase risk is a stretch that already
        # existed before today; a first-day breakout out of a tight base is not (v0.11.0, audit finding).
        out["extension_atr_prev"] = ((prior[-1].close - sma20) / a) if (sma20 and a) else None
    else:
        out.update(volume_acceleration=None, avg20_dollar_volume=None, breakout_up=None, breakout_down=None,
                   trend_vs_sma20=None, extension_atr=None, extension_atr_prev=None)
    # Price acceleration: 5-session ROC now minus the 5-session ROC that ended 5 sessions ago.
    r_now, r_then = roc(closes, 5), roc(closes, 5, offset=5)
    out["roc5"] = r_now
    out["price_acceleration"] = (r_now - r_then) if r_now is not None and r_then is not None else None
    # Consolidation BEFORE today: prior-10-session high-low range relative to ATR14 (<= 2.5 ATR = tight).
    if a is not None and len(prior) >= CONSOLIDATION_LOOKBACK and a > 0:
        win = prior[-CONSOLIDATION_LOOKBACK:]
        rng = max(b.high for b in win) - min(b.low for b in win)
        out["consolidation_range_atr"] = rng / a
        out["consolidating"] = rng / a <= 2.5
    else:
        out["consolidation_range_atr"], out["consolidating"] = None, None
    out["unusual_volume"] = (out["volume_z"] >= 3) if out["volume_z"] is not None else None
    out["gap_up"] = (out["gap_pct"] >= 0.03) if out["gap_pct"] is not None else None
    out["gap_down"] = (out["gap_pct"] <= -0.03) if out["gap_pct"] is not None else None
    out["cmf20"] = cmf(list(seq), 20) if complete else None
    out.update(trade_count_signals(seq, complete))
    ext, prev = out["extension_atr"], out["extension_atr_prev"]
    if ext is None or prev is None:
        out["overextended_up"] = out["overextended_down"] = None
    else:
        tr = out["trend_vs_sma20"] or 0.0
        out["overextended_up"] = ext >= OVEREXTENDED_ATR and prev >= OVEREXTENDED_PREV_ATR and tr >= OVEREXTENDED_MIN_PCT
        out["overextended_down"] = ext <= -OVEREXTENDED_ATR and prev <= -OVEREXTENDED_PREV_ATR and tr <= -OVEREXTENDED_MIN_PCT
    return out


def score(rvol: float | None, change_pct: float | None, close_location: float | None, sig: dict) -> dict:
    """Explainable composite score 0-100: sum of component points; each component documented.

    direction = sign of today's move; directional components (close location, breakout, money flow)
    count in the move's direction, so strong down-moves score like strong up-moves (a ranking of
    'unusual activity', not a buy signal). Missing inputs contribute 0 points and lower 'coverage'.
    """
    if change_pct is None:
        return {"score": None, "direction": None, "components": {}, "coverage": 0.0,
                "note": "score is a heuristic rank, not a probability"}
    d = 1 if change_pct >= 0 else -1
    comp: dict[str, float | None] = {}
    comp["rvol"] = WEIGHTS["rvol"] * _clamp01(rvol / 5) if rvol is not None else None
    z = sig.get("volume_z")
    comp["unusual_volume"] = WEIGHTS["unusual_volume"] * _clamp01(z / 4) if z is not None else None
    comp["move"] = WEIGHTS["move"] * _clamp01(abs(change_pct) / 0.10)
    comp["close_location"] = (WEIGHTS["close_location"] * _clamp01((close_location * d + 1) / 2)
                              if close_location is not None else None)
    bo = sig.get("breakout_up") if d > 0 else sig.get("breakout_down")
    comp["breakout"] = (WEIGHTS["breakout"] if bo else 0.0) if bo is not None else None
    va = sig.get("volume_acceleration")
    comp["volume_acceleration"] = WEIGHTS["volume_acceleration"] * _clamp01((va - 1) / 2) if va is not None else None
    c = sig.get("cmf20")
    comp["money_flow"] = WEIGHTS["money_flow"] * _clamp01(c * d / 0.3) if c is not None else None
    dv = sig.get("avg20_dollar_volume")
    comp["liquidity"] = (WEIGHTS["liquidity"] if dv >= LIQUID_DOLLAR_VOLUME else 0.0) if dv is not None else None
    have = [k for k, v in comp.items() if v is not None]
    total = sum(v for v in comp.values() if v is not None)
    return {
        "score": round(total, 2),
        "direction": "up" if d > 0 else "down",
        "components": {k: (round(v, 2) if v is not None else None) for k, v in comp.items()},
        "coverage": round(sum(WEIGHTS[k] for k in have) / 100, 2),
        "note": "score is a heuristic rank, not a probability",
    }


def vwap(bars: Sequence[Bar]) -> float | None:
    """Session VWAP from regular-session bars (v0.11.0, same rule as the Android chart):
    sum(p_i x volume_i) / sum(volume_i), where p_i is the bar's own feed VWAP ("vw") when present,
    otherwise its typical price (H+L+C)/3. Bars with zero volume add nothing. No volume at all -> None."""
    vol = sum(b.volume for b in bars if b.volume > 0)
    if not bars or vol <= 0:
        return None
    def p(b):
        return b.vwap if b.vwap is not None else (b.high + b.low + b.close) / 3
    return sum(p(b) * b.volume for b in bars if b.volume > 0) / vol


def trade_count_signals(seq: Sequence[Bar], complete: bool) -> dict:
    """Executed-trade-count features (v0.13.0). `trades` = number of EXECUTED trades in the bar (feed field "n"),
    never the number of orders placed. Needs the full 20-session baseline with a trade count on every bar; else None.
    - relative_trade_count = trades today / mean trades of the prior 20 sessions
    - trade_count_z        = (trades - mean) / sample stdev of the prior 20
    - trade_count_accel    = mean trades of the last 3 sessions (incl. today) / prior-20 mean
    - avg_trade_size       = volume / trades today; relative_trade_size = that / prior-20 mean of volume/trades
      (> 1: fewer, larger prints than usual; < 1: many small prints). A size proxy only: it does NOT say who traded."""
    none = {"trades": None, "relative_trade_count": None, "trade_count_z": None, "trade_count_accel": None,
            "avg_trade_size": None, "relative_trade_size": None}
    cur, prior = seq[-1], list(seq[:-1])
    if not complete or len(prior) < BASELINE or cur.trades in (None, 0):
        return {**none, "trades": cur.trades}
    base = prior[-BASELINE:]
    ns = [b.trades for b in base]
    if any(n in (None, 0) for n in ns):
        return {**none, "trades": cur.trades}
    m = sum(ns) / len(ns)
    var = sum((n - m) ** 2 for n in ns) / (len(ns) - 1)
    last3 = [b.trades for b in seq[-3:]]
    sizes = [b.volume / b.trades for b in base]
    size_now = cur.volume / cur.trades
    return {
        "trades": cur.trades,
        "relative_trade_count": cur.trades / m,
        "trade_count_z": ((cur.trades - m) / math.sqrt(var)) if var > 0 else None,
        "trade_count_accel": (sum(last3) / 3 / m) if all(n for n in last3) else None,
        "avg_trade_size": size_now,
        "relative_trade_size": size_now / (sum(sizes) / len(sizes)),
    }
