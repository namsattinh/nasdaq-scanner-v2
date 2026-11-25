"""Resumable bar collector (daily 1Day and intraday 5Min).

Design defaults (DATA_AND_OPERATIONS, documented in docs/FORMULAS.md §Collector):
- completed_end = now - FEED_DELAY_MINUTES (20); never ingest unfinished bars.
- Checkpoint (scan_state.last_ts) advances only after a successful, committed ingest.
- Re-fetch overlap 3 days; caps: daily 365 days, intraday 60 days (initial 45).
- Batches group symbols whose start dates are within 35 days ("mixed batch").
- A failed multi-symbol batch is retried per symbol over its full window.
- Per-symbol backoff cycles 0,0,1,3,7 (x cadence), max 6 hours.
- Auth failures abort the run and are NOT recorded as symbol failures.
- Intraday bars are restricted to the regular session.
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .alpaca import AlpacaError, AuthError
from .db import iso, parse_iso, transaction, upsert_bars
from .market_calendar import MarketCalendar, session_date_of

log = logging.getLogger(__name__)

BACKOFF_CYCLES = (0, 0, 1, 3, 7)
MAX_BACKOFF = timedelta(hours=6)
BAR_MINUTES = {"5Min": 5}


@dataclass
class CollectResult:
    timeframe: str
    requested: int = 0
    ok: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    skipped_backoff: list[str] = field(default_factory=list)
    bars_written: int = 0
    batches: int = 0
    data_through: str | None = None


def backoff_delay(failures: int, cadence: timedelta) -> timedelta:
    if failures <= 0:
        return timedelta(0)
    cycles = BACKOFF_CYCLES[min(failures - 1, len(BACKOFF_CYCLES) - 1)]
    return min(cadence * cycles, MAX_BACKOFF)


def completed_end(now: datetime, delay_minutes: int) -> datetime:
    return now - timedelta(minutes=delay_minutes)


def _normalize(symbol: str, timeframe: str, raw: dict, feed: str, ingested_at: str) -> dict:
    ts = parse_iso(raw["t"])
    return {
        "symbol": symbol, "timeframe": timeframe, "ts": iso(ts),
        "session_date": session_date_of(ts).isoformat(),
        "open": float(raw["o"]), "high": float(raw["h"]), "low": float(raw["l"]), "close": float(raw["c"]),
        "volume": int(raw["v"]), "vwap": raw.get("vw"), "trade_count": raw.get("n"),
        "feed": feed, "ingested_at": ingested_at,
    }


class Collector:
    def __init__(self, conn: sqlite3.Connection, client, calendar: MarketCalendar, settings):
        self.conn = conn
        self.client = client
        self.cal = calendar
        self.s = settings

    # ---- window computation ----
    def _cadence(self, timeframe: str) -> timedelta:
        return timedelta(days=1) if timeframe == "1Day" else timedelta(minutes=self.s.intraday_cadence_minutes)

    def _start_for(self, timeframe: str, last_ts: str | None, now: datetime) -> datetime:
        cap = timedelta(days=self.s.daily_cap_days if timeframe == "1Day" else self.s.intraday_cap_days)
        floor = now - cap
        if last_ts:
            start = parse_iso(last_ts) - timedelta(days=self.s.overlap_days)
        else:
            initial = self.s.daily_cap_days if timeframe == "1Day" else self.s.intraday_initial_days
            start = now - timedelta(days=initial)
        return max(start, floor)

    def _is_complete(self, timeframe: str, bar: dict, end: datetime) -> bool:
        ts = parse_iso(bar["ts"])
        if timeframe == "1Day":
            sess = self.cal.session(session_date_of(ts))
            return sess is not None and sess.close_utc <= end
        sess = self.cal.session(session_date_of(ts))
        if sess is None:
            return False
        bar_end = ts + timedelta(minutes=BAR_MINUTES[timeframe])
        return sess.open_utc <= ts and bar_end <= sess.close_utc and bar_end <= end

    def plan_batches(self, starts: dict[str, datetime]) -> list[tuple[datetime, list[str]]]:
        tol = timedelta(days=self.s.mixed_batch_days)
        batches: list[tuple[datetime, list[str]]] = []
        for sym, st in sorted(starts.items(), key=lambda kv: (kv[1], kv[0])):
            if batches and len(batches[-1][1]) < self.s.batch_size and st - batches[-1][0] <= tol:
                batches[-1][1].append(sym)
            else:
                batches.append((st, [sym]))
        return batches

    # ---- main entry ----
    def collect(self, timeframe: str, symbols: list[str], now: datetime) -> CollectResult:
        if timeframe not in ("1Day", "5Min"):
            raise ValueError(timeframe)
        res = CollectResult(timeframe=timeframe, requested=len(symbols))
        end = completed_end(now, self.s.feed_delay_minutes)
        res.data_through = iso(end)
        states = {r["symbol"]: r for r in self.conn.execute(
            "SELECT * FROM scan_state WHERE timeframe=?", (timeframe,))}
        starts: dict[str, datetime] = {}
        for sym in sorted(set(symbols)):
            st = states.get(sym)
            if st and st["next_retry_at"] and parse_iso(st["next_retry_at"]) > now:
                res.skipped_backoff.append(sym)
                continue
            start = self._start_for(timeframe, st["last_ts"] if st else None, now)
            if start < end:
                starts[sym] = start
        for start, batch in self.plan_batches(starts):
            res.batches += 1
            try:
                self._fetch_and_store(timeframe, batch, start, end, now, res)
            except AuthError:
                raise
            except AlpacaError as e:
                if len(batch) == 1:
                    self._record_failure(timeframe, batch[0], str(e), now, res)
                    continue
                log.warning("batch of %d failed (%s); retrying per symbol over full window", len(batch), e)
                for sym in batch:
                    try:
                        self._fetch_and_store(timeframe, [sym], starts[sym], end, now, res)
                    except AuthError:
                        raise
                    except AlpacaError as e2:
                        self._record_failure(timeframe, sym, str(e2), now, res)
        return res

    def _fetch_and_store(self, timeframe: str, batch: list[str], start: datetime, end: datetime,
                         now: datetime, res: CollectResult) -> None:
        data = self.client.get_bars(batch, timeframe, iso(start), iso(end))
        ingested_at = iso(now)
        rows_by_sym = {}
        for sym in batch:
            rows = [_normalize(sym, timeframe, b, self.client.feed, ingested_at) for b in data.get(sym, [])]
            rows_by_sym[sym] = [r for r in rows if self._is_complete(timeframe, r, end)]
        # Single transaction: either every symbol of the batch is ingested + checkpointed, or none.
        with transaction(self.conn):
            for sym, rows in rows_by_sym.items():
                upsert_bars(self.conn, rows)
                last = max((r["ts"] for r in rows), default=None)
                self.conn.execute(
                    """INSERT INTO scan_state(symbol,timeframe,last_ts,status,failures,next_retry_at,last_error,updated_at)
                       VALUES(?,?,?,?,0,NULL,NULL,?)
                       ON CONFLICT(symbol,timeframe) DO UPDATE SET
                         last_ts=CASE WHEN excluded.last_ts IS NOT NULL AND (scan_state.last_ts IS NULL OR excluded.last_ts > scan_state.last_ts)
                                      THEN excluded.last_ts ELSE scan_state.last_ts END,
                         status=excluded.status, failures=0, next_retry_at=NULL, last_error=NULL, updated_at=excluded.updated_at""",
                    (sym, timeframe, last, "ok" if rows else "ok_nodata", iso(now)),
                )
                res.bars_written += len(rows)
        res.ok.extend(batch)

    def _record_failure(self, timeframe: str, sym: str, err: str, now: datetime, res: CollectResult) -> None:
        row = self.conn.execute("SELECT failures FROM scan_state WHERE symbol=? AND timeframe=?",
                                (sym, timeframe)).fetchone()
        failures = (row[0] if row else 0) + 1
        delay = backoff_delay(failures, self._cadence(timeframe))
        nra = iso(now + delay) if delay > timedelta(0) else None
        self.conn.execute(
            """INSERT INTO scan_state(symbol,timeframe,last_ts,status,failures,next_retry_at,last_error,updated_at)
               VALUES(?,?,NULL,'failed',?,?,?,?)
               ON CONFLICT(symbol,timeframe) DO UPDATE SET status='failed', failures=excluded.failures,
                 next_retry_at=excluded.next_retry_at, last_error=excluded.last_error, updated_at=excluded.updated_at""",
            (sym, timeframe, failures, nra, err[:300], iso(now)),
        )
        res.failed[sym] = err[:300]
