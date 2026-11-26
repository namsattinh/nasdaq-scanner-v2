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
    else:
        out.update(volume_acceleration=None, avg20_dollar_volume=None, breakout_up=None, breakout_down=None,
                   trend_vs_sma20=None, extension_atr=None)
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
    ext = out["extension_atr"]
    out["overextended_up"] = (ext >= OVEREXTENDED_ATR) if ext is not None else None
    out["overextended_down"] = (ext <= -OVEREXTENDED_ATR) if ext is not None else None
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
    """Session VWAP from regular-session bars: sum(typical price x volume) / sum(volume)."""
    vol = sum(b.volume for b in bars)
    if not bars or vol <= 0:
        return None
    return sum((b.high + b.low + b.close) / 3 * b.volume for b in bars) / vol
