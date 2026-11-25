"""US equities (NASDAQ/NYSE) exchange calendar: holidays, early closes, DST.

Rule-based so it works offline and in tests. Ad-hoc closures (national days of
mourning etc.) are listed explicitly. In production the rules can be cross-checked
against Alpaca's /v2/calendar via ``scanner.cli calendar-check``; DB overrides in
table ``calendar_overrides`` take precedence over rules.

All market times are America/New_York; technical timestamps are UTC.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UTC = timezone.utc

REGULAR_OPEN = time(9, 30)
REGULAR_CLOSE = time(16, 0)
EARLY_CLOSE = time(13, 0)

# Unscheduled full-day closures (verify new ones against Alpaca calendar).
AD_HOC_CLOSURES = {
    date(2012, 10, 29), date(2012, 10, 30),  # Hurricane Sandy
    date(2018, 12, 5),   # President G.H.W. Bush
    date(2025, 1, 9),    # President Carter
}


def _easter(year: int) -> date:
    """Anonymous Gregorian algorithm."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    d = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _observed(d: date) -> date:
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


@lru_cache(maxsize=64)
def holidays(year: int) -> frozenset[date]:
    h = set()
    ny = date(year, 1, 1)
    # NYSE rule: New Year's on Saturday is NOT observed on the preceding Friday.
    if ny.weekday() == 6:
        h.add(ny + timedelta(days=1))
    elif ny.weekday() < 5:
        h.add(ny)
    h.add(_nth_weekday(year, 1, 0, 3))   # MLK
    h.add(_nth_weekday(year, 2, 0, 3))   # Presidents
    h.add(_easter(year) - timedelta(days=2))  # Good Friday
    h.add(_last_weekday(year, 5, 0))     # Memorial
    if year >= 2022:
        h.add(_observed(date(year, 6, 19)))  # Juneteenth
    h.add(_observed(date(year, 7, 4)))
    h.add(_nth_weekday(year, 9, 0, 1))   # Labor
    h.add(_nth_weekday(year, 11, 3, 4))  # Thanksgiving
    h.add(_observed(date(year, 12, 25)))
    h |= {d for d in AD_HOC_CLOSURES if d.year == year}
    return frozenset(h)


@lru_cache(maxsize=64)
def early_closes(year: int) -> frozenset[date]:
    e = set()
    jul3 = date(year, 7, 3)
    if jul3.weekday() < 4:  # Mon-Thu July 3 (July 4 falls Tue-Fri)
        e.add(jul3)
    e.add(_nth_weekday(year, 11, 3, 4) + timedelta(days=1))  # day after Thanksgiving
    dec24 = date(year, 12, 24)
    if dec24.weekday() < 5:
        e.add(dec24)
    hol = holidays(year)
    return frozenset(d for d in e if d not in hol and d.weekday() < 5)


@dataclass(frozen=True)
class Session:
    day: date
    open_utc: datetime
    close_utc: datetime
    early_close: bool

    @property
    def open_et(self) -> datetime:
        return self.open_utc.astimezone(ET)

    @property
    def close_et(self) -> datetime:
        return self.close_utc.astimezone(ET)


class MarketCalendar:
    """Calendar with optional overrides: {date: None (closed) | (open_time, close_time)}."""

    def __init__(self, overrides: dict[date, tuple[time, time] | None] | None = None):
        self.overrides = overrides or {}

    def is_trading_day(self, d: date) -> bool:
        if d in self.overrides:
            return self.overrides[d] is not None
        return d.weekday() < 5 and d not in holidays(d.year)

    def session(self, d: date) -> Session | None:
        if not self.is_trading_day(d):
            return None
        if d in self.overrides and self.overrides[d] is not None:
            o, c = self.overrides[d]
        else:
            o, c = REGULAR_OPEN, (EARLY_CLOSE if d in early_closes(d.year) else REGULAR_CLOSE)
        open_dt = datetime.combine(d, o, ET).astimezone(UTC)
        close_dt = datetime.combine(d, c, ET).astimezone(UTC)
        return Session(d, open_dt, close_dt, c < REGULAR_CLOSE)

    def previous_trading_day(self, d: date) -> date:
        d -= timedelta(days=1)
        while not self.is_trading_day(d):
            d -= timedelta(days=1)
        return d

    def next_trading_day(self, d: date) -> date:
        d += timedelta(days=1)
        while not self.is_trading_day(d):
            d += timedelta(days=1)
        return d

    def sessions_between(self, start: date, end: date) -> list[date]:
        out, d = [], start
        while d <= end:
            if self.is_trading_day(d):
                out.append(d)
            d += timedelta(days=1)
        return out

    def previous_sessions(self, d: date, n: int) -> list[date]:
        """The n trading days strictly before d, oldest first."""
        out = []
        while len(out) < n:
            d = self.previous_trading_day(d)
            out.append(d)
        return out[::-1]

    def last_completed_session(self, completed_end_utc: datetime) -> date:
        """Latest session whose close is <= completed_end (data cut-off)."""
        d = completed_end_utc.astimezone(ET).date()
        while True:
            s = self.session(d)
            if s is not None and s.close_utc <= completed_end_utc:
                return d
            d -= timedelta(days=1)

    def is_market_hours(self, now_utc: datetime, pad_minutes: int = 30) -> bool:
        s = self.session(now_utc.astimezone(ET).date())
        if s is None:
            return False
        pad = timedelta(minutes=pad_minutes)
        return s.open_utc - pad <= now_utc <= s.close_utc + pad


def session_date_of(ts_utc: datetime) -> date:
    return ts_utc.astimezone(ET).date()


def slot_of(ts_utc: datetime) -> str:
    """Time-of-day slot (ET HH:MM) used for same-slot intraday baselines."""
    return ts_utc.astimezone(ET).strftime("%H:%M")
