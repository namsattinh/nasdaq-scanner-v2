"""FastAPI app: authenticated data/status endpoints, minimal public health, WebSocket push.

- Auth: ``Authorization: Bearer <token>``; server stores only SHA256(token)
  (SCANNER_API_TOKEN_SHA256). If unset, every protected endpoint returns 503 (fail closed).
- OpenAPI/docs are disabled (no unauthenticated schema exposure).
- /healthz returns only {"status": "ok"|"degraded"}.
- WebSocket /ws: client sends {"token": "..."} first; server pushes a snapshot every 30 s.
- Read-only DB connections for data endpoints; writes only for watchlist and alert suppression.
- No trading endpoints exist.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
from datetime import timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .config import Settings, get_settings
from .db import LATEST_SCHEMA_VERSION, iso, kv_get, parse_iso, schema_version, session, utcnow
from .workers import WORKERS

STATIC = Path(__file__).parent / "static"
SYMBOL_RE = re.compile(r"^[A-Z]{1,5}$")
WS_REFRESH_SECONDS = 30


class SuppressBody(BaseModel):
    suppressed: bool = True


class WatchBody(BaseModel):
    symbol: str = Field(min_length=1, max_length=5)
    note: str = Field("", max_length=200)


def token_ok(settings: Settings, token: str | None) -> bool:
    if not settings.api_token_sha256 or not token:
        return False
    digest = hashlib.sha256(token.encode()).hexdigest()
    return hmac.compare_digest(digest, settings.api_token_sha256.lower())


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="NASDAQ Scanner V2", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; connect-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'")
        return resp

    def require_auth(request: Request) -> None:
        if not settings.api_token_sha256:
            raise HTTPException(503, "API token not configured")
        auth = request.headers.get("authorization", "")
        tok = auth[7:] if auth.lower().startswith("bearer ") else None
        if not token_ok(settings, tok):
            raise HTTPException(401, "unauthorized", headers={"WWW-Authenticate": "Bearer"})

    def ro():
        with session(settings.db_path, readonly=True, cross_thread=True) as conn:
            yield conn

    def rw():
        with session(settings.db_path, cross_thread=True) as conn:
            yield conn

    auth = [Depends(require_auth)]

    @app.get("/healthz")
    def healthz():
        try:
            with session(settings.db_path, readonly=True) as conn:
                conn.execute("SELECT 1").fetchone()
            return {"status": "ok"}
        except Exception:
            return JSONResponse({"status": "degraded"}, status_code=503)

    @app.get("/api/status", dependencies=auth)
    def status(conn=Depends(ro)):
        return build_status(conn, settings)

    @app.get("/api/candidates", dependencies=auth)
    def candidates(date: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
                   include_eligible: bool = False, conn=Depends(ro)):
        if date:
            run = conn.execute("SELECT * FROM scan_runs WHERE run_id=?", (f"daily-{date}",)).fetchone()
        else:
            run = conn.execute("SELECT * FROM scan_runs WHERE kind='daily' ORDER BY session_date DESC LIMIT 1").fetchone()
        if not run:
            return {"run": None, "rows": []}
        q = "SELECT * FROM scan_results WHERE run_id=?" + ("" if include_eligible else " AND is_candidate=1")
        rows = [_result(r) for r in conn.execute(q + " ORDER BY is_candidate DESC, rank, rvol DESC", (run["run_id"],))]
        return {"run": _run(run), "rows": rows}

    @app.get("/api/intraday", dependencies=auth)
    def intraday(conn=Depends(ro)):
        run = conn.execute("SELECT * FROM scan_runs WHERE kind='intraday' ORDER BY data_through DESC LIMIT 1").fetchone()
        tracked = [dict(r) for r in conn.execute("SELECT * FROM intraday_state ORDER BY rank")]
        rows = [_result(r) for r in conn.execute("SELECT * FROM scan_results WHERE run_id=? ORDER BY rank",
                                                 (run["run_id"],))] if run else []
        return {"run": _run(run) if run else None, "tracked": tracked, "rows": rows}

    @app.get("/api/symbols/{symbol}/bars", dependencies=auth)
    def bars(symbol: str, timeframe: str = Query("1Day", pattern=r"^(1Day|5Min)$"),
             limit: int = Query(120, ge=1, le=2000), conn=Depends(ro)):
        symbol = _sym(symbol)
        rows = conn.execute(
            "SELECT ts,session_date,open,high,low,close,volume,vwap,feed FROM bars WHERE symbol=? AND timeframe=? "
            "ORDER BY ts DESC LIMIT ?", (symbol, timeframe, limit)).fetchall()
        meta = conn.execute("SELECT symbol,name,classification,is_common,active FROM symbols WHERE symbol=?",
                            (symbol,)).fetchone()
        return {"symbol": symbol, "meta": dict(meta) if meta else None, "timeframe": timeframe,
                "bars": [dict(r) for r in rows][::-1]}

    @app.get("/api/alerts", dependencies=auth)
    def alerts(symbol: str | None = None, kind: str | None = Query(None, pattern=r"^[a-z_]{1,40}$"),
               include_suppressed: bool = False, quality: str | None = Query(None, pattern=r"^[a-z_]{1,40}$"),
               limit: int = Query(200, ge=1, le=1000), conn=Depends(ro)):
        q, args = "SELECT * FROM alerts WHERE 1=1", []
        if symbol:
            q += " AND symbol=?"; args.append(_sym(symbol))
        if kind:
            q += " AND kind=?"; args.append(kind)
        if quality:
            q += " AND quality=?"; args.append(quality)
        if not include_suppressed:
            q += " AND suppressed=0"
        q += " ORDER BY created_at DESC, id DESC LIMIT ?"; args.append(limit)
        return {"alerts": [_alert(r) for r in conn.execute(q, args)]}

    @app.post("/api/alerts/{alert_id}/suppress", dependencies=auth)
    def suppress(alert_id: int, body: SuppressBody, conn=Depends(rw)):
        cur = conn.execute("UPDATE alerts SET suppressed=? WHERE id=?", (int(body.suppressed), alert_id))
        if cur.rowcount == 0:
            raise HTTPException(404, "not found")
        return {"id": alert_id, "suppressed": body.suppressed}

    @app.get("/api/evaluation", dependencies=auth)
    def evaluation(conn=Depends(ro)):
        row = conn.execute("SELECT value, updated_at FROM kv WHERE key='evaluation.latest'").fetchone()
        if row is None:
            return {"report": None, "note": "no evaluation yet; it runs after each daily scan"}
        return {"report": json.loads(row[0]), "stored_at": row[1]}

    @app.get("/api/watchlist", dependencies=auth)
    def watchlist(conn=Depends(ro)):
        rows = conn.execute(
            """SELECT w.symbol, w.note, w.added_at, s.name, s.active,
                      (SELECT close FROM bars b WHERE b.symbol=w.symbol AND b.timeframe='1Day' ORDER BY ts DESC LIMIT 1) AS last_close,
                      (SELECT session_date FROM bars b WHERE b.symbol=w.symbol AND b.timeframe='1Day' ORDER BY ts DESC LIMIT 1) AS last_session
               FROM watchlist w LEFT JOIN symbols s ON s.symbol=w.symbol ORDER BY w.symbol""").fetchall()
        return {"watchlist": [dict(r) for r in rows]}

    @app.post("/api/watchlist", dependencies=auth)
    def watch_add(body: WatchBody, conn=Depends(rw)):
        sym = _sym(body.symbol)
        conn.execute("INSERT INTO watchlist(symbol,note,added_at) VALUES(?,?,?) ON CONFLICT(symbol) DO UPDATE SET note=excluded.note",
                     (sym, body.note, iso(utcnow())))
        return {"symbol": sym}

    @app.delete("/api/watchlist/{symbol}", dependencies=auth)
    def watch_del(symbol: str, conn=Depends(rw)):
        conn.execute("DELETE FROM watchlist WHERE symbol=?", (_sym(symbol),))
        return {"symbol": symbol.upper()}

    @app.websocket("/ws")
    async def ws(websocket: WebSocket):
        await websocket.accept()
        try:
            first = await asyncio.wait_for(websocket.receive_text(), timeout=10)
            tok = json.loads(first).get("token") if first.startswith("{") else None
        except Exception:
            await websocket.close(code=4401)
            return
        if not token_ok(settings, tok):
            await websocket.close(code=4401)
            return
        try:
            while True:
                with session(settings.db_path, readonly=True) as conn:
                    await websocket.send_json({"type": "snapshot", "status": build_status(conn, settings)})
                await asyncio.sleep(WS_REFRESH_SECONDS)
        except (WebSocketDisconnect, RuntimeError):
            return

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def build_status(conn, settings: Settings) -> dict:
    now = utcnow()
    workers = {}
    for w in WORKERS:
        last = conn.execute("SELECT started_at,finished_at,status,message FROM worker_runs WHERE worker=? "
                            "ORDER BY id DESC LIMIT 1", (w,)).fetchone()
        workers[w] = {"enabled": kv_get(conn, f"worker.{w}.enabled", "false") == "true",
                      "last_run": dict(last) if last else None}
    latest = {}
    for tf in ("1Day", "5Min"):
        r = conn.execute("SELECT MAX(ts) FROM bars WHERE timeframe=?", (tf,)).fetchone()
        latest[tf] = r[0]
    last_intraday = conn.execute("SELECT data_through FROM scan_runs WHERE kind='intraday' "
                                 "ORDER BY data_through DESC LIMIT 1").fetchone()
    lag = None
    if last_intraday and last_intraday[0]:
        lag = int((now - parse_iso(last_intraday[0])) / timedelta(minutes=1))
    backup = conn.execute("SELECT created_at,sha256,integrity_ok,uploaded FROM backups ORDER BY id DESC LIMIT 1").fetchone()
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("symbols", "bars", "alerts", "watchlist")}
    counts["active_common"] = conn.execute("SELECT COUNT(*) FROM symbols WHERE active=1 AND is_common=1").fetchone()[0]
    storage = {}
    try:
        import os
        import shutil
        storage["db_size_bytes"] = sum(os.path.getsize(settings.db_path + sfx) for sfx in ("", "-wal")
                                       if os.path.exists(settings.db_path + sfx))
        du = shutil.disk_usage(os.path.dirname(os.path.abspath(settings.db_path)))
        storage["disk_free_bytes"], storage["disk_total_bytes"] = du.free, du.total
    except OSError:
        pass
    from .health import system_stats
    return {
        "version": __version__, "server_time_utc": iso(now), "storage": storage,
        "system": system_stats(settings.db_path), "display_tz": settings.display_tz,
        "feed": settings.feed, "realtime": False, "feed_delay_minutes": settings.feed_delay_minutes,
        "intraday_data_lag_minutes": lag, "latest_bar_ts": latest,
        "schema_version": schema_version(conn), "code_schema_version": LATEST_SCHEMA_VERSION,
        "workers": workers, "counts": counts,
        "licence": {"alpaca_storage_confirmed": kv_get(conn, "licence.alpaca_storage.confirmed", "false") == "true",
                    "note": kv_get(conn, "licence.alpaca_storage.note"), "at": kv_get(conn, "licence.alpaca_storage.at")}, "last_backup": dict(backup) if backup else None,
    }


def _sym(s: str) -> str:
    s = s.upper().strip()
    if not SYMBOL_RE.match(s):
        raise HTTPException(422, "invalid symbol")
    return s


def _run(r) -> dict:
    d = dict(r)
    d["stats"] = json.loads(d.pop("stats_json") or "{}")
    d["realtime"] = bool(d["realtime"])
    return d


def _result(r) -> dict:
    d = dict(r)
    d["metrics"] = json.loads(d.pop("metrics_json") or "{}")
    return d


def _alert(r) -> dict:
    d = dict(r)
    d["details"] = json.loads(d.pop("details_json") or "{}")
    d["realtime"] = bool(d["realtime"])
    d["suppressed"] = bool(d["suppressed"])
    d.pop("dedupe_key", None)
    return d


def app_factory() -> FastAPI:  # uvicorn --factory scanner.api:app_factory
    return create_app()
