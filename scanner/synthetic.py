"""Deterministic SYNTHETIC data for demos, scratch restores and UI smoke tests.

Bars are labelled feed='synthetic' so they can never be mistaken for market data.
Refuses to run against a database that already contains non-synthetic bars.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta

from .collector import Collector
from .db import iso
from .market_calendar import ET, MarketCalendar
from .scan import run_daily_scan, run_intraday_scan
from .universe import ListedSymbol, refresh_universe

SYMBOLS = ["SYNA", "SYNB", "SYNC", "SYND", "SYNE", "SYNF", "SYNG", "SYNH"]


class SyntheticSource:
    feed = "synthetic"

    def __init__(self, cal: MarketCalendar, session: date):
        self.cal, self.session = cal, session

    def _daily(self, sym: str) -> list[dict]:
        k = SYMBOLS.index(sym) if sym in SYMBOLS else 0
        days = self.cal.previous_sessions(self.session, 59) + [self.session]
        out = []
        for i, d in enumerate(days):
            p = (5 + 7 * k) * (1 + 0.02 * math.sin(i / 5 + k))
            v = 150_000 + 40_000 * k
            if d == self.session and k % 2 == 0:
                p *= 1.06 if k % 4 == 0 else 0.95
                v *= 3 + k / 4
            out.append({"t": iso(datetime(d.year, d.month, d.day, tzinfo=ET)), "o": p * 0.99, "h": p * 1.02,
                        "l": p * 0.97, "c": p, "v": int(v)})
        return out

    def _intraday(self, sym: str) -> list[dict]:
        k = SYMBOLS.index(sym) if sym in SYMBOLS else 0
        out = []
        for j, d in enumerate(self.cal.previous_sessions(self.session, 14) + [self.session]):
            s = self.cal.session(d)
            t, n = s.open_utc, 0
            while t + timedelta(minutes=5) <= s.close_utc:
                p = (5 + 7 * k) * (1 + 0.004 * math.sin(n / 6 + j))
                v = 2000 + 300 * (n % 5)
                if d == self.session and n >= 40:
                    v *= 4
                out.append({"t": iso(t), "o": p, "h": p * 1.003, "l": p * 0.997, "c": p * (1.001 if n % 2 else 0.999),
                            "v": int(v)})
                t += timedelta(minutes=5)
                n += 1
        return out

    def get_bars(self, symbols, timeframe, start, end, limit=10000):
        return {s: (self._daily(s) if timeframe == "1Day" else self._intraday(s)) for s in symbols}


def seed(conn, settings, session: date | None = None) -> dict:
    real = conn.execute("SELECT COUNT(*) FROM bars WHERE feed != 'synthetic'").fetchone()[0]
    if real:
        raise RuntimeError("database contains non-synthetic bars; refusing to seed")
    cal = MarketCalendar()
    session = session or cal.previous_trading_day(date.today())
    close = cal.session(session).close_utc
    refresh_universe(conn, [ListedSymbol(s, f"Synthetic {s} Corp - Common Stock", "Q", False, "N", 100, False, False)
                            for s in SYMBOLS])
    src = SyntheticSource(cal, session)
    now_daily = close + timedelta(minutes=settings.feed_delay_minutes + 5)
    Collector(conn, src, cal, settings).collect("1Day", SYMBOLS, now_daily)
    daily = run_daily_scan(conn, cal, settings, now_daily, session=session)
    Collector(conn, src, cal, settings).collect("5Min", daily["top"], now_daily)
    intraday = run_intraday_scan(conn, cal, settings, now_daily)
    return {"session": session.isoformat(), "daily": daily, "intraday": intraday}
