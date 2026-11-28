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

from .db import kv_get

DECISION_VERSION = "d1"
HORIZONS = ("intraday", "1", "3", "5", "10", "20")
SORTS = ("trade_ratio", "risk_adjusted", "expected_net", "strength", "lowest_risk", "win_rate", "earliest", "rel_trade_count")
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
    # Direction / price reaction: trade activity alone is never a BUY. Selling pressure (close in the lower part of
    # the range) or a falling session vetoes the entry.
    cl, ch = sig.get("close_location"), sig.get("change_pct")
    if cl is not None and cl < -0.3:
        return None
    fi = sig.get("flow_imbalance")                 # estimated buyer- vs seller-initiated trades (flow.py)
    if fi is not None and fi <= -0.1:
        return None                                # sellers dominate the executed trades: no BUY
    if state == "EARLY WATCH" and (not tc_ok or b["bull"] < 45 or (ch is not None and ch < 0)):
        return None                  # early watch needs unusual executed trades WITH bullish evidence and price reaction
    if state != "EARLY WATCH" and b["bull"] < 50:
        return None
    why = []
    if sig.get("brtc") is not None and sig["brtc"] >= 1.5:
        why.append(f"estimated buyer-initiated trades {sig['brtc']:.1f}x normal for this time of day")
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
    srtc, fi = sig.get("srtc"), sig.get("flow_imbalance")
    if srtc is not None and srtc >= 2 and fi is not None and fi <= -0.2 and (sig.get("change_pct") or 0) < 0:
        return {"action": "REDUCE", "why": [f"estimated seller-initiated trades {srtc:.1f}x normal while the price falls"]}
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


# ---- hysteresis rules (docs/SIGNAL_STATE_MANAGEMENT.md): entry is stricter than staying in a state -------------
INVALIDATING_STATES = ("FAILED SETUP", "BEARISH SETUP", "AVOID", "INSUFFICIENT DATA")
WATCH_STATES = BUY_STATES + ("CHASE RISK",)


def invalidated(state: str | None, flags: dict, scores: dict, sig: dict) -> str | None:
    """Hard invalidation: exit BUY/WATCH immediately (no persistence window). Returns the reason or None."""
    if state in INVALIDATING_STATES:
        return f"research state {state}"
    if (scores.get("coverage") or 0) < 0.6:
        return "data coverage below 60 %"
    if (scores.get("risk") or 0) >= 60:
        return f"risk score {scores['risk']:.0f} >= 60"
    return None


def buy_keep(state: str | None, flags: dict, scores: dict, sig: dict) -> bool:
    """Exit threshold for an existing BUY (looser than buy_rule): bullish >= 45, >= bearish + 5, risk < 45,
    avg $-volume >= $5M, not stretched (chase risk turns a BUY into WATCH)."""
    bull, bear, risk = scores.get("bullish"), scores.get("bearish") or 0, scores.get("risk") or 0
    dv = sig.get("avg20_dollar_volume")
    if bull is None or invalidated(state, flags, scores, sig) or flags.get("chase_risk") or sig.get("overextended_up"):
        return False
    return bull >= 45 and bull >= bear + 5 and risk < 45 and dv is not None and dv >= 5e6


def watch_rule(state: str | None, flags: dict, scores: dict, sig: dict) -> dict | None:
    """Potential but not (yet) a BUY: a constructive research state, bullish >= 40, risk < 60, coverage >= 0.6,
    avg $-volume >= $1M. Chase risk is a WATCH (wait for a pullback), never a BUY."""
    bull, dv = scores.get("bullish"), sig.get("avg20_dollar_volume")
    if state not in WATCH_STATES or bull is None or bull < 40 or invalidated(state, flags, scores, sig):
        return None
    if dv is None or dv < 1e6:
        return None
    why = [f"research state {state}"]
    if state == "CHASE RISK" or flags.get("chase_risk"):
        why.append("stretched: wait for consolidation before any entry")
    rtc = sig.get("relative_trade_count")
    if rtc is not None and rtc >= 1.5:
        why.append(f"executed trades {rtc:.1f}x normal (activity alone is not a BUY)")
    return {"why": why}


def sell_watch_rule(state: str | None, flags: dict, scores: dict, sig: dict) -> dict | None:
    """Held stock with risk signs that are not (yet) a SELL: bearish evidence above bullish, a weak trend, or
    selling-dominated executed trades. Shown as SELL WATCH (red)."""
    bull, bear = scores.get("bullish") or 0, scores.get("bearish") or 0
    why = []
    if bear >= 40 and bear > bull:
        why.append(f"bearish evidence {bear:.0f} above bullish {bull:.0f}")
    if (sig.get("trend_vs_sma20") or 0) < 0 and bull < 50:
        why.append("price below its 20-day average")
    srtc, fi = sig.get("srtc"), sig.get("flow_imbalance")
    if srtc is not None and srtc >= 1.5 and fi is not None and fi < 0:
        why.append(f"estimated seller-initiated trades {srtc:.1f}x normal")
    return {"why": why} if why else None


def hold_keep(state: str | None, flags: dict, scores: dict, sig: dict) -> bool:
    """Exit threshold for an existing HOLD (looser than hold_rule): bullish >= 45 and not clearly below trend."""
    bull = scores.get("bullish")
    return (bull is not None and bull >= 45 and (sig.get("trend_vs_sma20") or 0) > -0.02
            and (scores.get("coverage") or 0) >= 0.6)


def backtest_flags(m: dict) -> list[str]:
    """Holdings-independent decision flags for the backtest (decision:buy / sell / hold conditions)."""
    su = m.get("setup") or {}
    st = (su.get("state") or {}).get("state")
    fl, sc = su.get("flags") or {}, su.get("scores") or {}
    sig = {**(m.get("signals") or {}), **{k: m.get(k) for k in ("close_location", "change_pct", "cmf20", "mfi14", "rvol")}}
    out = []
    if buy_rule(st, fl, sc, sig): out.append("decision:buy")
    if sell_rule(st, fl, sc, sig): out.append("decision:sell")
    elif hold_rule(st, fl, sc, sig): out.append("decision:hold")
    if "decision:buy" not in out and watch_rule(st, fl, sc, sig): out.append("decision:watch")
    return out


_VAL_CACHE: dict = {}


def validation(conn) -> dict:
    """Latest backtest evidence per decision x horizon: verdict, and stats only when validated.
    Cached per backtest run id (the report is parsed once, not on every evaluation)."""
    head = conn.execute("SELECT id, created_at FROM backtest_runs WHERE status='ok' ORDER BY id DESC LIMIT 1").fetchone()
    out = {"run_id": None, "as_of": None, "by": {}}
    if head is None:
        return out
    key = (conn.execute("PRAGMA database_list").fetchone()[2], head["id"], head["created_at"])
    if _VAL_CACHE.get("key") == key:
        return _VAL_CACHE["value"]
    row = conn.execute("SELECT id, created_at, report_json FROM backtest_runs WHERE id=?", (head["id"],)).fetchone()
    rep = json.loads(row["report_json"])
    tests = (rep.get("validation") or {}).get("tests") or {}
    by_sig = (rep.get("signal_evaluation") or {}).get("by_signal") or {}
    out.update(run_id=row["id"], as_of=row["created_at"])
    for d, want_pos in (("buy", True), ("sell", False), ("hold", True), ("watch", True)):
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
    _VAL_CACHE.clear(); _VAL_CACHE.update(key=key, value=out)
    return out


def _vk(decision: str, horizon: str) -> str:
    return f"{decision}|{horizon}"


def sort_options(val: dict, decision: str, horizon: str) -> list[dict]:
    v = val["by"].get(_vk(decision, horizon), {}) if horizon != "intraday" else {}
    ok = bool(v.get("validated"))
    why = ("no intraday validation exists yet" if horizon == "intraday" else
           "needs a CONSISTENT OUT-OF-SAMPLE backtest verdict for this decision and horizon (currently "
           f"{v.get('verdict', 'INSUFFICIENT EVIDENCE')})")
    lab = {"trade_ratio": "Buy/sell trades vs normal (×)", "risk_adjusted": "Risk-adjusted expected return", "expected_net": "Expected net return",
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
          include_shadow: bool = False, mode: str | None = None) -> dict:
    """BUY / SELL / HOLD / WATCH lists from the persisted dynamic states (ideas_state.py).
    mode=validated (default): only decisions validated out-of-sample at `horizon`; mode=experimental: every
    rule-based state (labelled). `include_shadow` is the pre-0.13 name of mode=experimental."""
    from .ideas_state import ALL_HORIZON, EXPERIMENTAL, VALIDATED
    from .portfolio import positions
    horizon = horizon if horizon in HORIZONS else "5"
    mode = mode or (EXPERIMENTAL if include_shadow else VALIDATED)
    val = validation(conn)
    pf = positions(conn)
    held = {p["symbol"]: p for p in pf["positions"] if p["held"]}
    key_h = ALL_HORIZON if mode == EXPERIMENTAL else horizon
    none = "no intraday validation yet" if horizon == "intraday" else "INSUFFICIENT EVIDENCE (no backtest result yet)"
    status = {d: (val["by"].get(_vk(d, horizon)) or {"verdict": none, "validated": False})
              for d in ("buy", "sell", "hold", "watch")}
    out = {"buy": [], "sell": [], "hold": [], "watch": [], "buy_watch": [], "sell_watch": []}
    rows = conn.execute("SELECT * FROM idea_states WHERE mode=? AND horizon=?", (mode, key_h)).fetchall()
    if mode == VALIDATED and horizon == "intraday":
        rows = []
    for r in rows:
        x = json.loads(r["row_json"])
        x.update(first_detected=r["first_detected"], last_evaluated=r["last_evaluated"],
                 last_updated=r["last_updated"], valid_until=r["valid_until"],
                 official=(mode == VALIDATED) or bool(status[r["state"].lower()].get("validated")),
                 pending_exit=r["pending_exit"])
        p = held.get(r["symbol"])
        if p and r["state"] in ("SELL", "HOLD"):
            x.update(shares=p["shares"], avg_cost=p["avg_cost"], unrealised=p["unrealised"], unrealised_pct=p["unrealised_pct"])
        if r["state"] == "SELL":
            x["priority"] = SELL_PRIORITY.get(r["action"] or "", 0)
        x.setdefault("expected_net_return", None); x.setdefault("win_rate", None)
        sell_side = r["state"] == "SELL" or r["action"] == "SELL WATCH"
        est = x.get("srtc") if sell_side else x.get("brtc")
        x["ratio"] = est if est is not None else x.get("relative_trade_count")
        x["ratio_kind"] = ("sell trades (est.)" if sell_side else "buy trades (est.)") if est is not None else "all trades"
        out[r["state"].lower()].append(x)
        if r["state"] == "WATCH":
            out["sell_watch" if r["action"] == "SELL WATCH" else "buy_watch"].append(x)
    exp_counts = {s.lower(): n for s, n in conn.execute(
        "SELECT state, COUNT(*) FROM idea_states WHERE mode=? AND horizon=? GROUP BY state", (EXPERIMENTAL, ALL_HORIZON))}
    res = {"session_date": conn.execute("SELECT MAX(session_date) FROM signal_states").fetchone()[0],
           "decision_version": DECISION_VERSION, "horizon": horizon, "mode": mode,
           "version": int(kv_get(conn, "ideas.version") or "0"), "evaluated_at": kv_get(conn, "ideas.evaluated_at"),
           "validation": {"backtest_run": val["run_id"], "as_of": val["as_of"], "status": status},
           "costs": round_trip_cost(),
           "portfolio": {"held": len(held), "stale": pf["stale"], "confirmed_at": pf["confirmed_at"]},
           "sort_options": {d: sort_options(val, d.split("_")[-1] if d != "watch" else d, horizon) for d in
                            ("buy", "sell", "hold", "watch", "buy_watch", "sell_watch")},
           "counts": {d: len(v) for d, v in out.items()},
           "official_counts": {d: (len(out[d]) if mode == VALIDATED else 0) for d in out},
           "shadow_counts": {d: max(exp_counts.get(d, 0) - (len(out[d]) if mode == VALIDATED else 0), 0)
                             if mode == VALIDATED else exp_counts.get(d, 0) for d in out},
           "sort_applied": {},
           "note": ("Each symbol has exactly one state per mode and horizon; states update automatically after "
                    "every evaluation. Validated = proven out-of-sample at this horizon; experimental = rule-based, "
                    "not validated. Delayed SIP data (not realtime). Not a trading instruction.")}
    if res["evaluated_at"] is None:
        res["empty_reason"] = "no evaluation yet (runs after each scan and portfolio change)"
    for d, lst in out.items():
        opts = {o["key"]: o for o in res["sort_options"][d]}
        dflt = "trade_ratio"
        sk = sort if (sort in opts and opts[sort]["enabled"]) else dflt
        res["sort_applied"][d] = sk
        lst.sort(key=_sort_key(sk, d))
        for i, x in enumerate(lst, 1):
            x["rank"] = i
        res[d] = lst if not limit else lst[:limit]
    if pf["stale"] and held:
        res["portfolio"]["warning"] = "holdings not confirmed recently: SELL/HOLD are paused until you import or confirm"
    return res


def _flow_metrics(conn, symbol: str):
    try:
        from .flow import metrics
        return metrics(conn, symbol)
    except Exception:  # noqa: BLE001
        return None


def ideas_version(conn) -> dict:
    return {"version": int(kv_get(conn, "ideas.version") or "0"), "evaluated_at": kv_get(conn, "ideas.evaluated_at"),
            "trigger": kv_get(conn, "ideas.evaluated_trigger"), "portfolio_confirmed_at": kv_get(conn, "portfolio.confirmed_at")}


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
            return (pri, x.get("stage_rank") if x.get("stage_rank") is not None else 9, x.get("signal_age_sessions") or 0,
                    x["symbol"])
        if s == "trade_ratio":
            return (0, -(x["ratio"] if x.get("ratio") is not None else -big), x["symbol"])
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
    from .ideas_state import ALL_HORIZON, EXPERIMENTAL, VALIDATED, history
    pf = positions(conn)
    p = next((x for x in pf["positions"] if x["symbol"] == symbol and x["held"]), None)
    owned = p is not None and not pf["stale"]
    cur = conn.execute("SELECT * FROM idea_states WHERE mode=? AND horizon=? AND symbol=?",
                       (EXPERIMENTAL, ALL_HORIZON, symbol)).fetchone()
    vrow = conn.execute("SELECT 1 FROM idea_states WHERE mode=? AND horizon=? AND symbol=?",
                        (VALIDATED, horizon, symbol)).fetchone()
    dec = cur["state"] if cur else None
    curd = json.loads(cur["row_json"]) if cur else {}
    ev = {"action": cur["action"], "why": curd.get("reasons", [])} if cur else None
    val = validation(conn)
    vk = (dec or "buy").lower()
    v = val["by"].get(_vk(vk, horizon)) or {"verdict": "no intraday validation yet" if horizon == "intraday"
                                             else "INSUFFICIENT EVIDENCE (no backtest result yet)", "validated": False}
    price, a14 = f.get("price"), fl.get("atr14")
    inv = sd.get("invalidation_level")
    stop = inv if (inv and price and inv < price) else ((price - 1.5 * a14) if (price and a14) else None)
    risk_ps = (price - stop) if (price and stop) else None
    targets = ([{"label": f"{k}R scenario", "price": round(price + k * risk_ps, 4)} for k in (1, 2, 3)]
               if (risk_ps and risk_ps > 0 and dec in ("BUY", "HOLD")) else [])
    stage = STAGE.get(st, (None, None))[1]
    return {
        "symbol": symbol, "session_date": r["session_date"], "decision": dec,
        "action": (ev or {}).get("action"), "official": vrow is not None,
        "state_info": ({k: cur[k] for k in ("first_detected", "last_evaluated", "last_updated", "valid_until",
                                            "data_through", "pending_exit", "manual_watch")} if cur else None),
        "history": history(conn, symbol, 50),
        "flow": _flow_metrics(conn, symbol),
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
                   "reward_risk": 2.0 if targets else None,
                   "note": "References from ATR and recent levels, not forecasts. Targets are scenarios, never certain."},
        "costs": round_trip_cost(), "fee_assumptions": fee_assumptions(),
        "data": {"source": "Alpaca SIP (delayed >= 20 min; historical endpoint)", "data_through": r["data_through"],
                 "coverage": r["coverage"], "unavailable": sd.get("unavailable_data", [])},
        "charts": {"bars": f"/api/symbols/{symbol}/bars?timeframe=1Day&limit=60",
                   "note": "bars include executed trade_count per bar"},
    }
