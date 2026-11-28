"""Dynamic Trade Ideas state machine (ideas_state.py): transitions, exclusivity, hysteresis, ownership, history,
alerts, persistence. Synthetic data only; no market data."""
import dataclasses
import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from scanner import db, ideas_state, portfolio
from scanner.api import create_app
from scanner.db import iso
from tests.conftest import seed_symbols

TOKEN = "test-token-not-a-secret"
H = {"Authorization": f"Bearer {TOKEN}"}
D0 = datetime.now(timezone.utc).replace(hour=21, minute=0, second=0, microsecond=0) - timedelta(days=6)
GOOD = {"bullish": 70, "bearish": 20, "risk": 10, "strength": 60, "coverage": 1.0}
WEAK = {"bullish": 46, "bearish": 30, "risk": 20, "strength": 40, "coverage": 1.0}      # keeps BUY, not entry
FADED = {"bullish": 41, "bearish": 30, "risk": 20, "strength": 30, "coverage": 1.0}     # WATCH only
BAD = {"bullish": 20, "bearish": 70, "risk": 30, "strength": 50, "coverage": 1.0}
SIG = {"avg20_dollar_volume": 2e7, "relative_trade_count": 1.2, "trade_count_accel": 1.0, "trend_vs_sma20": 0.02}


def put(conn, day: int, sym: str, state: str | None, scores: dict, flags=None, feats=None, inv=None):
    """Research row for session D0+day (both tables, one feature version)."""
    t = D0 + timedelta(days=day)
    sd = t.date().isoformat()
    det = {"state": {"state": state, "supporting": ["s"], "contradicting": [], "risks": [], "invalidation": "x",
                     "invalidation_level": inv, "unavailable_data": []}, "scores": scores, "flags": flags or {}}
    conn.execute("INSERT OR REPLACE INTO signal_states(session_date,symbol,setup_version,state,since,age,bullish,"
                 "bearish,risk,strength,computed_at,detail_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                 (sd, sym, "x1", state, sd, 1, scores.get("bullish"), scores.get("bearish"), scores.get("risk"),
                  scores.get("strength"), iso(t), json.dumps(det)))
    conn.execute("INSERT OR REPLACE INTO daily_features(session_date,symbol,feature_version,score_version,computed_at,"
                 "data_through,coverage,candidate,features_json) VALUES(?,?,?,?,?,?,?,?,?)",
                 (sd, sym, "2", "1", iso(t), iso(t), 1.0, 0, json.dumps({"price": 50.0, "change_pct": 0.01} | (feats or SIG))))


def ev(conn, day: int, hours: int = 2):
    return ideas_state.evaluate(conn, D0 + timedelta(days=day, hours=hours))


def state(conn, sym, mode="experimental", h="*"):
    r = conn.execute("SELECT state, action FROM idea_states WHERE mode=? AND horizon=? AND symbol=?", (mode, h, sym)).fetchone()
    return (r[0], r[1]) if r else (None, None)


def buy(conn, sym, day, qty=1.0, side="BUY"):
    portfolio.add_transaction(conn, {"trade_date": (D0 + timedelta(days=day)).date().isoformat(), "symbol": sym,
                                     "side": side, "quantity": qty, "price": 40.0})


@pytest.fixture
def c(conn):
    seed_symbols(conn, ["AAA", "BBB", "CCC", "MAN"])
    return conn


def test_watch_to_buy_leaves_watch_and_alerts(c):
    put(c, 0, "AAA", "SETUP FORMING", FADED)
    ev(c, 0)
    assert state(c, "AAA") == ("WATCH", "BUY WATCH")
    put(c, 1, "AAA", "BULLISH SETUP", GOOD)
    out = ev(c, 1)
    assert state(c, "AAA") == ("BUY", None)
    rows = c.execute("SELECT state FROM idea_states WHERE symbol='AAA' AND mode='experimental'").fetchall()
    assert [r[0] for r in rows] == ["BUY"]                                  # exclusive: not also WATCH
    assert out["counts"] == {"BUY": 1}
    a = c.execute("SELECT details_json FROM alerts WHERE kind='idea'").fetchall()
    assert [json.loads(x[0])["transition"] for x in a] == ["watch_to_buy"]
    t = ideas_state.history(c, "AAA")
    assert [(x["prev_state"], x["new_state"]) for x in t if x["mode"] == "experimental"] == [("WATCH", "BUY"), ("NONE", "WATCH")]


def test_trade_count_alone_is_not_buy(c):
    put(c, 0, "AAA", "EARLY WATCH", {"bullish": 30, "bearish": 20, "risk": 10, "coverage": 1.0},
        feats=SIG | {"relative_trade_count": 5.0})
    ev(c, 0)
    assert state(c, "AAA")[0] is None                                      # bullish < 40: not even WATCH


def test_buy_to_watch_needs_two_confirmations_but_invalidation_is_immediate(c):
    put(c, 0, "AAA", "BULLISH SETUP", GOOD); ev(c, 0)
    put(c, 1, "AAA", "SETUP FORMING", WEAK); ev(c, 1)
    assert state(c, "AAA")[0] == "BUY"                                      # above the exit threshold (hysteresis)
    put(c, 2, "AAA", "SETUP FORMING", FADED); ev(c, 2)
    assert state(c, "AAA")[0] == "BUY"                                      # 1/2 confirmations
    ev(c, 2, hours=5)                                                        # same data again: still 1/2
    assert state(c, "AAA")[0] == "BUY"
    put(c, 3, "AAA", "SETUP FORMING", FADED); ev(c, 3)
    assert state(c, "AAA")[0] == "WATCH"                                    # 2/2: BUY -> WATCH
    put(c, 3, "BBB", "BULLISH SETUP", GOOD); ev(c, 3, hours=4)
    put(c, 4, "BBB", "FAILED SETUP", BAD); put(c, 4, "AAA", "SETUP FORMING", FADED); ev(c, 4)
    assert state(c, "BBB")[0] is None                                       # invalidated at once
    assert c.execute("SELECT new_state FROM idea_transitions WHERE symbol='BBB' ORDER BY id DESC LIMIT 1").fetchone()[0] == "INVALIDATED"


def test_no_flicker_on_small_moves(c):
    put(c, 0, "AAA", "BULLISH SETUP", GOOD); ev(c, 0)
    for d, sc in enumerate([WEAK, GOOD, WEAK, GOOD, WEAK], start=1):
        put(c, d, "AAA", "BULLISH SETUP", sc); ev(c, d)
        assert state(c, "AAA")[0] == "BUY"
    n = c.execute("SELECT COUNT(*) FROM idea_transitions WHERE symbol='AAA' AND mode='experimental'").fetchone()[0]
    assert n == 1                                                            # only the initial NONE -> BUY


def test_buy_then_purchase_becomes_hold_only_with_evidence(c):
    put(c, 0, "AAA", "BULLISH SETUP", GOOD); ev(c, 0)
    buy(c, "AAA", 0); ev(c, 0, hours=3)
    assert state(c, "AAA")[0] == "HOLD"
    put(c, 0, "BBB", "BULLISH SETUP", GOOD); ev(c, 0, hours=4)
    put(c, 1, "BBB", "EARLY WATCH", {"bullish": 35, "bearish": 30, "risk": 20, "coverage": 1.0})
    buy(c, "BBB", 1); ev(c, 1)
    assert state(c, "BBB")[0] is None                                       # bought, but no HOLD evidence
    assert "BBB" in portfolio.positions(c)["held_symbols"]                  # still in Portfolio


def test_hold_to_sell_immediately_and_sell_to_hold_only_with_evidence(c):
    put(c, 0, "AAA", "TREND CONTINUATION", GOOD); buy(c, "AAA", 0); ev(c, 0)
    assert state(c, "AAA")[0] == "HOLD"
    put(c, 1, "AAA", "EXIT WATCH", {"bullish": 40, "bearish": 60, "risk": 30, "coverage": 1.0}); ev(c, 1)
    assert state(c, "AAA") == ("SELL", "REDUCE")                            # no waiting window for risk
    put(c, 2, "AAA", "EARLY WATCH", {"bullish": 44, "bearish": 30, "risk": 20, "coverage": 1.0}, feats=SIG | {"trend_vs_sma20": -0.01})
    ev(c, 2)
    assert state(c, "AAA") == ("WATCH", "SELL WATCH")                 # SELL expired: risk signs remain
    put(c, 3, "AAA", "TREND CONTINUATION", GOOD); ev(c, 3)
    assert state(c, "AAA")[0] == "HOLD"
    put(c, 0, "BBB", "TREND CONTINUATION", GOOD); buy(c, "BBB", 0); ev(c, 3, hours=3)
    put(c, 4, "BBB", "FAILED SETUP", BAD); ev(c, 4); assert state(c, "BBB") == ("SELL", "SELL ALL")
    put(c, 5, "BBB", "TREND CONTINUATION", GOOD); ev(c, 5); assert state(c, "BBB")[0] == "HOLD"
    kinds = [json.loads(x[0])["transition"] for x in c.execute("SELECT details_json FROM alerts WHERE symbol='BBB'")]
    assert "hold_to_sell" in kinds and "sell_to_hold" in kinds


def test_full_and_partial_sale(c):
    put(c, 0, "AAA", "TREND CONTINUATION", GOOD); buy(c, "AAA", 0, qty=2); ev(c, 0)
    buy(c, "AAA", 1, qty=0.5, side="SELL"); ev(c, 1)
    assert state(c, "AAA")[0] == "HOLD"                                     # partial: remaining shares evaluated
    buy(c, "AAA", 1, qty=1.5, side="SELL"); ev(c, 1, hours=4)
    assert state(c, "AAA")[0] == "BUY" or state(c, "AAA")[0] is None or state(c, "AAA")[0] == "WATCH"
    assert state(c, "AAA")[0] not in ("SELL", "HOLD")                       # never SELL/HOLD once sold out
    t = [x["new_state"] for x in ideas_state.history(c, "AAA") if x["mode"] == "experimental"]
    assert "POSITION CLOSED" in t
    assert c.execute("SELECT COUNT(*) FROM portfolio_transactions WHERE symbol='AAA'").fetchone()[0] == 3


def test_full_sale_without_new_signal_is_position_closed(c):
    put(c, 0, "AAA", "TREND CONTINUATION", {"bullish": 55, "bearish": 20, "risk": 50, "coverage": 1.0})
    buy(c, "AAA", 0); ev(c, 0)
    assert state(c, "AAA")[0] == "HOLD"
    buy(c, "AAA", 0, side="SELL"); ev(c, 0, hours=4)
    assert state(c, "AAA")[0] == "WATCH"                                    # may re-enter as WATCH, never HOLD/SELL
    h = [(x["prev_state"], x["new_state"]) for x in ideas_state.history(c, "AAA") if x["mode"] == "experimental"]
    assert h[:2] == [("NONE", "WATCH"), ("HOLD", "POSITION CLOSED")]
    kinds = [json.loads(x[0])["transition"] for x in c.execute("SELECT details_json FROM alerts WHERE symbol='AAA'")]
    assert "position_closed" in kinds


def test_stale_data_expires_and_manual_watch_is_kept(c):
    c.execute("INSERT INTO watchlist(symbol,note,added_at) VALUES('MAN','',?)", (iso(D0),))
    put(c, 0, "AAA", "BULLISH SETUP", GOOD); put(c, 0, "MAN", None, {"bullish": 10, "coverage": 1.0})
    ev(c, 0)
    assert state(c, "AAA")[0] == "BUY" and state(c, "MAN")[0] == "WATCH"
    ev(c, 0 + ideas_state.STALE_DATA_DAYS + 1)
    assert state(c, "AAA")[0] is None                                       # expired
    r = c.execute("SELECT row_json FROM idea_states WHERE symbol='MAN' AND mode='experimental'").fetchone()
    assert r and json.loads(r[0])["data_stale"] is True                     # manual WATCH kept, flagged stale
    assert c.execute("SELECT COUNT(*) FROM watchlist WHERE symbol='MAN'").fetchone()[0] == 1


def test_manual_watch_goes_to_buy_and_back(c):
    c.execute("INSERT INTO watchlist(symbol,note,added_at) VALUES('MAN','',?)", (iso(D0),))
    put(c, 0, "MAN", None, {"bullish": 10, "coverage": 1.0}); ev(c, 0)
    assert state(c, "MAN")[0] == "WATCH"
    put(c, 1, "MAN", "BULLISH SETUP", GOOD); ev(c, 1)
    assert state(c, "MAN")[0] == "BUY"                                      # left WATCH
    assert c.execute("SELECT COUNT(*) FROM watchlist WHERE symbol='MAN'").fetchone()[0] == 1   # preference kept
    put(c, 2, "MAN", "FAILED SETUP", BAD); ev(c, 2)
    assert state(c, "MAN")[0] == "WATCH"                                    # back to manual WATCH


def test_intraday_price_below_invalidation(c):
    put(c, 0, "AAA", "TREND CONTINUATION", GOOD, inv=45.0); buy(c, "AAA", 0); ev(c, 0)
    assert state(c, "AAA")[0] == "HOLD"
    ts = iso(D0 + timedelta(days=1, hours=-6))
    c.execute("INSERT INTO bars(symbol,timeframe,ts,session_date,open,high,low,close,volume,feed,ingested_at) "
              "VALUES('AAA','5Min',?,?,44,44,44,44,1000,'synthetic',?)", (ts, ts[:10], ts))
    ev(c, 1, hours=-5)
    assert state(c, "AAA") == ("SELL", "SELL ALL")


def test_validated_and_experimental_are_separate(c):
    put(c, 0, "AAA", "BULLISH SETUP", GOOD); ev(c, 0)
    assert state(c, "AAA")[0] == "BUY" and state(c, "AAA", "validated", "5")[0] is None
    rep = {"validation": {"tests": {"decision:buy|5": {"verdict": "CONSISTENT OUT-OF-SAMPLE (statistical, not a guarantee)",
                                                       "mean_session_excess": 0.01, "events": 500, "oos_sessions": 40}}},
           "signal_evaluation": {"by_signal": {"decision:buy": {"5": {"n": 500, "mean_net": 0.02, "win_rate": 0.55}}}}}
    c.execute("INSERT INTO backtest_runs(created_at,engine_version,config_key,config_json,status,seconds,report_json) "
              "VALUES(?,?,?,?,?,?,?)", (iso(D0), "6", "k", "{}", "ok", 1.0, json.dumps(rep)))
    ev(c, 0, hours=3)
    assert state(c, "AAA", "validated", "5")[0] == "BUY" and state(c, "AAA", "validated", "3")[0] is None
    alerts = c.execute("SELECT COUNT(*) FROM alerts WHERE kind='idea'").fetchone()[0]
    assert alerts == 1                                                      # one alert per event, not one per mode


def test_repeated_evaluations_do_not_duplicate_alerts_or_transitions(c):
    put(c, 0, "AAA", "BULLISH SETUP", GOOD)
    for h in range(2, 8):
        ev(c, 0, hours=h)
    assert c.execute("SELECT COUNT(*) FROM idea_transitions WHERE mode='experimental'").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM alerts WHERE kind='idea'").fetchone()[0] == 1


def test_exclusive_state_is_enforced_by_the_schema(c):
    put(c, 0, "AAA", "BULLISH SETUP", GOOD); ev(c, 0)
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO idea_states(mode,horizon,symbol,state,first_detected,last_evaluated,last_updated,row_json) "
                  "VALUES('experimental','*','AAA','WATCH','x','x','x','{}')")


def test_state_survives_restart_and_concurrent_evaluations(c, settings):
    put(c, 0, "AAA", "BULLISH SETUP", GOOD); ev(c, 0)
    c2 = db.connect(settings.db_path)
    ideas_state.evaluate(c2, D0 + timedelta(hours=3))
    ideas_state.evaluate(c, D0 + timedelta(hours=4))
    c2.close()
    c3 = db.connect(settings.db_path)                                        # "restart"
    assert c3.execute("SELECT COUNT(*) FROM idea_states WHERE symbol='AAA' AND mode='experimental'").fetchone()[0] == 1
    assert c3.execute("SELECT COUNT(*) FROM idea_transitions WHERE symbol='AAA' AND mode='experimental'").fetchone()[0] == 1
    c3.close()


def test_strength_change_alert_once(c):
    put(c, 0, "AAA", "BULLISH SETUP", {"bullish": 55, "bearish": 20, "risk": 10, "coverage": 1.0}); ev(c, 0)
    put(c, 1, "AAA", "BULLISH SETUP", {"bullish": 80, "bearish": 20, "risk": 10, "coverage": 1.0}); ev(c, 1); ev(c, 1, hours=4)
    kinds = [json.loads(x[0])["transition"] for x in c.execute("SELECT details_json FROM alerts WHERE kind='idea'")]
    assert kinds.count("strength_change") == 1


def test_csv_import_reevaluates_and_rollback(settings, c):
    put(c, 5, "AAA", "TREND CONTINUATION", GOOD)
    ideas_state.evaluate(c, datetime.now(timezone.utc))
    s = dataclasses.replace(settings, api_token_sha256=hashlib.sha256(TOKEN.encode()).hexdigest())
    api = TestClient(create_app(s))
    csv = ("Trade ID,Trade date,Instrument code,Market code,Quantity,Price,Transaction type,Currency,Transaction fee\n"
           f"t1,{(D0).date()} 14:30:00.000000 (UTC),AAA,NASDAQ,1,40,BUY,usd,0.76\n")
    pre = api.post("/api/portfolio/import", headers=H, json={"csv": csv}).json()
    assert pre["dry_run"] and pre["new_in_file"] == 1
    j = api.post("/api/portfolio/import", headers=H, json={"csv": csv, "dry_run": False}).json()
    assert j["added"] == 1 and j["ideas"]["counts"].get("HOLD") == 1         # ownership + state updated at once
    again = api.post("/api/portfolio/import", headers=H, json={"csv": csv, "dry_run": False}).json()
    assert again["added"] == 0 and again["duplicates_skipped"] == 1
    imps = api.get("/api/portfolio/imports", headers=H).json()["imports"]
    assert len(imps) == 2 and imps[-1]["rows_added"] == 1
    rb = api.post(f"/api/portfolio/imports/{imps[-1]['id']}/rollback", headers=H).json()
    assert rb["removed"] == 1 and rb["ideas"]["counts"].get("HOLD") is None
    v = api.get("/api/ideas/version", headers=H).json()
    assert v["version"] >= 2
    hist = api.get("/api/symbols/AAA/history", headers=H).json()["transitions"]
    assert {h["new_state"] for h in hist} >= {"HOLD"}


def _flow_rows(c, sym, day, buy, sell, base_days=12):
    """Synthetic aggressor counts: `base_days` prior sessions of 10/10, then (buy, sell) on session D0+day."""
    from scanner import flow
    for i in range(base_days, 0, -1):
        d = (D0 + timedelta(days=day - i - 30)).date().isoformat()
        c.execute("INSERT INTO trade_flow VALUES(?,?,0,?,?,20,10,10,0,10,10,0,20,0,0,0,0)", (sym, d, d + "T14:30:00Z", flow.METHOD_VERSION))
    d = (D0 + timedelta(days=day)).date().isoformat()
    c.execute("INSERT INTO trade_flow VALUES(?,?,0,?,?,?,?,?,0,?,?,0,?,0,0,0,0)",
              (sym, d, d + "T14:30:00Z", flow.METHOD_VERSION, buy + sell, buy, sell, buy, sell, buy + sell))


def test_flow_vetoes_buy_and_ranks_by_brtc(c):
    put(c, 0, "AAA", "BULLISH SETUP", GOOD); _flow_rows(c, "AAA", 0, 180, 20)       # buyers dominate: BRTC 18x
    put(c, 0, "BBB", "BULLISH SETUP", GOOD); _flow_rows(c, "BBB", 0, 20, 180)       # sellers dominate: no BUY
    put(c, 0, "CCC", "BULLISH SETUP", GOOD); _flow_rows(c, "CCC", 0, 40, 10)
    ev(c, 0)
    assert state(c, "BBB")[0] != "BUY"
    from scanner import decisions
    r = decisions.ideas(c, mode="experimental", limit=5)
    assert [x["symbol"] for x in r["buy"]] == ["AAA", "CCC"]
    assert r["buy"][0]["ratio"] == 18.0 and r["buy"][0]["ratio_kind"] == "buy trades (est.)"


def test_seller_anomaly_on_holding_is_sell_and_watch_split(c):
    put(c, 0, "AAA", "TREND CONTINUATION", GOOD, feats=SIG | {"change_pct": -0.02}); buy(c, "AAA", 0)
    _flow_rows(c, "AAA", 0, 20, 160)
    put(c, 0, "BBB", "SETUP FORMING", FADED)
    ev(c, 0)
    assert state(c, "AAA") == ("SELL", "REDUCE")
    from scanner import decisions
    r = decisions.ideas(c, mode="experimental")
    assert r["sell"][0]["ratio"] == 16.0 and r["sell"][0]["ratio_kind"] == "sell trades (est.)"
    assert [x["symbol"] for x in r["buy_watch"]] == ["BBB"] and r["sell_watch"] == []
