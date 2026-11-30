"""Worker orchestration: single-instance locks, enable flags, run logging."""
from __future__ import annotations

import json
import contextlib
import fcntl
import logging
import os
import sqlite3
from datetime import date, datetime, time
from pathlib import Path
from typing import Iterator

from .collector import Collector, completed_end
from .db import iso, kv_set, transaction, utcnow, worker_enabled
from .market_calendar import ET, MarketCalendar
from .scan import run_daily_scan, run_intraday_scan

log = logging.getLogger(__name__)
WORKERS = ("universe", "daily", "intraday", "backup")


class AlreadyRunning(RuntimeError):
    pass


class WorkerDisabled(RuntimeError):
    pass


class LicenceNotConfirmed(WorkerDisabled):
    pass


# Workers that fetch AND STORE Alpaca market data. They never run (not even with --force)
# until the owner has verified the Alpaca market-data terms allow storing data for this use.
LICENCE_GATED = ("daily", "intraday")
LICENCE_KEY = "licence.alpaca_storage.confirmed"


def licence_confirmed(conn: sqlite3.Connection) -> bool:
    from .db import kv_get
    return kv_get(conn, LICENCE_KEY, "false") == "true"


@contextlib.contextmanager
def single_instance(lock_dir: str, name: str, wait_seconds: float = 0) -> Iterator[None]:
    """Exclusive flock. wait_seconds=0 -> skip immediately if held (timers); >0 -> wait (deploy backup)."""
    import time as _time
    Path(lock_dir).mkdir(parents=True, exist_ok=True)
    fd = os.open(os.path.join(lock_dir, f"{name}.lock"), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        deadline = _time.monotonic() + wait_seconds
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if _time.monotonic() >= deadline:
                    raise AlreadyRunning(f"lock {name} held by another job") from None
                _time.sleep(2)
        yield
    finally:
        os.close(fd)


def load_calendar(conn: sqlite3.Connection) -> MarketCalendar:
    overrides = {}
    for r in conn.execute("SELECT * FROM calendar_overrides"):
        d = date.fromisoformat(r["session_date"])
        overrides[d] = None if not r["open_et"] else (time.fromisoformat(r["open_et"]), time.fromisoformat(r["close_et"]))
    return MarketCalendar(overrides)


HEAVY_LOCK = "heavy"  # one heavy job at a time on the 1 GB VM (collect/scan/backup/universe)


@contextlib.contextmanager
def worker_run(conn: sqlite3.Connection, settings, name: str, force: bool = False,
               wait_seconds: float = 0) -> Iterator[dict]:
    """Lock + enabled check + worker_runs record. Yields a dict for the result message."""
    if name in LICENCE_GATED and not licence_confirmed(conn):
        raise LicenceNotConfirmed(
            f"worker {name} blocked: Alpaca data-storage licence not confirmed by owner (scanner.cli licence-confirm)")
    if not force and not worker_enabled(conn, name):
        raise WorkerDisabled(f"worker {name} is disabled (enable requires owner approval)")
    with single_instance(settings.lock_dir, HEAVY_LOCK, wait_seconds):
        cur = conn.execute("INSERT INTO worker_runs(worker,started_at,status) VALUES(?,?,'running')",
                           (name, iso(utcnow())))
        run_id = cur.lastrowid
        info: dict = {}
        try:
            yield info
        except Exception as e:
            conn.execute("UPDATE worker_runs SET finished_at=?, status='failed', message=? WHERE id=?",
                         (iso(utcnow()), f"{type(e).__name__}: {str(e)[:300]}", run_id))
            raise
        conn.execute("UPDATE worker_runs SET finished_at=?, status='ok', message=? WHERE id=?",
                     (iso(utcnow()), str(info)[:1000], run_id))


BENCHMARK_SYMBOLS = ("QQQ",)      # market benchmark (Nasdaq-listed ETF; same SIP feed/licence scope as the stocks)


def daily_symbols(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        """SELECT symbol FROM symbols WHERE active=1 AND is_common=1
           UNION SELECT w.symbol FROM watchlist w JOIN symbols s ON s.symbol=w.symbol WHERE s.active=1
           UNION SELECT symbol FROM symbols WHERE active=1 AND symbol IN (%s)""" % ",".join("?" * len(BENCHMARK_SYMBOLS)),
        BENCHMARK_SYMBOLS)
    return sorted(r[0] for r in rows)


def run_daily(conn, client, settings, now: datetime | None = None) -> dict:
    now = now or utcnow()
    cal = load_calendar(conn)
    col = Collector(conn, client, cal, settings)
    res = col.collect("1Day", daily_symbols(conn), now)
    out = {"requested": res.requested, "ok": len(res.ok), "failed": len(res.failed),
           "skipped_backoff": len(res.skipped_backoff), "bars": res.bars_written, "batches": res.batches}
    out["scan"] = run_daily_scan(conn, cal, settings, now)
    out["evaluation"] = refresh_evaluation(conn, cal, settings)
    out["backtest"] = refresh_backtest(conn, cal, settings)
    # Nightly trade-classification back-fill LAST (it uses the time left before the backup window).
    if settings.flow_enabled:
        from . import flow, ideas_state
        try:
            out["flow"] = flow.run_backfill(conn, client, cal, settings, utcnow())
            ideas_state.evaluate(conn, utcnow(), trigger="flow")
            from .decisions import round_trip_cost
            rep = flow.study(conn, round_trip_cost()["round_trip_pct"])
            kv_set(conn, "flow.study", json.dumps(rep))
            out["flow"]["study_groups"] = len(rep["groups"])
        except Exception as e:  # noqa: BLE001 - classification never blocks the daily scan
            out["flow"] = {"error": type(e).__name__}
    return out


BACKTEST_EVERY_DAYS = 6
BACKTEST_KEEP = 10


def refresh_backtest(conn, cal, settings, force: bool = False, cfg=None) -> dict:
    """Weekly full backtest after the daily scan (same heavy-job lock). Resumable via a checkpoint file next
    to the backups. Results are versioned in backtest_runs (last BACKTEST_KEEP kept). Never fails the daily job."""
    import json as _json
    import time as _time
    from pathlib import Path
    from .backtest import ENGINE_VERSION, BacktestConfig, run_backtest
    from .db import parse_iso, utcnow, iso as _iso
    cfg = cfg or BacktestConfig()
    last = conn.execute("SELECT created_at, engine_version FROM backtest_runs WHERE status='ok' "
                        "ORDER BY id DESC LIMIT 1").fetchone()
    # Weekly, except once right after an engine upgrade (new methodology -> fresh results without waiting a week).
    if (last and not force and last[1] == ENGINE_VERSION
            and (utcnow() - parse_iso(last[0])).days < BACKTEST_EVERY_DAYS):
        return {"ok": True, "skipped": "last backtest less than 6 days ago (weekly)"}
    ck = str(Path(settings.backup_dir).parent / "backtest.checkpoint.json")
    t0 = _time.monotonic()
    try:
        rep = run_backtest(conn, cal, settings, cfg, checkpoint_path=ck)
        secs = round(_time.monotonic() - t0, 1)
        status = "ok" if "error" not in rep else "no_data"
        conn.execute("INSERT INTO backtest_runs(created_at,engine_version,config_key,config_json,status,seconds,report_json) "
                     "VALUES(?,?,?,?,?,?,?)", (_iso(utcnow()), ENGINE_VERSION, cfg.key(), _json.dumps(rep.get("config", {})),
                                               status, secs, _json.dumps(rep)))
        conn.execute("DELETE FROM backtest_runs WHERE id NOT IN (SELECT id FROM backtest_runs ORDER BY id DESC LIMIT ?)",
                     (BACKTEST_KEEP,))
        return {"ok": status == "ok", "seconds": secs, "status": status}
    except Exception as e:  # noqa: BLE001 - recorded; the daily scan result stays valid; checkpoint allows resume
        log.warning("backtest failed: %s", e)
        return {"ok": False, "error": str(e)[:300]}


EVALUATION_EVERY_DAYS = 6


def refresh_evaluation(conn, cal, settings, force: bool = False) -> dict:
    """Re-run the point-in-time signal evaluation after the daily scan (same heavy-job lock).
    Secondary: a failure here is recorded but never fails the daily collection/scan."""
    import json as _json
    import time as _time
    from .db import kv_set
    from .evaluate import evaluate
    from .db import kv_get, parse_iso, utcnow
    prev = kv_get(conn, "evaluation.latest")
    if prev and not force:
        try:
            age = utcnow() - parse_iso(_json.loads(prev)["generated_at"])
            if age.days < EVALUATION_EVERY_DAYS:     # full-history pass is CPU-heavy on 1/8-OCPU burst VMs
                return {"ok": True, "skipped": f"last evaluation {age.days} d ago (weekly)"}
        except (KeyError, ValueError):
            pass
    t0 = _time.monotonic()
    try:
        rep = evaluate(conn, cal, settings)
        rep["seconds"] = round(_time.monotonic() - t0, 1)
        kv_set(conn, "evaluation.latest", _json.dumps(rep))
        return {"ok": True, "seconds": rep["seconds"], "sessions": rep.get("signal_range", {}).get("sessions")}
    except Exception as e:  # noqa: BLE001 - recorded, daily result stays valid
        log.warning("evaluation failed: %s", e)
        return {"ok": False, "error": str(e)[:300]}


def run_intraday(conn, client, settings, now: datetime | None = None) -> dict:
    now = now or utcnow()
    cal = load_calendar(conn)
    end = completed_end(now, settings.feed_delay_minutes)
    sess = cal.session(end.astimezone(ET).date())
    if sess is None or end < sess.open_utc:
        return {"skipped": "no session data available yet"}
    syms = [r[0] for r in conn.execute("SELECT symbol FROM intraday_state ORDER BY rank")]
    if settings.flow_enabled:          # 5-min bars also for the Stage-2 symbols (needed by the flow study)
        from . import flow
        syms += [s_ for s_, _ in flow.select_symbols(conn, settings.flow_top_n) if s_ not in syms][:40]
    if not syms:
        return {"skipped": "no intraday candidates selected"}
    res = Collector(conn, client, cal, settings).collect("5Min", syms, now)
    out = {"requested": res.requested, "ok": len(res.ok), "failed": len(res.failed), "bars": res.bars_written}
    if settings.flow_enabled:
        from . import flow
        try:
            out["flow"] = flow.run_live(conn, client, cal, settings, now)
        except Exception as e:  # noqa: BLE001
            out["flow"] = {"error": type(e).__name__}
    out["scan"] = run_intraday_scan(conn, cal, settings, now)
    return out


def sync_calendar_overrides(conn, client, start: date, end: date) -> dict:
    """Compare Alpaca calendar with rule-based calendar; store differences as overrides."""
    alp = {date.fromisoformat(r["date"]): (r["open"], r["close"]) for r in client.get_calendar(start.isoformat(), end.isoformat())}
    rules = MarketCalendar()
    diffs = 0
    now = iso(utcnow())
    with transaction(conn):
        d = start
        from datetime import timedelta
        while d <= end:
            s = rules.session(d)
            a = alp.get(d)
            rule_val = None if s is None else (s.open_et.strftime("%H:%M"), s.close_et.strftime("%H:%M"))
            if rule_val != a:
                diffs += 1
                conn.execute(
                    "INSERT INTO calendar_overrides(session_date,open_et,close_et,source,updated_at) VALUES(?,?,?,?,?) "
                    "ON CONFLICT(session_date) DO UPDATE SET open_et=excluded.open_et, close_et=excluded.close_et, "
                    "source=excluded.source, updated_at=excluded.updated_at",
                    (d.isoformat(), a[0] if a else None, a[1] if a else None, "alpaca", now))
            d += timedelta(days=1)
    return {"days": len(alp), "differences": diffs}
