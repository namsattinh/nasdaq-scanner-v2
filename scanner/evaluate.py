"""Historical signal evaluation / backtest of the daily candidate rule (read-only, point-in-time).

For every past session d the daily candidate rule is re-applied using ONLY bars up to and including d
(the same `metrics_for_session` code as the live scan), so there is no look-ahead. Each signal is then
followed forward:

    entry  = OPEN of the next session (the scan runs after the close, so the open is the first price you
             could actually act on)
    exit_h = CLOSE of session d+h, for h in HORIZONS (h=1 is the close of the next session)
    return = exit_h / entry - 1          (None when a bar is missing or the horizon is not complete yet)

Baseline: the same forward returns for every ELIGIBLE symbol-session, so a candidate edge can be told
apart from the market drift of the period. Memory stays bounded: one symbol's bars at a time, candidate
returns kept as small lists (median), the baseline aggregated with running sums only.

Universe: every common stock in the database, including archived/delisted ones (active=0), each only on
sessions where it has bars. Limitation: symbols delisted before this database first listed them have no
bars here, so some survivorship bias remains; the report says so.
"""
from __future__ import annotations

import math
import sqlite3
from datetime import date
from itertools import groupby
from statistics import median

from .db import iso, utcnow
from .market_calendar import MarketCalendar
from .scan import is_candidate, is_eligible, metrics_for_session

HORIZONS = (1, 5, 10)
SCORE_BUCKETS = ("0-20", "20-40", "40-60", "60-80", "80-100")


class _Agg:
    """Running count / mean / stdev / hit-rate; optionally keeps values for the median."""

    def __init__(self, keep: bool):
        self.n = 0
        self.mean = 0.0
        self.m2 = 0.0
        self.hits = 0
        self.values: list[float] | None = [] if keep else None

    def add(self, x: float) -> None:
        self.n += 1
        d = x - self.mean
        self.mean += d / self.n
        self.m2 += d * (x - self.mean)
        self.hits += x > 0
        if self.values is not None:
            self.values.append(x)

    def summary(self) -> dict:
        if self.n == 0:
            return {"n": 0, "mean": None, "median": None, "stdev": None, "hit_rate": None}
        return {
            "n": self.n,
            "mean": round(self.mean, 6),
            "median": round(median(self.values), 6) if self.values else None,
            "stdev": round(math.sqrt(self.m2 / (self.n - 1)), 6) if self.n > 1 else None,
            "hit_rate": round(self.hits / self.n, 4),
        }


def forward_returns(bars: dict, sessions: list[str], i: int) -> dict[int, float | None]:
    """Returns for the signal at sessions[i]: entry next session's open, exit close of sessions[i+h]."""
    out: dict[int, float | None] = {h: None for h in HORIZONS}
    if i + 1 >= len(sessions):
        return out
    entry_bar = bars.get(sessions[i + 1])
    if entry_bar is None or not entry_bar["open"] or entry_bar["open"] <= 0:
        return out
    entry = entry_bar["open"]
    for h in HORIZONS:
        if i + h < len(sessions):
            exit_bar = bars.get(sessions[i + h])
            if exit_bar is not None and exit_bar["close"] is not None:
                out[h] = exit_bar["close"] / entry - 1
    return out


def evaluate(conn: sqlite3.Connection, cal: MarketCalendar, settings, start: date | None = None,
             end: date | None = None) -> dict:
    th, el = settings.thresholds, settings.eligibility
    lo, hi = conn.execute("SELECT MIN(session_date), MAX(session_date) FROM bars WHERE timeframe='1Day'").fetchone()
    if lo is None:
        return {"generated_at": iso(utcnow()), "error": "no daily bars"}
    first, last = date.fromisoformat(lo), date.fromisoformat(hi)
    all_sessions = [s.isoformat() for s in cal.sessions_between(first, last)]
    idx = {s: i for i, s in enumerate(all_sessions)}
    # Signal sessions: need a full baseline before them; default = whole history.
    sig_start = (start or first).isoformat()
    sig_end = (end or last).isoformat()
    signal_idx = [i for i, s in enumerate(all_sessions)
                  if sig_start <= s <= sig_end and i >= th.baseline_sessions]
    windows = {i: all_sessions[i - th.baseline_sessions:i + 1] for i in signal_idx}

    groups = {k: {h: _Agg(keep=True) for h in HORIZONS} for k in ("all", "up", "down")}
    base = {h: _Agg(keep=False) for h in HORIZONS}
    buckets = {b: {h: _Agg(keep=False) for h in HORIZONS} for b in SCORE_BUCKETS}
    per_session: dict[str, int] = {}
    n_symbols = 0
    cursor = conn.execute(
        """SELECT b.symbol, b.session_date, b.open, b.high, b.low, b.close, b.volume, b.feed, b.ts, s.is_common
           FROM bars b JOIN symbols s ON s.symbol=b.symbol
           WHERE b.timeframe='1Day' AND s.is_common=1 ORDER BY b.symbol, b.ts""")
    for sym, rows in groupby(cursor, key=lambda r: r["symbol"]):
        bars = {r["session_date"]: r for r in rows}
        n_symbols += 1
        for i in signal_idx:
            if all_sessions[i] not in bars:
                continue
            m = metrics_for_session(sym, True, bars, windows[i], th, with_flow=False, with_signals=True)
            if m is None or not is_eligible(True, m["price"], m["avg20_volume"], el):
                continue
            fr = forward_returns(bars, all_sessions, i)
            sc = m["score"]["score"]
            bk = None if sc is None else SCORE_BUCKETS[min(int(sc // 20), len(SCORE_BUCKETS) - 1)]
            for h, r in fr.items():
                if r is not None:
                    base[h].add(r)
                    if bk is not None:
                        buckets[bk][h].add(r)
            if not is_candidate(m, th):
                continue
            per_session[all_sessions[i]] = per_session.get(all_sessions[i], 0) + 1
            direction = "up" if m["change_pct"] > 0 else "down"
            for h, r in fr.items():
                if r is not None:
                    groups["all"][h].add(r)
                    groups[direction][h].add(r)

    counts = list(per_session.values())
    return {
        "generated_at": iso(utcnow()),
        "signal_range": {"start": all_sessions[signal_idx[0]] if signal_idx else None,
                         "end": all_sessions[signal_idx[-1]] if signal_idx else None,
                         "sessions": len(signal_idx)},
        "symbols_scanned": n_symbols,
        "horizons_sessions": list(HORIZONS),
        "candidates": {k: {str(h): a.summary() for h, a in v.items()} for k, v in groups.items()},
        "baseline_eligible": {str(h): a.summary() for h, a in base.items()},
        # Composite score (scanner.signals) of every eligible symbol-session, bucketed. Shows how each
        # score band behaved in the past; it does not turn the score into a probability.
        "score_buckets": {b: {str(h): a.summary() for h, a in v.items()} for b, v in buckets.items()},
        "candidates_per_session": {
            "sessions_with_candidates": len(counts),
            "mean": round(sum(counts) / len(counts), 2) if counts else None,
            "max": max(counts) if counts else None,
        },
        "method": ("Point-in-time: the live daily candidate rule re-applied per session using only bars up to that "
                   "session. Entry = next session open; exit = close h sessions after the signal; returns are "
                   "before costs and slippage. Baseline = all eligible symbol-sessions."),
        "limitations": [
            "Survivorship: symbols delisted before this database listed them have no bars, so they are missing.",
            "Classification (common stock / ADR) is today's, not the historical one.",
            "No transaction costs, spreads, slippage or borrow availability; not a trading recommendation.",
            "Delayed SIP daily bars; results describe the past only.",
        ],
        "thresholds": {k: getattr(th, k) for k in th.__dataclass_fields__},
        "eligibility": {k: getattr(el, k) for k in el.__dataclass_fields__},
    }
