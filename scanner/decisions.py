"""BUY / SELL / HOLD decision layer (v0.13.0, DECISION_VERSION "d1"). See docs/FORMULAS.md §Decisions.

Built on top of the point-in-time research states (setups.py) and the executed-trade-count features. Rules:
- BUY: any eligible stock with positive, early-to-confirming evidence and acceptable risk; chase-risk, low-quality
  data and high-risk names are excluded.
- SELL: ONLY for stocks the owner actually holds (portfolio.py), with subtypes SELL ALL / REDUCE / TAKE PROFIT.
- HOLD: ONLY for held stocks with positive evidence. Never a default: a held stock without clear evidence is
  listed in the Portfolio, not in Trade Ideas.
Validation gating: an idea is OFFICIAL only when its decision flag is "CONSISTENT OUT-OF-SAMPLE" in the latest
backtest at the selected horizon and in the expected direction (BUY/HOLD: positive excess, SELL: negative excess).
Otherwise it runs in SHADOW mode (computed, counted, shown only on request and clearly labelled). Expected return
and win rate are shown only for validated decisions. Nothing is a guarantee, a probability or a trading instruction.
"""
from __future__ import annotations

import json
import os

DECISION_VERSION = "d1"
HORIZONS = ("intraday", "1", "3", "5", "10", "20")
SORTS = ("risk_adjusted", "expected_net", "strength", "lowest_risk", "win_rate", "earliest", "rel_trade_count")
VALIDATED = "CONSISTENT OUT-OF-SAMPLE"
BUY_STATES = ("BULLISH SETUP", "SETUP FORMING", "TREND CONTINUATION", "EARLY WATCH")
STAGE = {"EARLY WATCH": (0, "early"), "SETUP FORMING": (1, "early"), "BULLISH SETUP": (2, "confirming"),
         "TREND CONTINUATION": (3, "established")}
SELL_PRIORITY = {"SELL ALL": 3, "REDUCE": 2, "TAKE PROFIT": 1}


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def fee_assumptions() -> dict:
    """Sharesies US-share costs. ASSUMPTIONS to confirm against sharesies.nz/pricing (configurable via env)."""
    return {"fee_pct": _f("SHARESIES_US_FEE_PCT", 0.019), "fee_cap_usd": _f("SHARESIES_US_FEE_CAP_USD", 5.0),
            "fx_fee_pct": _f("SHARESIES_FX_FEE_PCT", 0.005), "order_usd": _f("IDEAS_ORDER_USD", 500.0),
            "slippage_bps": _f("IDEAS_SLIPPAGE_BPS", 10.0),
            "note": "Assumed Sharesies costs (unverified; edit SHARESIES_* in the server env). Per order: "
                    "min(fee_pct x value, cap); FX fee on NZD->USD and USD->NZD; slippage per side."}


def round_trip_cost(order_usd: float | None = None, a: dict | None = None) -> dict:
    a = a or fee_assumptions()
    v = order_usd or a["order_usd"]
    fee = min(a["fee_pct"] * v, a["fee_cap_usd"])
    pct = 2 * fee / v + 2 * a["fx_fee_pct"] + 2 * a["slippage_bps"] / 1e4
    return {"order_usd": v, "brokerage_per_order_usd": round(fee, 4), "fx_pct_each_way": a["fx_fee_pct"],
            "slippage_bps_each_way": a["slippage_bps"], "round_trip_pct": round(pct, 6)}


def _base(state: str | None, flags: dict, scores: dict, sig: dict) -> dict:
    return {"state": state, "bull": scores.get("bullish"), "bear": scores.get("bearish"), "risk": scores.get("risk"),
            "cov": scores.get("coverage") or 0, "rtc": sig.get("relative_trade_count"),
            "tca": sig.get("trade_count_accel"), "trend": sig.get("trend_vs_sma20"), "dv": sig.get("avg20_dollar_volume")}


def buy_rule(state: str | None, flags: dict, scores: dict, sig: dict) -> dict | None:
    """Point-in-time BUY evidence (no holdings needed). Returns the reasons, or None."""
    b = _base(state, flags, scores, sig)
    if state not in BUY_STATES or b["cov"] < 0.6 or b["bull"] is None:
        return None
    if flags.get("chase_risk") or sig.get("overextended_up") or (b["risk"] or 0) >= 40:
        return None
    if b["dv"] is None or b["dv"] < 5e6 or (b["bear"] is not None and b["bull"] < b["bear"] + 10):
        return None
    tc_ok = (b["rtc"] is not None and b["rtc"] >= 1.5) or (b["tca"] is not None and b["tca"] >= 1.5)
    if state == "EARLY WATCH" and not tc_ok:
        return None                  # early watch needs unusual executed-trade activity to become a BUY idea
    if state != "EARLY WATCH" and b["bull"] < 50:
        return None
    why = []
    if b["rtc"] is not None and b["rtc"] >= 1.5:
        why.append(f"executed trades {b['rtc']:.1f}x the 20-session norm")
    if b["tca"] is not None and b["tca"] >= 1.5:
        why.append(f"trade count accelerating ({b['tca']:.1f}x the 5-session average)")
    return {"stage": STAGE[state][1], "stage_rank": STAGE[state][0], "trade_count_evidence": tc_ok, "why": why}


def sell_rule(state: str | None, flags: dict, scores: dict, sig: dict, unrealised_pct: float | None = None) -> dict | None:
    """SELL evidence for a HELD stock. Subtype and reasons, or None. TAKE PROFIT needs the position's gain."""
    b = _base(state, flags, scores, sig)
    if b["cov"] < 0.6:
        return None
    bear, bull = b["bear"] or 0, b["bull"] or 0
    if state in ("FAILED SETUP", "BEARISH SETUP") or (state == "AVOID" and (b["risk"] or 0) >= 60):
        return {"action": "SELL ALL", "why": [f"research state {state}"]}
    if state == "EXIT WATCH" or flags.get("distribution_proxy") or (bear >= 50 and bear > bull + 10 and (b["trend"] or 0) < 0):
        why = ["exit watch: trend weakening after a bullish phase"] if state == "EXIT WATCH" else []
        if flags.get("distribution_proxy"): why.append("distribution proxy (high-volume weak closes)")
        if bear >= 50 and bear > bull + 10: why.append(f"bearish evidence {bear:.0f} > bullish {bull:.0f}")
        return {"action": "REDUCE", "why": why}
    if unrealised_pct is not None and unrealised_pct >= 0.10 and (
            state == "CHASE RISK" or flags.get("chase_risk") or sig.get("overextended_up")):
        return {"action": "TAKE PROFIT", "why": [f"position up {unrealised_pct:+.0%} and price stretched (chase risk)"]}
    return None


def hold_rule(state: str | None, flags: dict, scores: dict, sig: dict) -> dict | None:
    """Positive evidence for continuing to HOLD a held stock (only checked when no SELL condition applies)."""
    b = _base(state, flags, scores, sig)
    if b["cov"] < 0.6 or b["bull"] is None:
        return None
    if state in ("BULLISH SETUP", "TREND CONTINUATION", "SETUP FORMING"):
        return {"why": [f"research state {state}"]}
    if (b["trend"] or 0) > 0 and b["bull"] >= 50 and b["bull"] > (b["bear"] or 0) + 10:
        return {"why": ["above the 20-day average with bullish evidence"]}
    return None


def backtest_flags(m: dict) -> list[str]:
    """Holdings-independent decision flags for the backtest (decision:buy / sell / hold conditions)."""
    su = m.get("setup") or {}
    st = (su.get("state") or {}).get("state")
    fl, sc, sig = su.get("flags") or {}, su.get("scores") or {}, m.get("signals") or {}
    out = []
    if buy_rule(st, fl, sc, sig): out.append("decision:buy")
    if sell_rule(st, fl, sc, sig): out.append("decision:sell")
    elif hold_rule(st, fl, sc, sig): out.append("decision:hold")
    return out


def validation(conn) -> dict:
    """Latest backtest evidence per decision x horizon: verdict, and stats only when validated."""
    row = conn.execute("SELECT id, created_at, report_json FROM backtest_runs WHERE status='ok' ORDER BY id DESC LIMIT 1").fetchone()
    out = {"run_id": None, "as_of": None, "by": {}}
    if row is None:
        return out
    rep = json.loads(row["report_json"])
    tests = (rep.get("validation") or {}).get("tests") or {}
    by_sig = (rep.get("signal_evaluation") or {}).get("by_signal") or {}
    out.update(run_id=row["id"], as_of=row["created_at"])
    for d, want_pos in (("buy", True), ("sell", False), ("hold", True)):
        for h in HORIZONS[1:]:
            t = tests.get(f"decision:{d}|{h}") or {}
            v = t.get("verdict") or "INSUFFICIENT EVIDENCE"
            ex = t.get("mean_session_excess")
            ok = v.startswith(VALIDATED) and ex is not None and ((ex > 0) == want_pos)
            s = (by_sig.get(f"decision:{d}") or {}).get(h) or {}
            out["by"][f"{d}|{h}"] = {"verdict": v if (ok or not v.startswith(VALIDATED)) else "NOT VALIDATED (wrong direction)",
                                     "validated": ok, "events": t.get("events"), "oos_sessions": t.get("oos_sessions"),
                                     "stats": ({k: s.get(k) for k in ("n", "mean_net", "mean_ci95", "median_net", "stdev",
                                                                       "win_rate", "win_rate_ci95", "mae_mean", "mfe_mean")}
                                               | {"excess_vs_all_eligible": ex, "excess_vs_qqq": t.get("excess_vs_qqq")})
                                     if ok else None}
    return out


def _vk(decision: str, horizon: str) -> str:
    return f"{decision}|{horizon}"


def sort_options(val: dict, decision: str, horizon: str) -> list[dict]:
    v = val["by"].get(_vk(decision, horizon), {}) if horizon != "intraday" else {}
    ok = bool(v.get("validated"))
    why = ("no intraday validation exists yet" if horizon == "intraday" else
           "needs a CONSISTENT OUT-OF-SAMPLE backtest verdict for this decision and horizon (currently "
           f"{v.get('verdict', 'INSUFFICIENT EVIDENCE')})")
    lab = {"risk_adjusted": "Risk-adjusted expected return", "expected_net": "Expected net return",
           "strength": "Signal strength", "lowest_risk": "Lowest risk", "win_rate": "Historical win rate",
           "earliest": "Earliest validated opportunity", "rel_trade_count": "Highest relative trade count"}
    needs = {"risk_adjusted", "expected_net", "win_rate", "earliest"}
    return [{"key": k, "label": lab[k], "enabled": (k not in needs) or ok, "reason": None if (k not in needs or ok) else why}
            for k in SORTS]


def _row_common(r, f: dict, det: dict, names: dict) -> dict:
    sc = det.get("scores") or {}
    return {"symbol": r["symbol"], "name": names.get(r["symbol"]), "state": r["state"], "since": r["since"],
            "signal_age_sessions": r["age"], "price": f.get("price"), "change_pct": f.get("change_pct"),
            "strength": sc.get("strength"), "bullish": sc.get("bullish"), "bearish": sc.get("bearish"),
            "risk": sc.get("risk"), "risk_level": _risk_level(sc.get("risk")),
            "relative_trade_count": f.get("relative_trade_count"), "trade_count_accel": f.get("trade_count_accel"),
            "rvol": f.get("rvol"), "data_through": r["data_through"]}


def _risk_level(risk):
    if risk is None:
        return None
    return "HIGH" if risk >= 40 else "MEDIUM" if risk >= 20 else "LOW"


def _one_line(decision: str, st: str | None, why: list[str]) -> str:
    head = {"buy": "Possible entry", "hold": "Evidence still positive", "sell": "Risk to the position"}[decision]
    return f"{head}: " + "; ".join(([st.lower()] if st else []) + why[:2])


def ideas(conn, horizon: str = "5", sort: str | None = None, limit: int | None = 10,
          include_shadow: bool = False, holdings: dict | None = None) -> dict:
    """BUY / SELL / HOLD lists of the latest scanned session. Computed on request from stored point-in-time rows."""
    from .portfolio import positions
    from .setups import SETUP_VERSION
    horizon = horizon if horizon in HORIZONS else "5"
    val = validation(conn)
    last = conn.execute("SELECT MAX(session_date) FROM signal_states WHERE setup_version=?", (SETUP_VERSION,)).fetchone()[0]
    pf = holdings if holdings is not None else positions(conn)
    held = {p["symbol"]: p for p in pf["positions"] if p["held"]}
    base = {"session_date": last, "decision_version": DECISION_VERSION, "horizon": horizon,
            "validation": {"backtest_run": val["run_id"], "as_of": val["as_of"],
                           "status": {d: (val["by"].get(_vk(d, horizon)) or {"verdict": "no intraday validation yet", "validated": False})
                                      for d in ("buy", "sell", "hold")}},
            "costs": round_trip_cost(), "portfolio": {"held": len(held), "stale": pf["stale"],
                                                      "confirmed_at": pf["confirmed_at"]},
            "sort_options": {d: sort_options(val, d, horizon) for d in ("buy", "sell", "hold")},
            "note": ("Official lists hold only decisions validated out-of-sample at this horizon. Others run in shadow "
                     "mode. Delayed SIP data (not realtime). Not a trading instruction; targets are never certain.")}
    if last is None:
        return {**base, "buy": [], "sell": [], "hold": [], "shadow_counts": {"buy": 0, "sell": 0, "hold": 0},
                "empty_reason": "no research states yet (computed by the daily scan)"}
    names = {r[0]: r[1] for r in conn.execute("SELECT symbol, name FROM symbols")}
    q = ("SELECT s.symbol, s.state, s.since, s.age, s.detail_json, f.features_json, f.data_through FROM signal_states s "
         "LEFT JOIN daily_features f ON f.session_date=s.session_date AND f.symbol=s.symbol AND f.feature_version=(SELECT MAX(feature_version) FROM daily_features "
             "WHERE session_date=s.session_date AND symbol=s.symbol) "
         "WHERE s.session_date=? AND s.setup_version=?")
    out = {"buy": [], "sell": [], "hold": []}
    use_holdings = not pf["stale"]
    for r in conn.execute(q, (last, SETUP_VERSION)):
        det = json.loads(r["detail_json"])
        f = json.loads(r["features_json"]) if r["features_json"] else {}
        fl, sc, st = det.get("flags") or {}, det.get("scores") or {}, r["state"]
        if r["symbol"] in held and use_holdings:
            p = held[r["symbol"]]
            s = sell_rule(st, fl, sc, f, p.get("unrealised_pct"))
            dec, ev = ("sell", s) if s else ("hold", hold_rule(st, fl, sc, f))
            if not ev:
                continue
            row = _row_common(r, f, det, names) | {"decision": dec.upper(), "reasons": ev["why"],
                                                   "owned": True, "shares": p["shares"], "avg_cost": p["avg_cost"],
                                                   "unrealised": p["unrealised"], "unrealised_pct": p["unrealised_pct"]}
            if dec == "sell":
                row["action"] = s["action"]; row["priority"] = SELL_PRIORITY[s["action"]]
        else:
            ev = buy_rule(st, fl, sc, f)
            if not ev:
                continue
            dec = "buy"
            row = _row_common(r, f, det, names) | {"decision": "BUY", "reasons": ev["why"], "owned": r["symbol"] in held,
                                                   "stage": ev["stage"], "stage_rank": ev["stage_rank"]}
        v = base["validation"]["status"][dec]
        row["official"] = bool(v.get("validated"))
        stats = v.get("stats") if row["official"] else None
        cost = base["costs"]["round_trip_pct"]
        row["expected_net_return"] = (stats["mean_net"] - cost) if stats and stats.get("mean_net") is not None else None
        row["win_rate"] = stats.get("win_rate") if stats else None
        row["one_line"] = _one_line(dec, st, row["reasons"])
        out[dec].append(row)
    sort_default = {d: ("risk_adjusted" if base["validation"]["status"][d].get("validated") else
                        ("lowest_risk" if d == "sell" else "strength")) for d in out}
    res = {**base, "shadow_counts": {d: sum(1 for x in v if not x["official"]) for d, v in out.items()},
           "official_counts": {d: sum(1 for x in v if x["official"]) for d, v in out.items()}, "sort_applied": {}}
    for d, rows in out.items():
        opts = {o["key"]: o for o in base["sort_options"][d]}
        s = sort if (sort in opts and opts[sort]["enabled"]) else sort_default[d]
        res["sort_applied"][d] = s
        rows.sort(key=_sort_key(s, d))
        if not include_shadow:
            rows = [x for x in rows if x["official"]]
        for i, x in enumerate(rows, 1):
            x["rank"] = i
        res[d] = rows if not limit else rows[:limit]
    if pf["stale"] and held:
        res["portfolio"]["warning"] = "holdings not confirmed recently: SELL/HOLD are paused until you import or confirm"
    return res


def _sort_key(s: str, d: str):
    big = 1e9
    def k(x):
        pri = -(x.get("priority") or 0) if d == "sell" else 0
        if s == "expected_net":
            return (pri, -(x["expected_net_return"] if x["expected_net_return"] is not None else -big), x["symbol"])
        if s == "risk_adjusted":
            ex, rk = x["expected_net_return"], (x["risk"] or 0) + 10
            return (pri, -(ex / rk if ex is not None else -big), x["symbol"])
        if s == "win_rate":
            return (pri, -(x["win_rate"] if x["win_rate"] is not None else -big), x["symbol"])
        if s == "lowest_risk":
            return (pri, x["risk"] if x["risk"] is not None else big, x["symbol"])
        if s == "earliest":
            return (pri, x.get("stage_rank", 9), x["signal_age_sessions"] or 0, x["symbol"])
        if s == "rel_trade_count":
            return (pri, -(x["relative_trade_count"] if x["relative_trade_count"] is not None else -big), x["symbol"])
        strength = x["bearish"] if d == "sell" else x["bullish"]
        return (pri, -(strength if strength is not None else -big), x["symbol"])
    return k


def idea_detail(conn, symbol: str, horizon: str = "5") -> dict:
    """Full decision analysis for one symbol: plain-language answers first, then the evidence."""
    from .portfolio import positions
    from .setups import SETUP_VERSION
    r = conn.execute("SELECT s.symbol, s.session_date, s.state, s.since, s.age, s.detail_json, f.features_json, "
                     "f.data_through, f.coverage FROM signal_states s LEFT JOIN daily_features f ON "
                     "f.session_date=s.session_date AND f.symbol=s.symbol AND f.feature_version=(SELECT MAX(feature_version) FROM daily_features "
             "WHERE session_date=s.session_date AND symbol=s.symbol) WHERE s.symbol=? AND s.setup_version=? "
                     "ORDER BY s.session_date DESC LIMIT 1", (symbol, SETUP_VERSION)).fetchone()
    if r is None:
        return {"symbol": symbol, "decision": None, "note": "no research state for this symbol yet"}
    det = json.loads(r["detail_json"]); f = json.loads(r["features_json"]) if r["features_json"] else {}
    fl, sc, st, sd = det.get("flags") or {}, det.get("scores") or {}, r["state"], det.get("state") or {}
    pf = positions(conn)
    p = next((x for x in pf["positions"] if x["symbol"] == symbol and x["held"]), None)
    owned = p is not None and not pf["stale"]
    dec, ev = None, None
    if owned:
        s = sell_rule(st, fl, sc, f, p.get("unrealised_pct"))
        dec, ev = ("SELL", s) if s else ("HOLD", hold_rule(st, fl, sc, f))
        if not ev: dec = None
    else:
        ev = buy_rule(st, fl, sc, f)
        dec = "BUY" if ev else None
    val = validation(conn)
    vk = (dec or "buy").lower()
    v = val["by"].get(_vk(vk, horizon)) or {"verdict": "no intraday validation yet", "validated": False}
    price, a14 = f.get("price"), fl.get("atr14")
    inv = sd.get("invalidation_level")
    stop = inv if (inv and price and inv < price) else ((price - 1.5 * a14) if (price and a14) else None)
    risk_ps = (price - stop) if (price and stop) else None
    targets = ([{"label": f"{k}R scenario", "price": round(price + k * risk_ps, 4)} for k in (1, 2, 3)]
               if (risk_ps and risk_ps > 0 and dec in ("BUY", "HOLD")) else [])
    stage = STAGE.get(st, (None, None))[1]
    return {
        "symbol": symbol, "session_date": r["session_date"], "decision": dec,
        "action": (ev or {}).get("action"), "official": bool(v.get("validated")) and dec is not None,
        "validation": v, "owned": owned, "position": p,
        "plain": {
            "why": (ev or {}).get("why", []) + sd.get("supporting", [])[:3],
            "why_now": (f"state {st} since {r['since']} ({r['age']} session(s))" if st else "no active research state"),
            "early_or_late": {"early": "early: before a confirmed breakout", "confirming": "confirming: breakout/turn under way",
                              "established": "established trend: later stage"}.get(stage,
                              "late / stretched" if (fl.get("chase_risk") or f.get("overextended_up")) else "not determined"),
            "evidence_for": sd.get("supporting", []), "evidence_against": sd.get("contradicting", []),
            "risks": sd.get("risks", []), "invalidation": sd.get("invalidation"),
            "potential": (f"historical mean net {v['stats']['mean_net']:+.2%} over {horizon} sessions (validated)"
                          if v.get("validated") and v.get("stats") else "not shown: this decision is not validated yet"),
        },
        "trade_activity": {"executed_trades": f.get("trades"), "relative_trade_count": f.get("relative_trade_count"),
                           "trade_count_z": f.get("trade_count_z"), "trade_count_accel": f.get("trade_count_accel"),
                           "avg_trade_size": f.get("avg_trade_size"), "relative_trade_size": f.get("relative_trade_size"),
                           "note": "Executed trades (prints), NOT orders. Order flow / order book are not available on Alpaca Basic."},
        "pressure": {"close_location": f.get("close_location"), "cmf20": f.get("cmf20"), "mfi14": f.get("mfi14"),
                     "rvol": f.get("rvol"), "order_flow_imbalance": None,
                     "note": "Buy/sell pressure is ESTIMATED from OHLCV (close location, CMF), not measured order flow."},
        "scores": {k: sc.get(k) for k in ("bullish", "bearish", "risk", "strength", "coverage")},
        "levels": {"price": price, "sma20": fl.get("sma20"), "resistance_breakout_level": fl.get("breakout_level"),
                   "atr14": a14, "entry_reference": price, "stop_reference": round(stop, 4) if stop else None,
                   "invalidation_level": inv, "targets": targets,
                   "reward_risk_at_2R": 2.0 if targets else None,
                   "note": "References from ATR and recent levels, not forecasts. Targets are scenarios, never certain."},
        "costs": round_trip_cost(), "fee_assumptions": fee_assumptions(),
        "data": {"source": "Alpaca SIP (delayed >= 20 min; historical endpoint)", "data_through": r["data_through"],
                 "coverage": r["coverage"], "unavailable": sd.get("unavailable_data", [])},
        "charts": {"bars": f"/api/symbols/{symbol}/bars?timeframe=1Day&limit=60",
                   "note": "bars include executed trade_count per bar"},
    }
