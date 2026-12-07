import dataclasses
import hashlib

import pytest
from fastapi.testclient import TestClient

from scanner.api import create_app
from scanner.db import iso, utcnow
from tests.conftest import seed_symbols

TOKEN = "test-token-not-a-secret"
H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(settings, conn):
    s = dataclasses.replace(settings, api_token_sha256=hashlib.sha256(TOKEN.encode()).hexdigest())
    seed_symbols(conn, ["AAA", "BBB"])
    return TestClient(create_app(s))


def test_health_minimal_and_public(client):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_docs_disabled(client):
    for p in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(p).status_code == 404


@pytest.mark.parametrize("path", ["/api/status", "/api/candidates", "/api/intraday", "/api/alerts",
                                  "/api/watchlist", "/api/symbols/AAA/bars", "/api/market", "/api/ranking",
                                  "/api/symbols?q=AA", "/api/evaluation"])
def test_auth_required(client, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get(path, headers=H).status_code == 200


def test_fail_closed_without_token_config(settings, conn):
    c = TestClient(create_app(settings))
    assert c.get("/api/status", headers=H).status_code == 503


def test_status_labels_delayed_feed(client):
    st = client.get("/api/status", headers=H).json()
    assert st["feed"] == "sip" and st["realtime"] is False and st["feed_delay_minutes"] == 20
    assert all(not w["enabled"] for w in st["workers"].values())


def test_status_ideas_summary_has_counts_not_symbols(client, conn):
    conn.execute("INSERT INTO idea_states(mode,horizon,symbol,state,action,first_detected,last_evaluated,last_updated,row_json) "
                 "VALUES('experimental','*','SECRETHOLD','SELL','REDUCE','t','t','t','{}'),"
                 "('experimental','*','PUBBUY','BUY',NULL,'t','t','t','{}'),"
                 "('experimental','*','PUBWATCH','WATCH','BUY WATCH','t','t','t','{}')")
    r = client.get("/api/status", headers=H)
    ideas = r.json()["workers"]["ideas"]["last_run"]
    assert ideas["experimental"] == {"BUY": 1, "BUY WATCH": 1, "holdings_evaluated": 1}
    assert "SECRETHOLD" not in r.text and "PUBBUY" not in r.text


def test_watchlist_crud(client):
    assert client.post("/api/watchlist", json={"symbol": "aaa", "note": "n"}, headers=H).status_code == 200
    assert [w["symbol"] for w in client.get("/api/watchlist", headers=H).json()["watchlist"]] == ["AAA"]
    assert client.post("/api/watchlist", json={"symbol": "BAD!"}, headers=H).status_code == 422
    client.delete("/api/watchlist/AAA", headers=H)
    assert client.get("/api/watchlist", headers=H).json()["watchlist"] == []


def test_alert_suppress_filters_not_deletes(client, conn):
    conn.execute("INSERT INTO alerts(created_at,symbol,kind,session_date,bar_ts,feed,details_json,dedupe_key) "
                 "VALUES(?,?,?,?,?,?,?,?)", (iso(utcnow()), "AAA", "intraday_volume", "2025-11-26", "t", "sip", "{}", "k"))
    aid = client.get("/api/alerts", headers=H).json()["alerts"][0]["id"]
    assert client.post(f"/api/alerts/{aid}/suppress", json={"suppressed": True}, headers=H).status_code == 200
    assert client.get("/api/alerts", headers=H).json()["alerts"] == []
    assert len(client.get("/api/alerts?include_suppressed=true", headers=H).json()["alerts"]) == 1
    assert conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0] == 1
    assert client.post("/api/alerts/999/suppress", json={}, headers=H).status_code == 404


def test_invalid_symbol_rejected(client):
    assert client.get("/api/symbols/a;drop/bars", headers=H).status_code == 422


def test_security_headers_and_index(client):
    r = client.get("/")
    assert r.status_code == 200 and "NASDAQ Scanner" in r.text and "Intelligent Market Analysis" in r.text
    assert "default-src 'self'" in r.headers["content-security-policy"]


def test_websocket_auth(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_text('{"token": "wrong"}')
        with pytest.raises(Exception):
            ws.receive_json()
    with client.websocket_connect("/ws") as ws:
        ws.send_text('{"token": "%s"}' % TOKEN)
        msg = ws.receive_json()
        assert msg["type"] == "snapshot" and msg["status"]["realtime"] is False


def test_concurrent_requests_no_cross_thread_sqlite_errors(settings, conn):
    """Regression: FastAPI may run a request's DB dependency and endpoint on different pool threads.
    Before the fix this produced intermittent 500s (sqlite3 'objects created in a thread...')."""
    import socket
    import threading
    import time

    import httpx
    import uvicorn
    from scanner.synthetic import seed
    from datetime import date
    seed(conn, settings, session=date(2025, 11, 26))
    s = dataclasses.replace(settings, api_token_sha256=hashlib.sha256(TOKEN.encode()).hexdigest())
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
    srv = uvicorn.Server(uvicorn.Config(create_app(s), host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    bad = []

    def worker():
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=30) as c:
            for _ in range(25):
                for p in ("/api/status", "/api/candidates", "/api/alerts", "/healthz"):
                    r = c.get(p, headers=H)
                    if r.status_code != 200:
                        bad.append((p, r.status_code))
    ts = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    srv.should_exit = True
    assert bad == []


def test_dashboard_ui_controls_present():
    """Sorting/CSV/theme controls: every Export CSV button points at a table that exists."""
    import re
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "scanner" / "static" / "index.html").read_text()
    js = (Path(__file__).resolve().parents[1] / "scanner" / "static" / "app.js").read_text()
    targets = re.findall(r'data-csv="([^"]+)"', html)
    assert set(targets) == {"cand-table", "intra-table", "al-table", "wl-table", "sym-table", "ev-table", "bt-table"}
    assert all(f'id="{t}"' in html for t in targets)
    assert 'id="theme"' in html and "localStorage" in js and "exportCsv" in js
    assert "formula injection" in js            # CSV cells starting with = + @ are neutralised


def test_evaluation_endpoint(client, conn):
    import json as _json
    assert client.get("/api/evaluation").status_code == 401
    assert client.get("/api/evaluation", headers=H).json()["report"] is None
    from scanner.db import kv_set
    kv_set(conn, "evaluation.latest", _json.dumps({"candidates": {}, "limitations": ["x"]}))
    assert client.get("/api/evaluation", headers=H).json()["report"]["limitations"] == ["x"]


def test_buy_sell_pressure_is_labelled_as_estimate():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "scanner" / "static"
    js, html = (root / "app.js").read_text(), (root / "index.html").read_text()
    assert "Buy/sell pressure (est.)" in js and "NOT actual trade-side" in html


def test_market_endpoint_is_light_and_labelled_delayed(client):
    m = client.get("/api/market", headers=H).json()
    assert m["data"]["realtime"] is False and m["data"]["feed"] == "sip"
    assert m["market"]["state"] in ("open", "pre_open", "closed") and m["market"]["next_open_utc"]


def test_symbol_search(client):
    r = client.get("/api/symbols", params={"q": "aa"}, headers=H).json()["results"]
    assert r and r[0]["symbol"] == "AAA"
    assert client.get("/api/symbols", params={"q": "%_"}, headers=H).status_code == 200   # wildcards stripped
    assert client.get("/api/symbols", headers=H).status_code == 422


def test_ranking_orders_by_score_with_explanation(settings, conn):
    from datetime import date, datetime, timezone
    from scanner.collector import Collector
    from scanner.market_calendar import MarketCalendar
    from scanner.scan import run_daily_scan
    from tests.conftest import FakeAlpaca, synth_daily
    cal = MarketCalendar()
    d = date(2025, 11, 26)
    seed_symbols(conn, ["HOT", "WARM", "FLAT"])
    store = {("HOT", "1Day"): synth_daily(cal, "HOT", d, 30, last_vol=1_000_000, last_close=11.0),
             ("WARM", "1Day"): synth_daily(cal, "WARM", d, 30, last_vol=400_000, last_close=10.3),
             ("FLAT", "1Day"): synth_daily(cal, "FLAT", d, 30)}
    now = datetime(2025, 11, 26, 22, 0, tzinfo=timezone.utc)
    Collector(conn, FakeAlpaca(store), cal, settings).collect("1Day", list(dict.fromkeys(["HOT", "WARM", "FLAT"])), now)
    run_daily_scan(conn, cal, settings, now)
    s = dataclasses.replace(settings, api_token_sha256=hashlib.sha256(TOKEN.encode()).hexdigest())
    c = TestClient(create_app(s))
    out = c.get("/api/ranking", headers=H).json()
    syms = [r["symbol"] for r in out["rows"]]
    assert syms[0] == "HOT" and "not a probability" in out["note"]
    top = out["rows"][0]["metrics"]
    assert top["score"]["score"] > 0 and "rvol" in top["score"]["components"] and "signals" in top
    assert out["rows"][0]["score_rank"] == 1
    assert c.get("/api/ranking", params={"limit": 1, "offset": 1}, headers=H).json()["rows"][0]["symbol"] == syms[1]


def test_conditional_get_etag_304(client):
    r1 = client.get("/api/watchlist", headers=H)
    tag = r1.headers["etag"]
    assert r1.status_code == 200 and tag.startswith('"') and r1.headers["cache-control"] == "private, no-cache"
    r2 = client.get("/api/watchlist", headers={**H, "If-None-Match": tag})
    assert r2.status_code == 304 and r2.content == b"" and r2.headers["etag"] == tag
    client.post("/api/watchlist", json={"symbol": "AAA", "note": ""}, headers=H)
    r3 = client.get("/api/watchlist", headers={**H, "If-None-Match": tag})
    assert r3.status_code == 200 and r3.headers["etag"] != tag            # data changed -> new body
    assert client.get("/api/watchlist", headers={"If-None-Match": tag}).status_code == 401   # auth still first
    assert client.get("/healthz").headers["cache-control"] == "no-store"


def test_market_day_type(client):
    m = client.get("/api/market", headers=H).json()["market"]
    assert m["day_type"] in ("trading", "early_close", "weekend", "holiday")


def test_app_latest_release_metadata(client):
    import json as _json
    import re as _re
    from pathlib import Path
    assert client.get("/api/app/latest").status_code == 401
    a = client.get("/api/app/latest", headers=H).json()["android"]
    v = _re.compile(r"^\d+\.\d+\.\d+$")
    assert v.match(a["latest_version"]) and v.match(a["min_supported_version"])
    assert a["release_url"] == ("https://github.com/namsattinh/nasdaq-scanner-v2/releases/tag/android-v"
                                + a["latest_version"])
    # The metadata never carries tokens or credentials.
    raw = (Path("scanner/app_release.json")).read_text().lower()
    assert "token\"" not in raw and "password" not in raw and "secret" not in raw
    _json.loads(raw)


def test_ranking_missing_score_is_not_zero_and_legacy_rows_flagged(client, conn):
    """Rows from an old scan without a score are ordered by RVOL and flagged; a real 0.0 score ranks above None."""
    import json as _json
    conn.execute("INSERT INTO scan_runs(run_id,kind,session_date,started_at,finished_at,status,feed,realtime,data_through,stats_json) "
                 "VALUES('daily-2025-11-26','daily','2025-11-26','t','t','ok','sip',0,'t','{}')")
    for sym, rvol, metrics in (("AAA", 2.0, {}), ("BBB", 5.0, {}),
                               ("CCC", 1.0, {"score": {"score": 0.0, "components": {}, "coverage": 1.0}})):
        conn.execute("INSERT INTO scan_results(run_id,symbol,rank,is_candidate,eligible,price,volume,rvol,change_pct,avg20_volume,metrics_json) "
                     "VALUES('daily-2025-11-26',?,NULL,0,1,10,1000,?,0.01,200000,?)", (sym, rvol, _json.dumps(metrics)))
    out = client.get("/api/ranking", headers=H).json()
    assert [r["symbol"] for r in out["rows"]] == ["CCC", "BBB", "AAA"]
    assert out["rows"][0]["score_rank"] == 1 and out["rows"][1]["score_rank"] is None and out["scored"] == 1
    conn.execute("DELETE FROM scan_results WHERE symbol='CCC'")
    out = client.get("/api/ranking", headers=H).json()
    assert out["scored"] == 0 and "NO SCORES" in out["note"] and out["rows"][0]["symbol"] == "BBB"


def test_setups_endpoints(settings, conn):
    from datetime import date, datetime, timezone
    from scanner.collector import Collector
    from scanner.market_calendar import MarketCalendar
    from scanner.scan import run_daily_scan
    from tests.conftest import FakeAlpaca, synth_daily
    cal = MarketCalendar()
    d = date(2025, 11, 26)
    seed_symbols(conn, ["HOT", "FLAT"])
    store = {("HOT", "1Day"): synth_daily(cal, "HOT", d, 30, last_vol=1_000_000, last_close=11.0),
             ("FLAT", "1Day"): synth_daily(cal, "FLAT", d, 30)}
    now = datetime(2025, 11, 26, 22, 0, tzinfo=timezone.utc)
    Collector(conn, FakeAlpaca(store), cal, settings).collect("1Day", ["HOT", "FLAT"], now)
    run_daily_scan(conn, cal, settings, now)
    s = dataclasses.replace(settings, api_token_sha256=hashlib.sha256(TOKEN.encode()).hexdigest())
    c = TestClient(create_app(s))
    out = c.get("/api/setups", headers=H).json()
    assert out["session_date"] == "2025-11-26" and "EXPERIMENTAL" in out["note"]
    assert all("supporting" in r["detail"]["state"] for r in out["rows"])
    one = c.get("/api/symbols/HOT/setup", headers=H).json()
    assert one["symbol"] == "HOT" and one["latest"]["session_date"] == "2025-11-26"
    assert c.get("/api/setups", params={"state": "bad;"}, headers=H).status_code == 422


def test_app_latest_prefers_newer_github_release(client, monkeypatch):
    import scanner.api as api_mod
    monkeypatch.setattr(api_mod, "_github_latest_android", lambda: {
        "latest_version": "9.9.9", "released_at": "2026-12-01",
        "release_url": "https://github.com/namsattinh/nasdaq-scanner-v2/releases/tag/android-v9.9.9"})
    j = client.get("/api/app/latest", headers=H).json()
    assert j["source"] == "github" and j["android"]["latest_version"] == "9.9.9"
    assert j["android"]["signing_cert_sha256_prefix"]                       # bundled fields kept
    monkeypatch.setattr(api_mod, "_github_latest_android", lambda: None)
    assert client.get("/api/app/latest", headers=H).json()["source"] == "bundled"


import scanner.api as _api_mod  # noqa: E402
_REAL_GITHUB_FETCH = _api_mod._github_latest_android   # captured before the autouse offline stub replaces it


def test_github_release_cache_expires_within_minutes(monkeypatch):
    """A new APK must show up in the app's update check within minutes, not hours (was 6 h)."""
    import time
    import httpx
    calls = []

    class R:
        status_code = 200

        def json(self):
            return [{"tag_name": f"android-v0.0.{len(calls)}", "published_at": "2026-12-06T00:00:00Z"}]

    monkeypatch.setattr(httpx, "get", lambda *a, **k: calls.append(1) or R())
    clock = [1000.0]
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(_api_mod, "_GH_CACHE", {})
    assert _REAL_GITHUB_FETCH()["latest_version"] == "0.0.1"
    clock[0] += 60
    assert _REAL_GITHUB_FETCH()["latest_version"] == "0.0.1" and len(calls) == 1     # cached
    clock[0] += _api_mod.GH_CACHE_TTL_S
    assert _REAL_GITHUB_FETCH()["latest_version"] == "0.0.2"                          # refreshed
    assert _api_mod.GH_CACHE_TTL_S <= 30 * 60


def test_dashboard_also_served_at_nasdaq_without_trailing_slash(client):
    root = client.get("/")
    r = client.get("/nasdaq")
    assert r.status_code == 200 and r.text == root.text and "/static/app.js" in r.text
    assert r.headers.get("x-frame-options") == "DENY"                    # same security headers
    s = client.get("/nasdaq/", follow_redirects=False)
    assert s.status_code == 308 and s.headers["location"] == "/nasdaq"
    assert client.get("/nasdaq/api/status").status_code == 404           # nothing else under the prefix
