"""Indicator formulas (proposed explicit defaults per SCANNER_SPEC; see docs/FORMULAS.md).

Rule: missing or insufficient inputs return ``None`` ("unavailable"), never a
fabricated zero. Close-location pressure is an OHLC *proxy*; it is not actual
buy/sell trade-side volume and must never be labelled as such.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class Bar:
    ts: str
    open: float
    high: float
    low: float
    close: float
    volume: int
    vwap: float | None = None      # the bar's own volume-weighted price from the feed (Alpaca "vw"), if any
    trades: int | None = None      # number of EXECUTED trades in the bar (Alpaca "n"); NOT the number of orders


def mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def daily_rvol(current_volume: int | None, prior_volumes: Sequence[int], required: int = 20) -> float | None:
    """Completed daily volume / mean of the previous ``required`` completed sessions."""
    if current_volume is None or len(prior_volumes) < required:
        return None
    base = mean(prior_volumes[-required:])
    if not base:
        return None
    return current_volume / base


def avg_volume(prior_volumes: Sequence[int], required: int = 20) -> float | None:
    if len(prior_volumes) < required:
        return None
    return mean(prior_volumes[-required:])


def pct_change(close: float | None, prev_close: float | None) -> float | None:
    if close is None or not prev_close:
        return None
    return close / prev_close - 1.0


def intraday_slot_rvol(volume: int, same_slot_history: Sequence[int], min_samples: int = 10) -> float | None:
    """Completed 5-min volume / mean of the same ET time slot in prior sessions."""
    if len(same_slot_history) < min_samples:
        return None
    base = mean(same_slot_history)
    if not base:
        return None
    return volume / base


def volume_spike(volume: int, prior_bars_volume: Sequence[int], min_samples: int = 6) -> float | None:
    """Volume / mean of the preceding comparable bars in the same session (default 12, min 6)."""
    if len(prior_bars_volume) < min_samples:
        return None
    base = mean(prior_bars_volume)
    if not base:
        return None
    return volume / base


def momentum(close: float, close_15m_earlier: float | None) -> float | None:
    """close / close 15 minutes earlier - 1."""
    if close_15m_earlier is None or close_15m_earlier == 0:
        return None
    return close / close_15m_earlier - 1.0


def close_location(high: float, low: float, close: float) -> float | None:
    """(2*close - high - low) / (high - low); undefined (None) when range is zero."""
    rng = high - low
    if rng <= 0:
        return None
    return (2 * close - high - low) / rng


def _mfm(b: Bar) -> float:
    """Money-flow multiplier; standard convention: 0 for zero-range bars in A/D and CMF sums."""
    clv = close_location(b.high, b.low, b.close)
    return 0.0 if clv is None else clv


def accumulation_distribution(bars: Sequence[Bar]) -> float | None:
    """Cumulative A/D line value at the last bar (Chaikin)."""
    if not bars:
        return None
    return sum(_mfm(b) * b.volume for b in bars)


def cmf(bars: Sequence[Bar], period: int = 20) -> float | None:
    """Chaikin Money Flow over the last ``period`` bars."""
    if len(bars) < period:
        return None
    window = bars[-period:]
    vol = sum(b.volume for b in window)
    if vol == 0:
        return None
    return sum(_mfm(b) * b.volume for b in window) / vol


def mfi(bars: Sequence[Bar], period: int = 14) -> float | None:
    """Money Flow Index (needs period+1 bars). 100 when no negative flow, None if no flow at all."""
    if len(bars) < period + 1:
        return None
    window = bars[-(period + 1):]
    pos = neg = 0.0
    prev_tp = (window[0].high + window[0].low + window[0].close) / 3
    for b in window[1:]:
        tp = (b.high + b.low + b.close) / 3
        flow = tp * b.volume
        if tp > prev_tp:
            pos += flow
        elif tp < prev_tp:
            neg += flow
        prev_tp = tp
    if pos == 0 and neg == 0:
        return None
    if neg == 0:
        return 100.0
    return 100.0 - 100.0 / (1.0 + pos / neg)
