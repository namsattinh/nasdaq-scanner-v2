"""Portfolio (average cost, CSV import) and BUY/SELL/HOLD decisions with validation gating. Synthetic data only."""
import dataclasses
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from scanner import decisions, portfolio
from scanner.api import create_app
from scanner.db import iso, utcnow
from tests.conftest import seed_symbols

TOKEN = "test-token-not-a-secret"
H = {"Authorization": f"Bearer {TOKEN}"}

CSV = """Order ID,Trade date,Instrument code,Market code,Quantity,Price,Transaction type,Exchange rate,Exchange fee,Transaction fee,Currency
A1,2026-01-05,AAA,NASDAQ,10,20.00,BUY,1.70,1.00,3.80,USD
A2,2026-02-05,AAA,NASDAQ,0.5,30.00,BUY,1.65,0.10,0.29,USD
A3,2026-03-05,AAA,NASDAQ,4,25.00,SELL,1.60,0.50,1.90,USD
B1,2026-03-06,ZZZ,NZX,4,2.00,BUY,,,0.10,NZD
"""


def _bar(conn, sym, close, session="2026-11-20"):
    conn.execute("INSERT INTO bars(symbol,timeframe,ts,session_date,open,high,low,close,volume,feed,ingested_at) "
                 "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (sym, "1Day", session + "T05:00:00Z", session, close, close, close, close, 1000,
                                                   "synthetic", iso(utcnow())))


def test_csv_dry_run_then_import_is_idempotent(conn):
    d = portfolio.import_csv(conn, CSV, dry_run=True)
    assert d["parsed"] == 3 and d["added"] == 0 and d["missing_required"] == []
    assert d["errors"] and "not a US-listed trade" in d["errors"][0]["problems"][0]
    assert conn.execute("SELECT COUNT(*) FROM portfolio_transactions").fetchone()[0] == 0
    r = portfolio.import_csv(conn, CSV, dry_run=False)
    assert r["added"] == 3
    r2 = portfolio.import_csv(conn, CSV, dry_run=False)
    assert r2["added"] == 0 and r2["duplicates_skipped"] == 3


def test_csv_missing_columns_reported_not_guessed(conn):
    r = portfolio.import_csv(conn, "Foo,Bar\n1,2\n", dry_run=False)
    assert set(r["missing_required"]) == {"date", "symbol", "side", "quantity", "price"} and r["added"] == 0


def test_average_cost_fractional_and_pl(conn):
    portfolio.import_csv(conn, CSV, dry_run=False)
    _bar(conn, "AAA", 40.0)
    p = portfolio.positions(conn)
    a = next(x for x in p["positions"] if x["symbol"] == "AAA")
    cost_in = 10 * 20 + 3.80 + 0.5 * 30 + 0.29               # 219.09 for 10.5 shares
    avg = cost_in / 10.5
    assert a["shares"] == pytest.approx(6.5)
    assert a["avg_cost"] == pytest.approx(avg)
    assert a["realised"] == pytest.approx(4 * 25 - 1.90 - 4 * avg)
    assert a["market_value"] == pytest.approx(6.5 * 40)
    assert a["unrealised"] == pytest.approx(6.5 * 40 - 6.5 * avg)
    assert a["fees"] == pytest.approx(3.80 + 0.29 + 1.90) and a["fx_fees_nzd"] == pytest.approx(1.6)
    assert p["held_symbols"] == ["AAA"] and p["stale"] is False


def test_full_sale_removes_holding_and_unknown_price_is_none(conn):
    portfolio.add_transaction(conn, {"trade_date": "2026-01-02", "symbol": "BBB", "side": "BUY", "quantity": 2, "price": 10})
    p = portfolio.positions(conn)
    assert p["positions"][0]["market_value"] is None and p["positions"][0]["unrealised"] is None   # no price: not 0
    portfolio.add_transaction(conn, {"trade_date": "2026-01-03", "symbol": "BBB", "side": "SELL", "quantity": 2, "price": 11})
    p = portfolio.positions(conn)
    assert p["held_symbols"] == [] and p["positions"][0]["realised"] == pytest.approx(2.0)


def test_oversell_is_reported(conn):
    portfolio.add_transaction(conn, {"trade_date": "2026-01-02", "symbol": "CCC", "side": "SELL", "quantity": 1, "price": 10})
    assert portfolio.positions(conn)["problems"]


def test_never_holdings_without_records(conn):
    p = portfolio.positions(conn)
    assert p["positions"] == [] and p["stale"] is True


# ---- decision rules ------------------------------------------------------------------------------------------

SIG_OK = {"avg20_dollar_volume": 2e7, "relative_trade_count": 2.2, "trade_count_accel": 1.1, "trend_vs_sma20": 0.03}


def test_buy_rule_requires_quality_and_excludes_chase():
    sc = {"bullish": 70, "bearish": 20, "risk": 10, "coverage": 1.0}
    assert decisions.buy_rule("BULLISH SETUP", {}, sc, SIG_OK)["stage"] == "confirming"
    assert decisions.buy_rule("BULLISH SETUP", {"chase_risk": True}, sc, SIG_OK) is None
    assert decisions.buy_rule("BULLISH SETUP", {}, sc | {"risk": 50}, SIG_OK) is None
    assert decisions.buy_rule("BULLISH SETUP", {}, sc | {"coverage": 0.4}, SIG_OK) is None
    assert decisions.buy_rule("BULLISH SETUP", {}, sc, SIG_OK | {"avg20_dollar_volume": 1e6}) is None
    assert decisions.buy_rule("CHASE RISK", {}, sc, SIG_OK) is None


def test_early_watch_needs_trade_count_evidence():
    sc = {"bullish": 40, "bearish": 20, "risk": 10, "coverage": 1.0}
    e = decisions.buy_rule("EARLY WATCH", {}, sc, SIG_OK)
    assert e["stage"] == "early" and e["trade_count_evidence"] and "executed trades" in e["why"][0]
    assert decisions.buy_rule("EARLY WATCH", {}, sc, SIG_OK | {"relative_trade_count": 1.0}) is None
    assert decisions.buy_rule("EARLY WATCH", {}, sc, SIG_OK | {"relative_trade_count": None, "trade_count_accel": None}) is None


def test_sell_subtypes_and_hold_needs_evidence():
    sc = {"bullish": 30, "bearish": 70, "risk": 20, "coverage": 1.0}
    assert decisions.sell_rule("FAILED SETUP", {}, sc, {})["action"] == "SELL ALL"
    assert decisions.sell_rule("EXIT WATCH", {}, sc, {})["action"] == "REDUCE"
    calm = {"bullish": 60, "bearish": 20, "risk": 20, "coverage": 1.0}
    assert decisions.sell_rule("CHASE RISK", {"chase_risk": True}, calm, {}, unrealised_pct=0.25)["action"] == "TAKE PROFIT"
    assert decisions.sell_rule("CHASE RISK", {"chase_risk": True}, calm, {}, unrealised_pct=0.02) is None
    assert decisions.hold_rule("TREND CONTINUATION", {}, calm, {}) is not None
    assert decisions.hold_rule(None, {}, {"bullish": 40, "bearish": 35, "coverage": 1.0}, {"trend_vs_sma20": 0.01}) is None
    assert decisions.hold_rule("TREND CONTINUATION", {}, {"bullish": None, "coverage": 1.0}, {}) is None


def test_round_trip_cost_cap():
    a = {"fee_pct": 0.019, "fee_cap_usd": 5.0, "fx_fee_pct": 0.005, "order_usd": 500, "slippage_bps": 10}
    small = decisions.round_trip_cost(100, a)
    big = decisions.round_trip_cost(10_000, a)
    assert small["brokerage_per_order_usd"] == pytest.approx(1.9) and big["brokerage_per_order_usd"] == 5.0
    assert small["round_trip_pct"] == pytest.approx(2 * 0.019 + 0.01 + 0.002)


# ---- ideas with gating --------------------------------------------------------------------------------------

def _state(conn, sym, state, scores, flags=None, feats=None, session="2026-11-20"):
    det = {"state": {"state": state, "supporting": ["s"], "contradicting": [], "risks": [], "invalidation": "x",
                     "invalidation_level": None, "unavailable_data": []}, "scores": scores, "flags": flags or {}}
    conn.execute("INSERT INTO signal_states(session_date,symbol,setup_version,state,since,age,bullish,bearish,risk,"
                 "strength,computed_at,detail_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                 (session, sym, "x1", state, session, 1, scores.get("bullish"), scores.get("bearish"), scores.get("risk"),
                  scores.get("strength"), iso(utcnow()), json.dumps(det)))
    for fv in ("1", "2"):    # two feature versions for the same session must not duplicate rows
        conn.execute("INSERT INTO daily_features(session_date,symbol,feature_version,score_version,computed_at,data_through,"
                     "coverage,candidate,features_json) VALUES(?,?,?,?,?,?,?,?,?)",
                     (session, sym, fv, "1", iso(utcnow()), session + "T21:00:00Z", 1.0, 0,
                      json.dumps({"price": 50.0, "change_pct": 0.02} | (feats or SIG_OK))))


def _validated_backtest(conn, decision="buy", horizon="5", excess=0.01):
    rep = {"validation": {"tests": {f"decision:{decision}|{horizon}": {
        "verdict": "CONSISTENT OUT-OF-SAMPLE (statistical, not a guarantee)", "mean_session_excess": excess,
        "events": 500, "oos_sessions": 40}}},
        "signal_evaluation": {"by_signal": {f"decision:{decision}": {horizon: {"n": 500, "mean_net": 0.02, "win_rate": 0.56,
                                                                              "win_rate_ci95": [0.52, 0.6]}}}}}
    conn.execute("INSERT INTO backtest_runs(created_at,engine_version,config_key,config_json,status,seconds,report_json) "
                 "VALUES(?,?,?,?,?,?,?)", (iso(utcnow()), "5", "k", "{}", "ok", 1.0, json.dumps(rep)))


def _seed_ideas(conn):
    seed_symbols(conn, ["AAA", "BBB", "HHH", "SSS"])
    good = {"bullish": 70, "bearish": 20, "risk": 10, "strength": 60, "coverage": 1.0}
    _state(conn, "AAA", "BULLISH SETUP", good)
    _state(conn, "BBB", "CHASE RISK", good, {"chase_risk": True})
    _state(conn, "HHH", "TREND CONTINUATION", good)
    _state(conn, "SSS", "FAILED SETUP", {"bullish": 20, "bearish": 70, "risk": 30, "coverage": 1.0})
    for s in ("HHH", "SSS"):
        portfolio.add_transaction(conn, {"trade_date": "2026-11-01", "symbol": s, "side": "BUY", "quantity": 1, "price": 40})


def test_ideas_unvalidated_are_shadow_only(conn):
    _seed_ideas(conn)
    r = decisions.ideas(conn, horizon="5")
    assert r["buy"] == r["sell"] == r["hold"] == []
    assert r["shadow_counts"] == {"buy": 1, "sell": 1, "hold": 1}
    opts = {o["key"]: o for o in r["sort_options"]["buy"]}
    assert not opts["expected_net"]["enabled"] and opts["expected_net"]["reason"] and opts["strength"]["enabled"]
    sh = decisions.ideas(conn, horizon="5", include_shadow=True)
    assert [x["symbol"] for x in sh["buy"]] == ["AAA"]                    # chase risk excluded; held stock not a BUY
    assert sh["buy"][0]["expected_net_return"] is None and sh["buy"][0]["win_rate"] is None
    assert sh["sell"][0]["symbol"] == "SSS" and sh["sell"][0]["action"] == "SELL ALL"
    assert sh["hold"][0]["symbol"] == "HHH" and sh["hold"][0]["owned"]


def test_ideas_validated_become_official_with_net_return(conn):
    _seed_ideas(conn)
    _validated_backtest(conn, "buy", "5", 0.01)
    r = decisions.ideas(conn, horizon="5")
    assert [x["symbol"] for x in r["buy"]] == ["AAA"] and r["buy"][0]["official"]
    assert r["buy"][0]["expected_net_return"] == pytest.approx(0.02 - r["costs"]["round_trip_pct"])
    assert r["sort_applied"]["buy"] == "risk_adjusted" and r["sell"] == []
    assert decisions.ideas(conn, horizon="intraday")["buy"] == []          # no intraday validation


def test_wrong_direction_is_not_validated(conn):
    _seed_ideas(conn)
    _validated_backtest(conn, "buy", "5", -0.01)
    assert decisions.ideas(conn, horizon="5")["buy"] == []


def test_stale_portfolio_pauses_sell_hold(conn):
    _seed_ideas(conn)
    conn.execute("UPDATE kv SET value='2020-01-01T00:00:00Z' WHERE key='portfolio.confirmed_at'")
    r = decisions.ideas(conn, include_shadow=True)
    assert r["sell"] == r["hold"] == [] and r["portfolio"]["warning"]


def test_idea_detail_plain_language_and_no_unvalidated_potential(conn):
    _seed_ideas(conn)
    d = decisions.idea_detail(conn, "AAA")
    assert d["decision"] == "BUY" and d["official"] is False
    assert "not validated" in d["plain"]["potential"]
    assert "NOT orders" in d["trade_activity"]["note"] and d["pressure"]["order_flow_imbalance"] is None


def test_api_portfolio_and_ideas(settings, conn):
    s = dataclasses.replace(settings, api_token_sha256=hashlib.sha256(TOKEN.encode()).hexdigest())
    _seed_ideas(conn)
    c = TestClient(create_app(s))
    for p in ("/api/portfolio", "/api/ideas", "/api/symbols/AAA/idea", "/api/portfolio/transactions"):
        assert c.get(p).status_code == 401 and c.get(p, headers=H).status_code == 200
    r = c.post("/api/portfolio/import", headers=H, json={"csv": CSV})
    assert r.status_code == 200 and r.json()["dry_run"] and r.json()["added"] == 0
    r = c.post("/api/portfolio/transactions", headers=H, json={"trade_date": "2026-11-02", "symbol": "aaa", "side": "BUY",
                                                               "quantity": 0.25, "price": 50})
    assert r.status_code == 200
    assert "AAA" in c.get("/api/portfolio", headers=H).json()["held_symbols"]
    assert c.post("/api/portfolio/transactions", headers=H, json={"trade_date": "x", "symbol": "A", "side": "BUY",
                                                                   "quantity": 1, "price": 1}).status_code == 422
    assert c.delete(f"/api/portfolio/transactions/{r.json()['id']}", headers=H).status_code == 200
    j = c.get("/api/ideas?horizon=3&include_shadow=true&limit=0", headers=H).json()
    assert j["horizon"] == "3" and j["shadow_counts"]["buy"] == 1
    assert c.get("/api/ideas?horizon=7", headers=H).status_code == 422


def test_idea_alerts_only_for_validated_transitions(conn):
    from datetime import date, datetime, timezone
    from scanner.scan import write_idea_alerts
    _seed_ideas(conn)
    now = datetime(2026, 11, 20, 22, 0, tzinfo=timezone.utc)
    close = datetime(2026, 11, 20, 21, 0, tzinfo=timezone.utc)
    assert write_idea_alerts(conn, date(2026, 11, 20), now, close, "synthetic") == 0      # shadow: no alerts
    _validated_backtest(conn, "buy", "5", 0.01)
    assert write_idea_alerts(conn, date(2026, 11, 20), now, close, "synthetic") == 1
    assert write_idea_alerts(conn, date(2026, 11, 20), now, close, "synthetic") == 0      # no transition: no repeat
    a = conn.execute("SELECT kind, symbol, details_json FROM alerts").fetchall()
    assert [(x[0], x[1]) for x in a] == [("idea", "AAA")] and json.loads(a[0][2])["validated"] is True


def test_sharesies_holdings_summary_is_recognised_not_imported(conn):
    hdr = ("Date,NZD Wallet (NZD),USD Wallet (USD),AUD Wallet (AUD),Wallets total (NZD),Save total (NZD),"
           "NZ Investments (NZD),AU Investments (AUD),US Investments (USD),Investments total (NZD),FIF cost (NZD)\n")
    r = portfolio.import_csv(conn, hdr + "2026-01-01,1,1,1,1,0,0,1,100,101,100\n", dry_run=False)
    assert r["report_type"] == "sharesies_holdings_summary" and r["hint"] and r["added"] == 0
    assert portfolio.positions(conn)["positions"] == []


SHARESIES_TX = """Trade ID,Trade date,Instrument code,Instrument name,Market code,Quantity,Price,Transaction type,Currency,Amount,Transaction fee,Transaction method,Portfolio,Initiated by
t-1,2025-11-13 14:30:02.489000 (UTC),SYNA,Synthetic A,NASDAQ,0.5,100.000,BUY,usd,50.0,0.95,BUY,Investments,X
t-2,2025-11-20 17:57:20.085000 (UTC),SYNY,Synthetic NYSE,NYSE,1.25,20.000,BUY,usd,25.0,0.48,BUY,Investments,X
t-3,2025-11-21 10:00:00.000000 (UTC),SYNZ,Synthetic ASX,ASX,3,1.000,BUY,aud,3.0,0.06,BUY,Investments,X
t-4,2025-12-01 15:00:00.000000 (UTC),SYNA,Synthetic A,NASDAQ,0.2,110.000,SELL,usd,22.0,0.42,SELL,Investments,X
"""


def test_sharesies_transaction_report_format(conn):
    r = portfolio.import_csv(conn, SHARESIES_TX, dry_run=False)
    assert r["missing_required"] == [] and r["added"] == 3 and len(r["errors"]) == 1      # ASX skipped
    assert r["mapping"]["order_id"] == "Trade ID" and r["preview"][0]["trade_date"] == "2025-11-13"
    p = {x["symbol"]: x for x in portfolio.positions(conn)["positions"]}
    assert p["SYNA"]["shares"] == pytest.approx(0.3) and p["SYNA"]["scanner_coverage"] is True
    assert p["SYNY"]["market"] == "NYSE" and p["SYNY"]["scanner_coverage"] is False
