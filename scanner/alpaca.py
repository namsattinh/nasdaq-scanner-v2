"""Minimal Alpaca Market Data v2 client (historical bars, SIP feed only).

- Feed is always ``sip``; there is NO fallback to IEX. If the entitlement is
  missing (403 "subscription does not permit"), the run fails loudly.
- 401/403 raise ``AuthError`` (never recorded as a symbol failure).
- 429 and 5xx retry with bounded exponential backoff honouring Retry-After.
- Secrets are sent only as headers and never logged.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable, Iterable

import httpx

log = logging.getLogger(__name__)


class AlpacaError(Exception):
    pass


class AuthError(AlpacaError):
    """Credential/entitlement failure: abort the run, not a per-symbol failure."""


class RateLimitError(AlpacaError):
    pass


class BudgetExceeded(AlpacaError):
    """Our own request budget for one symbol/run was reached (not an API error)."""


class RequestError(AlpacaError):
    def __init__(self, status: int, message: str):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


@dataclass
class RetryPolicy:
    attempts: int = 5
    base_delay: float = 1.0
    max_delay: float = 60.0


class AlpacaClient:
    def __init__(self, key_id: str, secret: str, data_url: str = "https://data.alpaca.markets",
                 trading_url: str = "https://paper-api.alpaca.markets", feed: str = "sip",
                 http: httpx.Client | None = None, retry: RetryPolicy | None = None,
                 sleep: Callable[[float], None] = time.sleep, min_interval_s: float = 0.0,
                 clock: Callable[[], float] = time.monotonic):
        if feed != "sip":
            raise ValueError("only the SIP feed is permitted (no silent IEX fallback)")
        self.feed = feed
        self.data_url = data_url.rstrip("/")
        self.trading_url = trading_url.rstrip("/")
        self._headers = {"APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret,
                         "User-Agent": "nasdaq-scanner-v2"}
        self.http = http or httpx.Client(timeout=30)
        self.retry = retry or RetryPolicy()
        self.sleep = sleep
        self.requests_made = 0
        # Client-side throttle keeps us well under Alpaca's per-minute limit (verify current limit).
        self.min_interval_s = min_interval_s
        self.clock = clock
        self._last = None

    def _throttle(self) -> None:
        if self.min_interval_s and self._last is not None:
            wait = self.min_interval_s - (self.clock() - self._last)
            if wait > 0:
                self.sleep(wait)
        self._last = self.clock()

    def _get(self, url: str, params: dict) -> dict:
        delay = self.retry.base_delay
        for attempt in range(1, self.retry.attempts + 1):
            self._throttle()
            self.requests_made += 1
            try:
                r = self.http.get(url, params=params, headers=self._headers)
            except httpx.TransportError as e:
                if attempt == self.retry.attempts:
                    raise AlpacaError(f"transport error: {type(e).__name__}") from None
                self.sleep(min(delay, self.retry.max_delay))
                delay *= 2
                continue
            if r.status_code in (401, 403):
                raise AuthError(f"HTTP {r.status_code}: {_safe_msg(r)}")
            if r.status_code == 429 or r.status_code >= 500:
                if attempt == self.retry.attempts:
                    if r.status_code == 429:
                        raise RateLimitError("rate limited after retries")
                    raise RequestError(r.status_code, _safe_msg(r))
                ra = r.headers.get("Retry-After")
                wait = float(ra) if ra and ra.replace(".", "", 1).isdigit() else delay
                self.sleep(min(wait, self.retry.max_delay))
                delay *= 2
                continue
            if r.status_code >= 400:
                raise RequestError(r.status_code, _safe_msg(r))
            return r.json()
        raise AlpacaError("unreachable")

    def get_bars(self, symbols: Iterable[str], timeframe: str, start: str, end: str,
                 limit: int = 10000) -> dict[str, list[dict]]:
        """Multi-symbol historical bars, all pages. Returns {symbol: [bar,...]}."""
        symbols = sorted(set(symbols))
        params = {"symbols": ",".join(symbols), "timeframe": timeframe, "start": start, "end": end,
                  "feed": self.feed, "adjustment": "raw", "limit": limit, "sort": "asc"}
        out: dict[str, list[dict]] = {s: [] for s in symbols}
        while True:
            data = self._get(f"{self.data_url}/v2/stocks/bars", params)
            for sym, bars in (data.get("bars") or {}).items():
                out.setdefault(sym, []).extend(bars or [])
            token = data.get("next_page_token")
            if not token:
                return out
            params = {**params, "page_token": token}

    def iter_ticks(self, kind: str, symbol: str, start: str, end: str, limit: int = 10000,
                   max_pages: int | None = None):
        """Historical SIP trades (kind="trades") or quotes (kind="quotes") for ONE symbol, oldest first,
        streamed page by page (bounded memory). Yields raw Alpaca objects. Stops after `max_pages` (budget);
        the generator's `.truncated` flag is not available, so callers count pages via `requests_made`."""
        params = {"start": start, "end": end, "feed": self.feed, "limit": limit, "sort": "asc"}
        pages = 0
        while True:
            data = self._get(f"{self.data_url}/v2/stocks/{symbol}/{kind}", params)
            pages += 1
            for x in data.get(kind) or []:
                yield x
            token = data.get("next_page_token")
            if not token:
                return
            if max_pages is not None and pages >= max_pages:
                raise BudgetExceeded(f"{kind} for {symbol}: page budget {max_pages} reached")
            params = {**params, "page_token": token}

    def get_calendar(self, start: str, end: str) -> list[dict]:
        return self._get(f"{self.trading_url}/v2/calendar", {"start": start, "end": end})


def _safe_msg(r: httpx.Response) -> str:
    try:
        msg = r.json().get("message", "")
    except Exception:
        msg = r.text[:200]
    return str(msg)[:200]
