"""Operational checks.

selftest     - live, read-only: Alpaca SIP entitlement (daily + 5Min), Nasdaq directory, calendar agreement.
health_check - offline: data freshness, worker failures, backup age. Used by the scheduled Verify workflow.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from .alpaca import AlpacaError, AuthError
from .collector import completed_end
from .db import iso, parse_iso, utcnow, worker_enabled
from .market_calendar import MarketCalendar
from .workers import WORKERS, load_calendar


def selftest(conn, client, settings, directory_text: str | None = None) -> dict:
    checks: dict[str, dict] = {}
    now = utcnow()
    end = completed_end(now, settings.feed_delay_minutes)
    cal = load_calendar(conn)
    last = cal.last_completed_session(end)
    try:
        bars = client.get_bars(["AAPL"], "1Day", iso(end - timedelta(days=14)), iso(end))["AAPL"]
        checks["alpaca_sip_daily"] = {"ok": len(bars) >= 5, "bars": len(bars), "feed": client.feed,
                                      "latest": bars[-1]["t"] if bars else None}
        s = cal.session(last)
        intr = client.get_bars(["AAPL"], "5Min", iso(s.open_utc), iso(min(end, s.close_utc)))["AAPL"]
        checks["alpaca_sip_5min"] = {"ok": len(intr) >= 10, "bars": len(intr), "session": last.isoformat()}
    except AuthError as e:
        checks["alpaca_sip_daily"] = {"ok": False, "error": f"auth/entitlement: {e}"}
    except AlpacaError as e:
        checks["alpaca_sip_daily"] = {"ok": False, "error": str(e)}
    try:
        from .universe import classify, fetch_directory, parse_directory
        rows = parse_directory(directory_text if directory_text is not None else fetch_directory())
        common = sum(classify(r, settings.include_adr)[0] for r in rows)
        checks["nasdaq_directory"] = {"ok": len(rows) > 1000 and common > 500, "listed": len(rows), "common": common}
    except Exception as e:  # network/format
        checks["nasdaq_directory"] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:200]}
    try:
        today = now.date()
        alp = {date.fromisoformat(r["date"]): (r["open"], r["close"])
               for r in client.get_calendar(today.isoformat(), (today + timedelta(days=60)).isoformat())}
        rules = MarketCalendar()
        diffs = []
        d = today
        while d <= today + timedelta(days=60):
            s = rules.session(d)
            rv = None if s is None else (s.open_et.strftime("%H:%M"), s.close_et.strftime("%H:%M"))
            if rv != alp.get(d):
                diffs.append(d.isoformat())
            d += timedelta(days=1)
        checks["calendar_vs_alpaca"] = {"ok": not diffs and bool(alp), "differences": diffs[:10]}
    except AlpacaError as e:
        checks["calendar_vs_alpaca"] = {"ok": False, "error": str(e)}
    return {"ok": all(c["ok"] for c in checks.values()), "realtime": False,
            "data_cutoff_utc": iso(end), "checks": checks}


def health_check(conn, settings, now=None) -> dict:
    now = now or utcnow()
    cal = load_calendar(conn)
    end = completed_end(now, settings.feed_delay_minutes)
    problems: list[str] = []
    expected = cal.last_completed_session(end)
    if worker_enabled(conn, "daily"):
        latest = conn.execute("SELECT MAX(session_date) FROM scan_runs WHERE kind='daily'").fetchone()[0]
        # allow one session of slack (daily job runs ~17:35 ET)
        if latest is None or date.fromisoformat(latest) < cal.previous_trading_day(expected):
            problems.append(f"daily scan stale: latest={latest} expected>={cal.previous_trading_day(expected)}")
    if worker_enabled(conn, "intraday"):
        s = cal.session(end.astimezone(cal_tz()).date())
        if s and s.open_utc + timedelta(minutes=60) < end < s.close_utc:
            r = conn.execute("SELECT MAX(data_through) FROM scan_runs WHERE kind='intraday'").fetchone()[0]
            if r is None or parse_iso(r) < end - timedelta(minutes=45):
                problems.append(f"intraday stale: data_through={r}")
    for w in WORKERS:
        if not worker_enabled(conn, w):
            continue
        rows = conn.execute("SELECT status FROM worker_runs WHERE worker=? ORDER BY id DESC LIMIT 3", (w,)).fetchall()
        if len(rows) == 3 and all(r[0] == "failed" for r in rows):
            problems.append(f"worker {w}: last 3 runs failed")
    if worker_enabled(conn, "backup"):
        b = conn.execute("SELECT MAX(created_at) FROM backups").fetchone()[0]
        enabled_at = conn.execute("SELECT updated_at FROM kv WHERE key='worker.backup.enabled'").fetchone()
        grace = enabled_at is not None and parse_iso(enabled_at[0]) > now - timedelta(days=4)
        if (b is None and not grace) or (b is not None and parse_iso(b) < now - timedelta(days=4)):
            problems.append(f"backup stale: last={b}")
        if settings.backup_par_url:
            latest = conn.execute("SELECT created_at, uploaded FROM backups ORDER BY id DESC LIMIT 1").fetchone()
            if latest is not None and not latest[1]:
                err = conn.execute("SELECT value FROM kv WHERE key='backup.offsite_error'").fetchone()
                problems.append(f"off-VM upload failed for backup {latest[0]}: {(err[0] if err else '') or 'unknown'}")
        drill = conn.execute("SELECT value FROM kv WHERE key='backup.restore_drill'").fetchone()
        if drill is not None:
            d = json.loads(drill[0])
            if not d.get("ok"):
                problems.append(f"restore drill failed: {d.get('file_name')} {d.get('error') or d.get('mismatched_tables')}")
    from .db import kv_get, kv_set
    stats = system_stats(settings.db_path)
    last = kv_get(conn, "health.oom_kills_seen")
    problems += resource_problems(stats, int(last) if last is not None else None)
    if "oom_kills_since_boot" in stats:
        kv_set(conn, "health.oom_kills_seen", str(stats["oom_kills_since_boot"]))
    return {"ok": not problems, "problems": problems, "checked_at": iso(now), "realtime": False, "system": stats}


def cal_tz():
    from .market_calendar import ET
    return ET


def system_stats(db_path: str | None = None) -> dict:
    """Cheap host metrics from /proc (Linux). Missing files -> fields omitted."""
    import os
    import shutil
    out: dict = {}
    try:
        mem = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                mem[k] = int(v.split()[0]) // 1024  # MiB
        out.update(mem_total_mb=mem.get("MemTotal"), mem_available_mb=mem.get("MemAvailable"),
                   swap_total_mb=mem.get("SwapTotal"), swap_free_mb=mem.get("SwapFree"))
    except OSError:
        pass
    try:
        with open("/proc/vmstat") as f:
            for line in f:
                if line.startswith("oom_kill "):
                    out["oom_kills_since_boot"] = int(line.split()[1])
    except OSError:
        pass
    try:
        out["load_1m"], out["load_5m"], _ = os.getloadavg()
        out["cpus"] = os.cpu_count()
    except OSError:
        pass
    if db_path:
        try:
            du = shutil.disk_usage(os.path.dirname(os.path.abspath(db_path)))
            out["disk_free_mb"] = du.free // 2**20
        except OSError:
            pass
    return out


def resource_problems(stats: dict, last_oom: int | None) -> list[str]:
    p = []
    if stats.get("mem_available_mb") is not None and stats["mem_available_mb"] < 64:
        p.append(f"low memory: {stats['mem_available_mb']} MiB available")
    if stats.get("swap_total_mb"):
        used = stats["swap_total_mb"] - stats.get("swap_free_mb", 0)
        if used > 0.75 * stats["swap_total_mb"]:
            p.append(f"swap {used}/{stats['swap_total_mb']} MiB used")
    if last_oom is not None and stats.get("oom_kills_since_boot", 0) > last_oom:
        p.append(f"OOM kills increased: {last_oom} -> {stats['oom_kills_since_boot']}")
    if stats.get("disk_free_mb") is not None and stats["disk_free_mb"] < 2048:
        p.append(f"low disk: {stats['disk_free_mb']} MiB free")
    return p
