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
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, accounts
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


class TxBody(BaseModel):
    trade_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    symbol: str = Field(min_length=1, max_length=6)
    side: str = Field(pattern=r"^(BUY|SELL)$")
    quantity: float = Field(gt=0, lt=1e9)
    price: float = Field(gt=0, lt=1e7)
    fee: float = Field(0.0, ge=0, lt=1e6)
    fx_rate_nzd_per_usd: float | None = Field(None, gt=0, lt=100)
    fx_fee_nzd: float = Field(0.0, ge=0, lt=1e6)
    note: str = Field("", max_length=200)


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


class NewAccountBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)
    role: str = Field("member", pattern="^(admin|member)$")


class PasswordBody(BaseModel):
    current: str = Field(min_length=1, max_length=200)
    new: str = Field(min_length=1, max_length=200)


class ResetPasswordBody(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class ImportBody(BaseModel):
    csv: str = Field(min_length=1, max_length=2_000_000)
    dry_run: bool = True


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
        etag_ok = (request.method == "GET" and request.url.path.startswith("/api/") and resp.status_code == 200
                   and resp.headers.get("content-type", "").startswith("application/json"))
        if etag_ok:
            # Conditional GET: phones polling every 30 s get "304 Not Modified" (no body) while data is unchanged.
            body = b"".join([chunk async for chunk in resp.body_iterator])
            tag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
            if request.headers.get("if-none-match") == tag:
                resp = Response(status_code=304)
            else:
                resp = Response(content=body, status_code=200, media_type="application/json")
            resp.headers["ETag"] = tag
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        # Private data: never stored by shared caches; clients must revalidate (ETag) before reuse.
        resp.headers["Cache-Control"] = "private, no-cache" if etag_ok else "no-store"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; connect-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'")
        return resp

    def bearer(request: Request) -> str | None:
        h = request.headers.get("authorization", "")
        return h[7:] if h.lower().startswith("bearer ") else None

    def principal_for(tok: str | None) -> dict | None:
        """The API access token (Android app, first set-up) acts as admin; otherwise a signed-in account."""
        if token_ok(settings, tok):
            return {"id": None, "username": "access-token", "role": "admin", "kind": "token"}
        if not tok:
            return None
        try:
            with session(settings.db_path, readonly=True) as c:
                return accounts.resolve(c, tok)
        except Exception:  # noqa: BLE001 - e.g. database not migrated yet: treat as unauthenticated
            return None

    def require_auth(request: Request) -> dict:
        if not settings.api_token_sha256:
            raise HTTPException(503, "API token not configured")
        who = principal_for(bearer(request))
        if who is None:
            raise HTTPException(401, "unauthorized", headers={"WWW-Authenticate": "Bearer"})
        return who

    def require_admin(who: dict = Depends(require_auth)) -> dict:
        if who["role"] != "admin":
            raise HTTPException(403, "admin only")
        return who

    login_by_user = accounts.LoginLimiter(5, 15 * 60)
    login_by_addr = accounts.LoginLimiter(20, 15 * 60)

    def client_addr(request: Request) -> str:
        # Caddy sets X-Forwarded-For; the last entry is the address Caddy itself saw.
        xff = request.headers.get("x-forwarded-for", "")
        return (xff.split(",")[-1].strip() if xff else "") or (request.client.host if request.client else "?")

    def ro():
        with session(settings.db_path, readonly=True, cross_thread=True) as conn:
            yield conn

    def rw():
        with session(settings.db_path, cross_thread=True) as conn:
            yield conn

    auth = [Depends(require_auth)]

    # ---- accounts (v0.15.0) --------------------------------------------------------------------------------
    @app.post("/api/auth/login")
    def auth_login(body: LoginBody, request: Request, conn=Depends(rw)):
        if not settings.api_token_sha256:
            raise HTTPException(503, "API token not configured")
        ukey, akey = body.username.strip().lower(), client_addr(request)
        if login_by_user.blocked(ukey) or login_by_addr.blocked(akey):
            raise HTTPException(429, "Đăng nhập sai quá nhiều lần. Thử lại sau 15 phút.")
        res = accounts.login(conn, body.username, body.password)
        if res is None:
            login_by_user.fail(ukey); login_by_addr.fail(akey)
            raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
        login_by_user.reset(ukey)
        return res

    @app.post("/api/auth/logout")
    def auth_logout(request: Request, who: dict = Depends(require_auth), conn=Depends(rw)):
        if who["kind"] == "account":
            accounts.logout(conn, bearer(request) or "")
        return {"ok": True}

    @app.get("/api/auth/me")
    def auth_me(who: dict = Depends(require_auth)):
        return {"username": who["username"], "role": who["role"], "kind": who["kind"]}

    @app.post("/api/auth/password")
    def auth_password(body: PasswordBody, request: Request, who: dict = Depends(require_auth), conn=Depends(rw)):
        if who["kind"] != "account":
            raise HTTPException(400, "Mã truy cập không có mật khẩu để đổi")
        try:
            accounts.change_password(conn, who["id"], body.current, body.new, bearer(request))
        except accounts.AccountError as e:
            raise HTTPException(400, str(e)) from None
        return {"ok": True}

    @app.get("/api/accounts")
    def accounts_list(who: dict = Depends(require_admin), conn=Depends(ro)):
        return {"accounts": accounts.list_accounts(conn), "me": who["username"]}

    @app.post("/api/accounts", status_code=201)
    def accounts_create(body: NewAccountBody, who: dict = Depends(require_admin), conn=Depends(rw)):
        try:
            return accounts.create_account(conn, body.username, body.password, body.role, who["username"])
        except accounts.AccountError as e:
            raise HTTPException(400, str(e)) from None

    @app.post("/api/accounts/{account_id}/password")
    def accounts_reset_password(account_id: int, body: ResetPasswordBody, request: Request,
                                who: dict = Depends(require_admin), conn=Depends(rw)):
        mine = who["kind"] == "account" and who["id"] == account_id
        try:
            ok = accounts.reset_password(conn, account_id, body.password, bearer(request) if mine else None)
        except accounts.AccountError as e:
            raise HTTPException(400, str(e)) from None
        if not ok:
            raise HTTPException(404, "not found")
        return {"ok": True}

    @app.delete("/api/accounts/{account_id}")
    def accounts_delete(account_id: int, who: dict = Depends(require_admin), conn=Depends(rw)):
        if who["kind"] == "account" and who["id"] == account_id:
            raise HTTPException(400, "Không thể xoá tài khoản đang đăng nhập")
        if not accounts.delete_account(conn, account_id):
            raise HTTPException(404, "not found")
        return {"ok": True}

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
            "SELECT ts,session_date,open,high,low,close,volume,vwap,trade_count,feed FROM bars WHERE symbol=? AND timeframe=? "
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

    @app.get("/api/backtest", dependencies=auth)
    def backtest(run_id: int | None = Query(None, ge=1), section: str | None = Query(None, pattern=r"^[a-z_]{1,40}$"),
                 conn=Depends(ro)):
        """Stored backtest report (computed weekly on the server; never computed on request).
        `section` returns one top-level part (e.g. strategy) to keep phone downloads small."""
        q = "SELECT id, created_at, engine_version, config_key, status, seconds, report_json FROM backtest_runs "
        row = (conn.execute(q + "WHERE id=?", (run_id,)) if run_id else
               conn.execute(q + "WHERE status='ok' ORDER BY id DESC LIMIT 1")).fetchone()
        if row is None:
            return {"run": None, "report": None, "note": "No backtest yet. It runs weekly after the daily scan."}
        rep = json.loads(row["report_json"])
        if section:
            rep = {section: rep.get(section), "coverage": rep.get("coverage"), "config": rep.get("config"),
                   "limitations": rep.get("limitations"), "generated_at": rep.get("generated_at")}
        run = {k: row[k] for k in ("id", "created_at", "engine_version", "config_key", "status", "seconds")}
        return {"run": run, "report": rep}

    @app.get("/api/backtest/runs", dependencies=auth)
    def backtest_runs(conn=Depends(ro)):
        rows = conn.execute("SELECT id, created_at, engine_version, config_key, config_json, status, seconds "
                            "FROM backtest_runs ORDER BY id DESC LIMIT 20").fetchall()
        return {"runs": [{**{k: r[k] for k in ("id", "created_at", "engine_version", "config_key", "status", "seconds")},
                          "config": json.loads(r["config_json"] or "{}")} for r in rows]}

    @app.get("/api/setups", dependencies=auth)
    def setups_list(state: str | None = Query(None, pattern=r"^[A-Z ]{3,24}$"), limit: int = Query(100, ge=1, le=500),
                    conn=Depends(ro)):
        """EXPERIMENTAL research states (R2) of the latest scanned session, with counts per state.
        Ordered by state priority, then bullish score. Not trading instructions; not validated."""
        from .setups import SETUP_VERSION, STATES
        last = conn.execute("SELECT MAX(session_date) FROM signal_states WHERE setup_version=?", (SETUP_VERSION,)).fetchone()[0]
        if last is None:
            return {"session_date": None, "counts": {}, "rows": [], "note": "no research states yet (computed by the daily scan)"}
        counts = {r[0]: r[1] for r in conn.execute(
            "SELECT state, COUNT(*) FROM signal_states WHERE session_date=? AND setup_version=? AND state IS NOT NULL "
            "GROUP BY state", (last, SETUP_VERSION))}
        q = ("SELECT s.*, f.features_json FROM signal_states s LEFT JOIN daily_features f ON f.session_date=s.session_date "
             "AND f.symbol=s.symbol AND f.feature_version=(SELECT MAX(feature_version) FROM daily_features "
             "WHERE session_date=s.session_date AND symbol=s.symbol) WHERE s.session_date=? AND s.setup_version=? AND s.state IS NOT NULL")
        args: list = [last, SETUP_VERSION]
        if state:
            q += " AND s.state=?"; args.append(state)
        prio = {st: i for i, st in enumerate(STATES)}
        rows = []
        for r in conn.execute(q, args):
            f = json.loads(r["features_json"]) if r["features_json"] else {}
            rows.append({"symbol": r["symbol"], "state": r["state"], "since": r["since"], "age": r["age"],
                         "bullish": r["bullish"], "bearish": r["bearish"], "risk": r["risk"], "strength": r["strength"],
                         "price": f.get("price"), "change_pct": f.get("change_pct"), "rvol": f.get("rvol"),
                         "score": f.get("score"), "detail": json.loads(r["detail_json"])})
        rows.sort(key=lambda x: (prio.get(x["state"], 99), -(x["bullish"] or 0), x["symbol"]))
        return {"session_date": last, "setup_version": SETUP_VERSION, "counts": counts, "rows": rows[:limit],
                "note": "EXPERIMENTAL research states; not trading instructions; validation status per state is in the backtest"}

    @app.get("/api/symbols/{symbol}/setup", dependencies=auth)
    def symbol_setup(symbol: str, conn=Depends(ro)):
        from .setups import SETUP_VERSION
        symbol = _sym(symbol)
        rows = conn.execute("SELECT session_date, state, since, age, bullish, bearish, risk, strength, detail_json "
                            "FROM signal_states WHERE symbol=? AND setup_version=? ORDER BY session_date DESC LIMIT 20",
                            (symbol, SETUP_VERSION)).fetchall()
        hist = [{**{k: r[k] for k in ("session_date", "state", "since", "age", "bullish", "bearish", "risk", "strength")},
                 "detail": json.loads(r["detail_json"])} for r in rows]
        return {"symbol": symbol, "latest": hist[0] if hist else None,
                "history": [{k: h[k] for k in ("session_date", "state", "bullish", "bearish", "risk")} for h in hist]}

    @app.get("/api/app/latest", dependencies=auth)
    def app_latest():
        """Latest published Android release. The public GitHub Releases list of THIS repository (no token, cached
        15 min in memory, 5 min after a failed check) is checked first, so a new APK is visible without a backend deploy; the shipped
        app_release.json is the fallback (and supplies min_supported_version / signing prefix)."""
        try:
            data = json.loads((Path(__file__).parent / "app_release.json").read_text())
        except (OSError, ValueError):
            raise HTTPException(503, "release metadata unavailable")
        android = dict(data.get("android") or {})
        gh = _github_latest_android()
        source = "bundled"
        if gh and (Versions_compare(gh["latest_version"], android.get("latest_version", "0.0.0")) or 0) >= 0:
            android.update(gh); source = "github"
        return {"android": android, "backend_version": __version__, "source": source, "checked_at": iso(utcnow())}

    @app.get("/api/market", dependencies=auth)
    def market(conn=Depends(ro)):
        """Light endpoint for frequent polling (mobile): market status + data freshness. No table scans."""
        return build_market(conn, settings)

    @app.get("/api/ranking", dependencies=auth)
    def ranking(date: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
                limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0, le=5000), conn=Depends(ro)):
        """Stored eligible rows of a daily run ordered by composite score (explainable; not a probability)."""
        if date:
            run = conn.execute("SELECT * FROM scan_runs WHERE run_id=?", (f"daily-{date}",)).fetchone()
        else:
            run = conn.execute("SELECT * FROM scan_runs WHERE kind='daily' ORDER BY session_date DESC LIMIT 1").fetchone()
        if not run:
            return {"run": None, "rows": [], "total": 0}
        rows = [_result(r) for r in conn.execute("SELECT * FROM scan_results WHERE run_id=? AND eligible=1",
                                                 (run["run_id"],))]
        def _score(r):
            v = (r["metrics"].get("score") or {}).get("score")
            return v if isinstance(v, (int, float)) else None     # 0.0 is a real score; None = not computed

        # Rows WITH a score first (score desc), then rows without one (RVOL desc). A missing score is never 0.
        rows.sort(key=lambda r: (_score(r) is None, -(_score(r) or 0.0), -(r.get("rvol") or 0.0), r["symbol"]))
        scored = 0
        for r in rows:
            if _score(r) is not None:
                scored += 1
                r["score_rank"] = scored
            else:
                r["score_rank"] = None
        note = "score = heuristic rank 0-100 from documented components; not a probability of success"
        if rows and scored == 0:
            note += ("; NO SCORES in this run: it was computed by a backend version older than the score "
                     "(v0.5.0). Rows are ordered by RVOL. The next daily scan recomputes them.")
        return {"run": _run(run), "total": len(rows), "scored": scored, "rows": rows[offset:offset + limit],
                "note": note}

    @app.get("/api/symbols", dependencies=auth)
    def search(q: str = Query(..., min_length=1, max_length=40), limit: int = Query(20, ge=1, le=50),
               conn=Depends(ro)):
        term = q.strip()
        up = term.upper()
        like = "%" + term.replace("\\", "").replace("%", "").replace("_", "") + "%"
        rows = conn.execute(
            "SELECT symbol,name,classification,is_common,active FROM symbols "
            "WHERE symbol LIKE ? OR name LIKE ? ORDER BY (symbol=?) DESC, (symbol LIKE ?) DESC, active DESC, symbol "
            "LIMIT ?", (up + "%", like, up, up + "%", limit)).fetchall()
        return {"results": [dict(r) for r in rows]}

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
        return _with_reeval(conn, lambda: (conn.execute(
            "INSERT INTO watchlist(symbol,note,added_at) VALUES(?,?,?) ON CONFLICT(symbol) DO UPDATE SET note=excluded.note",
            (sym, body.note, iso(utcnow()))), {"symbol": sym})[1])

    @app.delete("/api/watchlist/{symbol}", dependencies=auth)
    def watch_del(symbol: str, conn=Depends(rw)):
        return _with_reeval(conn, lambda: (conn.execute("DELETE FROM watchlist WHERE symbol=?", (_sym(symbol),)),
                                           {"symbol": symbol.upper()})[1])

    # ---- Portfolio (v0.13.0): the owner's holdings; personal data, never leaves the VM except in private backups.
    @app.get("/api/portfolio", dependencies=auth)
    def portfolio_get(conn=Depends(ro)):
        from .portfolio import positions
        return positions(conn)

    @app.get("/api/portfolio/transactions", dependencies=auth)
    def portfolio_tx(conn=Depends(ro)):
        rows = conn.execute("SELECT id, trade_date, symbol, side, quantity, price, currency, fee, fx_rate_nzd_per_usd, "
                            "fx_fee_nzd, source, note, market, import_id FROM portfolio_transactions ORDER BY trade_date DESC, id DESC").fetchall()
        return {"transactions": [dict(r) for r in rows]}

    def _with_reeval(conn, fn):
        """Portfolio / watchlist change and the Trade Ideas re-evaluation in ONE transaction (atomic): ownership
        and SELL/HOLD/BUY/WATCH are never out of step, and nothing waits for the next market scan."""
        from . import ideas_state
        from .db import transaction
        with transaction(conn):
            out = fn()
            ev = ideas_state.evaluate(conn, trigger="portfolio", in_transaction=True)
        return {**out, "ideas": {k: ev[k] for k in ("evaluated_at", "counts", "transitions")}} if isinstance(out, dict) else out

    @app.post("/api/portfolio/transactions", dependencies=auth)
    def portfolio_add(body: TxBody, conn=Depends(rw)):
        from .portfolio import add_transaction
        t = body.model_dump(); t["symbol"] = _sym(t["symbol"])
        if conn.execute("SELECT 1 FROM symbols WHERE symbol=?", (t["symbol"],)).fetchone() is None:
            raise HTTPException(422, "not a NASDAQ-listed symbol (only NASDAQ stocks are tracked)")
        t["market"] = "NASDAQ"
        return _with_reeval(conn, lambda: {"id": add_transaction(conn, t)})

    @app.delete("/api/portfolio/transactions/{tx_id}", dependencies=auth)
    def portfolio_del(tx_id: int, conn=Depends(rw)):
        def go():
            if conn.execute("DELETE FROM portfolio_transactions WHERE id=?", (tx_id,)).rowcount == 0:
                raise HTTPException(404, "not found")
            return {"id": tx_id}
        return _with_reeval(conn, go)

    @app.post("/api/portfolio/import", dependencies=auth)
    def portfolio_import(body: ImportBody, conn=Depends(rw)):
        """Sharesies transaction-report CSV. dry_run=true (default) only previews the mapping and rows.
        A real import updates ownership and re-evaluates every Trade Idea at once."""
        from .portfolio import import_csv
        if body.dry_run:
            return import_csv(conn, body.csv, dry_run=True)
        return _with_reeval(conn, lambda: import_csv(conn, body.csv, dry_run=False))

    @app.get("/api/portfolio/imports", dependencies=auth)
    def portfolio_imports(conn=Depends(ro)):
        from .portfolio import imports
        return {"imports": imports(conn)}

    @app.post("/api/portfolio/imports/{import_id}/rollback", dependencies=auth)
    def portfolio_rollback(import_id: int, conn=Depends(rw)):
        from .portfolio import rollback_import
        def go():
            n = rollback_import(conn, import_id)
            if n < 0:
                raise HTTPException(404, "import not found or already rolled back")
            return {"import_id": import_id, "removed": n}
        return _with_reeval(conn, go)

    @app.post("/api/portfolio/confirm", dependencies=auth)
    def portfolio_confirm(conn=Depends(rw)):
        from .portfolio import confirm
        return _with_reeval(conn, lambda: {"confirmed_at": confirm(conn)})

    # ---- Trade Ideas (v0.13.0): BUY / SELL / HOLD with validation gating (shadow mode until validated).
    @app.get("/api/ideas", dependencies=auth)
    def ideas_get(horizon: str = Query("5", pattern=r"^(intraday|1|3|5|10|20)$"),
                  sort: str | None = Query(None, pattern=r"^[a-z_]{3,20}$"), limit: int = Query(10, ge=0, le=5000),
                  include_shadow: bool = False, mode: str | None = Query(None, pattern=r"^(validated|experimental)$"),
                  conn=Depends(ro)):
        from .decisions import ideas
        return ideas(conn, horizon=horizon, sort=sort, limit=limit or None, include_shadow=include_shadow, mode=mode)

    @app.get("/api/ideas/version", dependencies=auth)
    def ideas_version_get(conn=Depends(ro)):
        """Tiny endpoint for lightweight polling: clients re-fetch lists only when `version` changes."""
        from .decisions import ideas_version
        return ideas_version(conn)

    @app.get("/api/symbols/{symbol}/history", dependencies=auth)
    def symbol_history(symbol: str, conn=Depends(ro)):
        from .ideas_state import history
        return {"symbol": _sym(symbol), "transitions": history(conn, _sym(symbol), 200)}

    @app.get("/api/symbols/{symbol}/idea", dependencies=auth)
    def symbol_idea(symbol: str, horizon: str = Query("5", pattern=r"^(intraday|1|3|5|10|20)$"), conn=Depends(ro)):
        from .decisions import idea_detail
        return idea_detail(conn, _sym(symbol), horizon)

    @app.websocket("/ws")
    async def ws(websocket: WebSocket):
        await websocket.accept()
        try:
            first = await asyncio.wait_for(websocket.receive_text(), timeout=10)
            tok = json.loads(first).get("token") if first.startswith("{") else None
        except Exception:
            await websocket.close(code=4401)
            return
        if principal_for(tok) is None:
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


_COUNTS_CACHE: dict[str, tuple[float, dict]] = {}
COUNTS_TTL_SECONDS = 60


def _cached_counts(conn, db_path: str) -> dict:
    """Table counts scan ~1M rows; cache them for 60 s so dashboards/phones polling status stay cheap."""
    import time
    hit = _COUNTS_CACHE.get(db_path)
    if hit and time.monotonic() - hit[0] < COUNTS_TTL_SECONDS:
        return dict(hit[1])
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("symbols", "bars", "alerts", "watchlist")}
    counts["active_common"] = conn.execute("SELECT COUNT(*) FROM symbols WHERE active=1 AND is_common=1").fetchone()[0]
    _COUNTS_CACHE[db_path] = (time.monotonic(), counts)
    return dict(counts)


def research_summary(conn) -> dict | None:
    row = conn.execute("SELECT created_at, engine_version, status, seconds, report_json FROM backtest_runs "
                       "ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        return None
    try:
        rep = json.loads(row["report_json"])
    except ValueError:
        return {"started_at": row["created_at"], "status": "unreadable"}
    cov = rep.get("coverage") or {}
    val = rep.get("validation") or {}
    tests = val.get("tests") or {}
    verdicts: dict = {}
    for t in tests.values():
        verdicts[t["verdict"]] = verdicts.get(t["verdict"], 0) + 1
    best = sorted((t for t in tests.values() if t.get("q_value_bh") is not None), key=lambda t: t["q_value_bh"])[:6]
    sig = (rep.get("signal_evaluation") or {}).get("by_signal") or {}
    def s5(name):
        x = (sig.get(name) or {}).get("5") or {}
        return {k: x.get(k) for k in ("n", "win_rate", "mean_net", "median_net", "mean_ci95", "profit_factor")}
    wf = ((rep.get("score_analysis") or {}).get("walk_forward") or {})
    msg = {
        "engine": row["engine_version"], "seconds": row["seconds"],
        "sessions": [cov.get("first_signal_session"), cov.get("last_signal_session"), cov.get("signal_sessions")],
        "events": cov.get("events"), "excluded_split": cov.get("excluded_corporate_action"),
        "extreme_gap_kept": cov.get("extreme_gap_kept"),
        "all_eligible_5d": ((rep.get("signal_evaluation") or {}).get("all_eligible") or {}).get("5", {}).get("mean_net"),
        "candidate_up_5d": s5("candidate_up"), "daily_candidate_5d": s5("daily_candidate"),
        "score_ic_5d": {p: (wf.get(p) or {}).get("5", {}).get("ic_score") for p in ("in_sample", "out_of_sample")},
        "rolling_ic_5d": [f.get("ic_score_5d") for f in (val.get("rolling_walk_forward_score") or {}).get("folds", [])],
        "verdicts": verdicts, "qqq": val.get("benchmark_qqq_available"),
        "best_q": [[t["signal"], t["horizon"], t["mean_session_excess"], t["q_value_bh"], t["verdict"][:12]] for t in best],
    }
    return {"started_at": row["created_at"], "status": row["status"], "message": json.dumps(msg, separators=(",", ":"))}


def build_status(conn, settings: Settings) -> dict:
    now = utcnow()
    workers = {}
    for w in WORKERS:
        last = conn.execute("SELECT started_at,finished_at,status,message FROM worker_runs WHERE worker=? "
                            "ORDER BY id DESC LIMIT 1", (w,)).fetchone()
        workers[w] = {"enabled": kv_get(conn, f"worker.{w}.enabled", "false") == "true",
                      "last_run": dict(last) if last else None}
    # Weekly research jobs (run inside the daily worker): compact, aggregate-only summary (no market data rows),
    # so the read-only Verify workflow can report validation results without an API token.
    workers["backtest"] = {"enabled": workers.get("daily", {}).get("enabled", False), "last_run": research_summary(conn)}
    # Trade classification (v0.14.0): data-access probe + stored buckets. Inside `workers` because the VM's
    # read-only status filter (nsv2-install) only passes version/schema/integrity/counts/workers/last_backup.
    workers["flow"] = {"enabled": workers.get("daily", {}).get("enabled", False), "last_run": _flow_status(conn)}
    # Trade Ideas (aggregate counts only, never symbols: Verify logs of this public repo are public).
    workers["ideas"] = {"enabled": workers.get("daily", {}).get("enabled", False), "last_run": _ideas_status(conn)}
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
    counts = _cached_counts(conn, settings.db_path)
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
        "workers": workers, "counts": counts, "flow": _flow_status(conn),
        "licence": {"alpaca_storage_confirmed": kv_get(conn, "licence.alpaca_storage.confirmed", "false") == "true",
                    "note": kv_get(conn, "licence.alpaca_storage.note"), "at": kv_get(conn, "licence.alpaca_storage.at")}, "last_backup": dict(backup) if backup else None,
    }


_GH_CACHE: dict = {}
GH_CACHE_TTL_S = 15 * 60          # 4 unauthenticated GitHub calls/hour at most (limit is 60/hour/IP)
GH_CACHE_FAIL_TTL_S = 5 * 60
GITHUB_RELEASES = "https://api.github.com/repos/namsattinh/nasdaq-scanner-v2/releases?per_page=15"


def Versions_compare(a: str, b: str) -> int | None:
    try:
        x = [int(p) for p in a.lstrip("v").split("-")[0].split(".")]
        y = [int(p) for p in b.lstrip("v").split("-")[0].split(".")]
    except ValueError:
        return None
    return (x > y) - (x < y)


def _github_latest_android() -> dict | None:
    """Newest `android-vX.Y.Z` release of this public repo. Only this repository's release URL is returned."""
    import time
    now = time.monotonic()
    if _GH_CACHE.get("at") is not None:
        ttl = GH_CACHE_TTL_S if _GH_CACHE.get("value") else GH_CACHE_FAIL_TTL_S
        if now - _GH_CACHE["at"] < ttl:
            return _GH_CACHE.get("value")
    value = None
    try:
        import httpx
        r = httpx.get(GITHUB_RELEASES, timeout=5, headers={"Accept": "application/vnd.github+json",
                                                          "User-Agent": "nasdaq-scanner-v2"})
        if r.status_code == 200:
            for rel in r.json():
                tag = rel.get("tag_name") or ""
                if tag.startswith("android-v") and not rel.get("draft") and not rel.get("prerelease"):
                    value = {"latest_version": tag[len("android-v"):], "released_at": (rel.get("published_at") or "")[:10],
                             "release_url": f"https://github.com/namsattinh/nasdaq-scanner-v2/releases/tag/{tag}"}
                    break
    except Exception:  # noqa: BLE001 - offline / rate limited: bundled metadata is used
        value = None
    _GH_CACHE.update(at=now, value=value)
    return value


def _ideas_status(conn) -> dict:
    """Counts per Trade Ideas group and the validation verdict per decision x horizon. No tickers, and holdings
    are reported as one combined count so the owner's portfolio is not exposed in public CI logs."""
    out: dict = {"evaluated_at": kv_get(conn, "ideas.evaluated_at"), "trigger": kv_get(conn, "ideas.evaluated_trigger"),
                 "version": kv_get(conn, "ideas.version"), "experimental": None, "validated": None, "decisions": None}
    try:
        exp = {"BUY": 0, "BUY WATCH": 0, "holdings_evaluated": 0}
        for state, action, n in conn.execute("SELECT state, action, COUNT(*) FROM idea_states WHERE mode='experimental' "
                                             "GROUP BY state, action"):
            if state == "BUY":
                exp["BUY"] += n
            elif state == "WATCH" and action != "SELL WATCH":
                exp["BUY WATCH"] += n
            else:
                exp["holdings_evaluated"] += n
        out["experimental"] = exp
        out["validated"] = {h: n for h, n in conn.execute("SELECT horizon, COUNT(*) FROM idea_states WHERE mode='validated' "
                                                          "GROUP BY horizon")}
        from .decisions import validation
        out["decisions"] = {k: v["verdict"][:24] for k, v in validation(conn)["by"].items()}
    except Exception:  # noqa: BLE001 - tables missing on older schema / unreadable report
        pass
    return out


def _flow_status(conn) -> dict:
    out = {"probe": None, "buckets": None, "symbols": None, "latest_session": None}
    try:
        p = kv_get(conn, "flow.probe")
        out["probe"] = json.loads(p) if p else None
        r = conn.execute("SELECT COUNT(*), COUNT(DISTINCT symbol), MAX(session_date), COUNT(DISTINCT session_date) "
                         "FROM trade_flow").fetchone()
        out.update(buckets=r[0], symbols=r[1], latest_session=r[2], sessions=r[3])
    except Exception:  # noqa: BLE001 - table missing on older schema
        pass
    return out


def build_market(conn, settings: Settings) -> dict:
    from .market_calendar import ET, MarketCalendar
    from .workers import load_calendar
    now = utcnow()
    try:
        cal = load_calendar(conn)
    except Exception:  # noqa: BLE001 - calendar overrides table missing on very old DBs
        cal = MarketCalendar()
    today = now.astimezone(ET).date()
    s = cal.session(today)
    if s is not None and s.open_utc <= now < s.close_utc:
        state = "open"
    elif s is not None and now < s.open_utc:
        state = "pre_open"
    else:
        state = "closed"
    nxt = s if (s is not None and now < s.open_utc) else cal.session(cal.next_trading_day(today))
    if s is None:
        day_type = "weekend" if today.weekday() >= 5 else "holiday"
    else:
        day_type = "early_close" if s.early_close else "trading"
    daily = conn.execute("SELECT session_date, data_through FROM scan_runs WHERE kind='daily' "
                         "ORDER BY session_date DESC LIMIT 1").fetchone()
    intr = conn.execute("SELECT data_through FROM scan_runs WHERE kind='intraday' "
                        "ORDER BY data_through DESC LIMIT 1").fetchone()
    lag = int((now - parse_iso(intr[0])) / timedelta(minutes=1)) if intr and intr[0] else None
    return {
        "server_time_utc": iso(now), "version": __version__,
        "market": {"state": state, "day_type": day_type, "session_date": today.isoformat() if s else None,
                   "open_utc": iso(s.open_utc) if s else None, "close_utc": iso(s.close_utc) if s else None,
                   "early_close": bool(s.early_close) if s else False,
                   "next_open_utc": iso(nxt.open_utc) if nxt else None, "timezone": "America/New_York"},
        "data": {"feed": settings.feed, "realtime": False, "feed_delay_minutes": settings.feed_delay_minutes,
                 "latest_daily_session": daily[0] if daily else None,
                 "latest_daily_data_through": daily[1] if daily else None,
                 "latest_intraday_data_through": intr[0] if intr else None,
                 "intraday_lag_minutes": lag},
        "display_tz": settings.display_tz,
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


def _startup_flow_probe(settings) -> None:
    """One-shot (per 20 h) feasibility probe of historical SIP trades/quotes access, run in a background thread
    after a (re)start so the read-only Verify workflow can report it. A few requests; never blocks the API."""
    import threading

    def go():
        try:
            from .alpaca import AlpacaClient
            from .db import connect, kv_get, parse_iso
            from .workers import licence_confirmed, load_calendar
            from . import flow
            conn = connect(settings.db_path)
            try:
                last = kv_get(conn, "flow.probe")
                if last and (utcnow() - parse_iso(json.loads(last)["at"])) < timedelta(hours=20):
                    return
                if not (settings.alpaca_key_id and settings.alpaca_secret_key) or not licence_confirmed(conn):
                    return
                client = AlpacaClient(settings.alpaca_key_id, settings.alpaca_secret_key, settings.alpaca_data_url,
                                      settings.alpaca_trading_url, feed=settings.feed, min_interval_s=1.0)
                flow.probe(conn, client, load_calendar(conn))
            finally:
                conn.close()
        except Exception as e:  # noqa: BLE001 - diagnostics only
            import logging
            logging.getLogger(__name__).warning("flow probe failed: %s", type(e).__name__)
    threading.Thread(target=go, name="flow-probe", daemon=True).start()


def app_factory() -> FastAPI:  # uvicorn --factory scanner.api:app_factory
    settings = get_settings()
    app = create_app(settings)
    if settings.flow_enabled:
        _startup_flow_probe(settings)
    return app
