#!/usr/bin/env python3
"""Production-scale memory benchmark for the 1 GB VM (synthetic data only).

    python scripts/membench.py --workdir /tmp/mb [--symbols 3500] [--wrap "<prefix with {limit}>"]

Each phase runs in its own process through the REAL code paths (Collector, scans, backup, API) and
reports its peak RSS. With --wrap (CI) every phase is started inside a cgroup that enforces the
production MemoryMax, e.g. --wrap "sudo systemd-run --scope --quiet -p MemoryMax={limit} -p MemorySwapMax=0 --".
Fails (exit 1) if any phase exceeds its budget or is OOM-killed.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import resource
import shlex
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(os.environ.get("MEMBENCH_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT))

# phase -> (budget MiB for peak RSS, cgroup MemoryMax used in production units)
PHASES = {
    "backfill": (150, "256M"),   # first-run daily backfill of the whole universe (batches of 25)
    "daily": (150, "256M"),      # daily scan + weekly evaluation + weekly backtest (streamed per symbol)
    "intraday": (150, "256M"),   # 5-min collect + scan for top-10
    "backup": (100, "256M"),     # SQLite online backup + gzip + restore drill
    "api": (120, "160M"),        # uvicorn + FastAPI serving dashboard queries
}
SESSION = date(2025, 11, 26)


def settings_for(workdir: Path, symbols: int):
    from scanner.config import Settings
    return dataclasses.replace(Settings(), db_path=str(workdir / "bench.db"), lock_dir=str(workdir / "locks"),
                               backup_dir=str(workdir / "backups"), alpaca_key_id="", alpaca_secret_key="",
                               api_token_sha256=hashlib.sha256(b"bench-token").hexdigest())


def sym(i: int) -> str:
    s, n = "", i
    for _ in range(4):
        s = chr(65 + n % 26) + s
        n //= 26
    return "Z" + s  # 5 letters, never a real-looking 1-4 letter ticker


class LazySource:
    """Alpaca-shaped synthetic bars generated on demand (no big up-front structures)."""
    feed = "synthetic"

    def __init__(self, cal):
        self.cal = cal
        self.daily_days = None

    def get_bars(self, symbols, timeframe, start, end, limit=10000):
        from scanner.db import iso, parse_iso
        from scanner.market_calendar import ET
        s, e = parse_iso(start), parse_iso(end)
        out = {}
        for k, smb in enumerate(symbols):
            h = sum(map(ord, smb))
            bars = []
            if timeframe == "1Day":
                d = s.astimezone(ET).date()
                i = 0
                while d <= e.astimezone(ET).date():
                    if self.cal.is_trading_day(d):
                        p = 5 + (h % 90) + ((i * 7 + h) % 13) / 10
                        v = 100_000 + (h % 50) * 20_000 + ((i * 31 + h) % 17) * 5_000
                        bars.append({"t": iso(datetime(d.year, d.month, d.day, tzinfo=ET)), "o": p, "h": p * 1.02,
                                     "l": p * 0.98, "c": p * 1.001, "v": v, "n": 100, "vw": p})
                        i += 1
                    d += timedelta(days=1)
            else:
                d = s.astimezone(ET).date()
                while d <= e.astimezone(ET).date():
                    sess = self.cal.session(d)
                    if sess:
                        t, n = sess.open_utc, 0
                        while t + timedelta(minutes=5) <= sess.close_utc:
                            p = 10 + (h % 20) + (n % 9) / 100
                            bars.append({"t": iso(t), "o": p, "h": p + 0.05, "l": p - 0.05, "c": p, "v": 1000 + n * 10})
                            t += timedelta(minutes=5)
                            n += 1
                    d += timedelta(days=1)
            out[smb] = [b for b in bars if s <= parse_iso(b["t"]) <= e]
        return out


def phase(name: str, workdir: Path, symbols: int) -> dict:
    from scanner.collector import Collector
    from scanner.db import connect, migrate
    from scanner.market_calendar import MarketCalendar
    st = settings_for(workdir, symbols)
    cal = MarketCalendar()
    now = cal.session(SESSION).close_utc + timedelta(minutes=30)
    t0 = time.monotonic()
    info: dict = {}
    conn = connect(st.db_path)
    migrate(conn)
    if name == "backfill":
        from scanner.universe import ListedSymbol, refresh_universe
        names = [sym(i) for i in range(symbols)]
        refresh_universe(conn, [ListedSymbol(n, f"{n} Corp - Common Stock", "Q", False, "N", 100, False, False)
                                for n in names])
        res = Collector(conn, LazySource(cal), cal, st).collect("1Day", names, now)
        info = {"bars": res.bars_written, "batches": res.batches, "failed": len(res.failed)}
    elif name == "daily":
        from scanner.scan import run_daily_scan
        out = run_daily_scan(conn, cal, st, now)
        info = {k: out[k] for k in ("symbols_with_bar", "eligible", "candidates")}
        from scanner.workers import refresh_evaluation   # the daily worker always runs it after the scan
        ev = refresh_evaluation(conn, cal, st, force=True)
        if not ev["ok"]:
            raise RuntimeError(f"evaluation failed: {ev}")
        info["evaluation_seconds"] = ev["seconds"]
        from scanner.workers import refresh_backtest              # weekly backtest runs in the same job
        bt = refresh_backtest(conn, cal, st, force=True)
        if not bt["ok"]:
            raise RuntimeError(f"backtest failed: {bt}")
        info["backtest_seconds"] = bt["seconds"]
    elif name == "intraday":
        from scanner.scan import run_intraday_scan
        top = [r[0] for r in conn.execute("SELECT symbol FROM intraday_state ORDER BY rank")] or \
              [r[0] for r in conn.execute("SELECT symbol FROM symbols ORDER BY symbol LIMIT 10")]
        conn.execute("DELETE FROM intraday_state")
        for i, s in enumerate(top[:10], 1):
            conn.execute("INSERT INTO intraday_state VALUES(?,?,?,?,?)", (s, i, SESSION.isoformat(), "x", "bench"))
        res = Collector(conn, LazySource(cal), cal, st).collect("5Min", top[:10], now)
        out = run_intraday_scan(conn, cal, st, now)
        info = {"bars": res.bars_written, "with_data": out["with_data"]}
    elif name == "backup":
        from scanner.backup import create_backup, restore_drill
        meta = create_backup(st.db_path, st.backup_dir, keep_local=1)
        drill = restore_drill(meta, st.backup_dir)   # the backup worker always runs the drill too
        if not drill["ok"]:
            raise RuntimeError(f"restore drill failed: {drill}")
        info = {"size_mb": round(meta["size_bytes"] / 2**20, 1), "integrity_ok": meta["integrity_ok"],
                "restore_drill_ok": drill["ok"]}
    elif name == "api":
        info = _api_phase(st)
    conn.close()
    info["seconds"] = round(time.monotonic() - t0, 1)
    info["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    info["db_mb"] = round(os.path.getsize(st.db_path) / 2**20, 1)
    return info


def _api_phase(st) -> dict:
    import threading
    import httpx
    import uvicorn
    from scanner.api import create_app
    app = create_app(st)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8799, log_level="warning",
                                           limit_concurrency=20))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    while not server.started:
        time.sleep(0.05)
    codes, retries, failed, errors = [], 0, 0, []
    # Fresh connection per request (no keep-alive reuse races); transport errors are retried up to 2x
    # and reported. A request that still fails counts as an error and fails the benchmark.
    with httpx.Client(base_url="http://127.0.0.1:8799", timeout=30, trust_env=False,
                      limits=httpx.Limits(max_keepalive_connections=0)) as c:
        def get(path, **kw):
            nonlocal retries, failed
            for attempt in range(3):
                try:
                    r = c.get(path, **kw)
                    if r.status_code >= 300 and len(errors) < 5:
                        errors.append({"path": path, "status": r.status_code, "body": r.text[:200]})
                    return r.status_code
                except httpx.TransportError:
                    retries += 1
                    time.sleep(0.2)
            failed += 1
            return 599
        for _ in range(30):
            codes.append(get("/healthz"))
            for path in ("/api/status", "/api/candidates?include_eligible=true", "/api/alerts?limit=1000",
                         "/api/symbols/ZAAAA/bars?timeframe=1Day&limit=2000", "/api/intraday", "/"):
                codes.append(get(path, headers={"Authorization": "Bearer bench-token"}))
    server.should_exit = True
    th.join(timeout=10)
    bad = sorted({x for x in codes if x >= 300})
    return {"requests": len(codes), "non_2xx": sum(1 for x in codes if x >= 300), "non_2xx_codes": bad, "errors": errors,
            "transport_retries": retries, "failed_requests": failed}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--symbols", type=int, default=3500)
    ap.add_argument("--phase")
    ap.add_argument("--wrap", default="", help="command prefix; {limit} is replaced by the phase MemoryMax")
    a = ap.parse_args()
    wd = Path(a.workdir)
    wd.mkdir(parents=True, exist_ok=True)
    if a.phase:
        print("RESULT " + json.dumps(phase(a.phase, wd, a.symbols)))
        return 0
    rows, ok = [], True
    for name, (budget, limit) in PHASES.items():
        cmd = shlex.split(a.wrap.format(limit=limit)) + [sys.executable, __file__, "--workdir", str(wd),
                                                         "--symbols", str(a.symbols), "--phase", name]
        p = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
        line = next((l for l in p.stdout.splitlines() if l.startswith("RESULT ")), None)
        if p.returncode != 0 or line is None:
            ok = False
            rows.append({"phase": name, "status": f"FAILED rc={p.returncode} (OOM-killed if 137/-9)",
                         "stderr": p.stderr[-500:]})
            continue
        r = json.loads(line[7:])
        r["phase"], r["budget_mb"], r["memory_max"] = name, budget, limit
        r["status"] = "ok" if r["peak_rss_mb"] <= budget else "OVER BUDGET"
        ok &= r["status"] == "ok"
        if name == "api" and r.get("non_2xx"):
            r["status"] = "API errors"
            ok = False
        rows.append(r)
    print(json.dumps(rows, indent=2))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write("### Memory budget (1 GB VM profile)\n\n| phase | peak RSS MB | budget | MemoryMax | seconds | status |\n|---|---|---|---|---|---|\n")
            for r in rows:
                f.write(f"| {r['phase']} | {r.get('peak_rss_mb','-')} | {r.get('budget_mb','-')} | {r.get('memory_max','-')} | {r.get('seconds','-')} | {r['status']} |\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
