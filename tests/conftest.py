"""Synthetic, deterministic fixtures only. No real market data is stored in the repo."""
from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta, timezone

import pytest

from scanner.alpaca import AuthError, RequestError
from scanner.config import Settings
from scanner.db import connect, iso, migrate, parse_iso
from scanner.market_calendar import MarketCalendar
from scanner.universe import ListedSymbol, refresh_universe

UTC = timezone.utc


def make_settings(tmp_path, **kw) -> Settings:
    base = Settings(db_path=str(tmp_path / "t.db"), lock_dir=str(tmp_path / "locks"),
                    backup_dir=str(tmp_path / "backups"), alpaca_key_id="", alpaca_secret_key="",
                    api_token_sha256="")
    return dataclasses.replace(base, **kw)


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


@pytest.fixture
def conn(settings):
    c = connect(settings.db_path)
    migrate(c)
    yield c
    c.close()


@pytest.fixture
def cal():
    return MarketCalendar()


def listed(symbol, name="Example Inc. - Common Stock", etf=False, test=False):
    return ListedSymbol(symbol, name, "Q", test, "N", 100, etf, False)


def seed_symbols(conn, symbols):
    refresh_universe(conn, [listed(s) for s in symbols])


def synth_daily(cal: MarketCalendar, symbol: str, end: date, n: int, base_price=10.0, base_vol=200_000,
                last_vol=None, last_close=None):
    """n completed sessions ending at `end` as Alpaca-shaped dicts (ts = 05:00Z/04:00Z midnight ET)."""
    days = cal.previous_sessions(end, n - 1) + [end]
    out = []
    for i, d in enumerate(days):
        price = base_price * (1 + 0.001 * (((i * 5 + sum(map(ord, symbol))) % 7) - 3))
        vol = base_vol
        if d == end:
            price = last_close if last_close is not None else price
            vol = last_vol if last_vol is not None else vol
        midnight_et = datetime(d.year, d.month, d.day, tzinfo=cal_et())
        out.append({"t": iso(midnight_et), "o": price, "h": price * 1.02, "l": price * 0.98, "c": price, "v": vol,
                    "n": 100, "vw": price})
    return out


def cal_et():
    from scanner.market_calendar import ET
    return ET


class FakeAlpaca:
    """Serves bars from an in-memory store; filters by [start, end] like the real API."""
    feed = "sip"

    def __init__(self, store: dict[tuple[str, str], list[dict]]):
        self.store = store
        self.calls = []
        self.fail_batches_over = None  # fail any call with more than N symbols
        self.fail_symbols: set[str] = set()
        self.auth_fail = False

    def get_bars(self, symbols, timeframe, start, end, limit=10000):
        symbols = sorted(set(symbols))
        self.calls.append((tuple(symbols), timeframe, start, end))
        if self.auth_fail:
            raise AuthError("HTTP 401: unauthorized")
        if self.fail_batches_over and len(symbols) > self.fail_batches_over:
            raise RequestError(500, "batch boom")
        bad = self.fail_symbols & set(symbols)
        if bad:
            raise RequestError(422, f"invalid symbol {sorted(bad)}")
        s, e = parse_iso(start), parse_iso(end)
        return {sym: [b for b in self.store.get((sym, timeframe), []) if s <= parse_iso(b["t"]) <= e]
                for sym in symbols}

    def get_calendar(self, start, end):
        return []


@pytest.fixture(autouse=True)
def _no_github(monkeypatch):
    """Tests never call the GitHub releases API (offline, deterministic)."""
    import scanner.api as api_mod
    monkeypatch.setattr(api_mod, "_github_latest_android", lambda: None)
