"""Dynamic Trade Ideas state engine (v0.13.0, STRATEGY_VERSION "s1"). See docs/SIGNAL_STATE_MANAGEMENT.md.

Every evaluation (daily scan, each intraday run, every portfolio change) recomputes the target state of each
symbol and applies the differences to `idea_states` in ONE transaction:
- exclusive: the primary key (mode, horizon, symbol) allows exactly one of BUY / SELL / HOLD / WATCH;
- hysteresis: entering BUY uses the strict rule (decisions.buy_rule); staying uses the looser keep rule, and a
  soft exit needs EXIT_CONFIRMATIONS consecutive evaluations on distinct data. Hard invalidation (failed setup,
  bearish state, risk >= 60, poor coverage, intraday close below the invalidation level) and every SELL apply
  immediately — risk is never delayed by a cooldown;
- ownership: SELL/HOLD only for confirmed holdings (portfolio.py); a fully sold position leaves SELL/HOLD at once;
- manual WATCH (the watchlist) is a preference that is never deleted; it shows as WATCH whenever the symbol is
  neither BUY nor owned, with a stale-data note when its data is old;
- every change is recorded in `idea_transitions` (history for the timeline and the backtest) and notable ones
  create one `idea` alert (deduplicated per transition and data timestamp; unchanged states never re-alert).
Experimental mode holds all rule-based states; validated mode (per horizon) holds only states whose decision is
validated out-of-sample at that horizon. Nothing here places orders.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from . import decisions as dz
from .db import iso, kv_get, kv_set, parse_iso, transaction, utcnow

STRATEGY_VERSION = "s1"
EXPERIMENTAL, VALIDATED = "experimental", "validated"
ALL_HORIZON = "*"
VALIDATED_HORIZONS = ("1", "3", "5", "10", "20")
EXIT_CONFIRMATIONS = 2          # soft exits (BUY->WATCH, WATCH->none, HOLD->none) need 2 evaluations on new data
STALE_DATA_DAYS = 5             # calendar days since the symbol's data: automatic states are removed
VALID_SESSIONS = 2              # valid_until = data time + 2 calendar days per session (approximate, informative)
STRENGTH_ALERT_DELTA = 15.0     # same state, strength moved by >= 15 points
RETENTION_DAYS = 730            # idea_transitions older than this are deleted (bounded SQLite growth)
MAX_EXTRA_INTRADAY = 15         # holdings + BUY ideas added to intraday monitoring

NOTIFY = {("WATCH", "BUY"): "watch_to_buy", ("BUY", "WATCH"): "buy_to_watch", ("HOLD", "SELL"): "hold_to_sell",
          ("SELL", "HOLD"): "sell_to_hold", ("NONE", "BUY"): "new_buy", ("NONE", "SELL"): "holding_risk",
          ("BUY", "INVALIDATED"): "invalidated", ("HOLD", "INVALIDATED"): "invalidated",
          ("WATCH", "INVALIDATED"): "invalidated", ("BUY", "HOLD"): "buy_to_hold", ("BUY", "SELL"): "holding_risk",
          ("HOLD", "WATCH"): "sell_watch", ("WATCH", "SELL"): "holding_risk", ("WATCH", "HOLD"): "sell_to_hold"}


def _inputs(conn) -> tuple[str | None, dict]:
    """Latest stored research row per symbol (latest session first; holdings fall back to their last row)."""
    from .setups import SETUP_VERSION
    last = conn.execute("SELECT MAX(session_date) FROM signal_states WHERE setup_version=?", (SETUP_VERSION,)).fetchone()[0]
    out: dict = {}
    if last is None:
        return None, out
    q = ("SELECT s.symbol, s.session_date, s.state, s.since, s.age, s.detail_json, f.features_json, f.data_through "
         "FROM signal_states s LEFT JOIN daily_features f ON f.session_date=s.session_date AND f.symbol=s.symbol "
         "AND f.feature_version=(SELECT MAX(feature_version) FROM daily_features WHERE session_date=s.session_date "
         "AND symbol=s.symbol) WHERE s.session_date=? AND s.setup_version=?")
    for r in conn.execute(q, (last, SETUP_VERSION)):
        out[r["symbol"]] = r
    return last, out


def _fallback_row(conn, symbol: str):
    from .setups import SETUP_VERSION
    return conn.execute(
        "SELECT s.symbol, s.session_date, s.state, s.since, s.age, s.detail_json, f.features_json, f.data_through "
        "FROM signal_states s LEFT JOIN daily_features f ON f.session_date=s.session_date AND f.symbol=s.symbol "
        "WHERE s.symbol=? AND s.setup_version=? ORDER BY s.session_date DESC, f.feature_version DESC LIMIT 1",
        (symbol, SETUP_VERSION)).fetchone()


def _intraday_price(conn, symbol: str, after: str | None):
    r = conn.execute("SELECT close, ts FROM bars WHERE symbol=? AND timeframe='5Min' ORDER BY ts DESC LIMIT 1",
                     (symbol,)).fetchone()
    if r and (after is None or r["ts"] >= after):
        return r["close"], r["ts"]
    return None, None


def _row(symbol: str, r, names: dict, now: datetime) -> dict:
    det = json.loads(r["detail_json"]) if r and r["detail_json"] else {}
    f = json.loads(r["features_json"]) if r and r["features_json"] else {}
    sc = det.get("scores") or {}
    dt = r["data_through"] if r else None
    delay = (now - parse_iso(dt)).total_seconds() / 60 if dt else None
    return {"symbol": symbol, "name": names.get(symbol), "research_state": r["state"] if r else None,
            "since": r["since"] if r else None, "signal_age_sessions": r["age"] if r else None,
            "price": f.get("price"), "change_pct": f.get("change_pct"), "strength": sc.get("strength"),
            "bullish": sc.get("bullish"), "bearish": sc.get("bearish"), "risk": sc.get("risk"),
            "risk_level": dz._risk_level(sc.get("risk")), "relative_trade_count": f.get("relative_trade_count"),
            "trade_count_accel": f.get("trade_count_accel"), "rvol": f.get("rvol"), "roc5": f.get("roc5"),
            "close_location": f.get("close_location"), "cmf20": f.get("cmf20"),
            "data_through": dt, "data_delay_min": round(delay, 1) if delay is not None else None,
            "invalidation_level": (det.get("state") or {}).get("invalidation_level"),
            "invalidation": (det.get("state") or {}).get("invalidation"),
            "supporting": (det.get("state") or {}).get("supporting", [])[:4],
            "contradicting": (det.get("state") or {}).get("contradicting", [])[:4]}, det, f


def owned_step(prev: str, pending: int, new_data: bool, st, fl: dict, sc: dict, f: dict,
               unrealised_pct=None, broke: str | None = None) -> dict:
    """Pure transition rule for a HELD symbol. SELL is immediate; SELL -> HOLD needs positive evidence;
    HOLD -> (not evaluable) is a soft exit with EXIT_CONFIRMATIONS."""
    s = {"action": "SELL ALL", "why": [broke]} if broke else dz.sell_rule(st, fl, sc, f, unrealised_pct)
    if s:
        return {"state": "SELL", "action": s["action"], "why": s["why"], "pending": 0}
    h = dz.hold_rule(st, fl, sc, f)
    w = dz.sell_watch_rule(st, fl, sc, f)
    if w:
        return {"state": "WATCH", "action": "SELL WATCH", "why": w["why"], "pending": 0}
    if prev == "SELL":
        if h:
            return {"state": "HOLD", "action": None, "why": ["recovered: " + "; ".join(h["why"])], "pending": 0}
        return {"state": None, "action": None, "why": ["SELL signal expired, but no evidence to HOLD: not evaluable"],
                "pending": 0, "exit_kind": "NONE"}
    if h:
        return {"state": "HOLD", "action": None, "why": h["why"], "pending": 0}
    if prev == "HOLD":
        if dz.hold_keep(st, fl, sc, f):
            return {"state": "HOLD", "action": None, "why": ["holding evidence weaker but above the exit threshold"],
                    "pending": 0}
        n = pending + (1 if new_data else 0)
        if n < EXIT_CONFIRMATIONS:
            return {"state": "HOLD", "action": None, "soft": True, "pending": n,
                    "why": [f"weakening ({n}/{EXIT_CONFIRMATIONS} confirmations to exit): positive holding evidence faded"]}
    return {"state": None, "action": None, "why": ["no clear evidence either way: shown in Portfolio only"],
            "pending": 0, "exit_kind": "NONE"}


def unowned_step(prev: str, pending: int, new_data: bool, st, fl: dict, sc: dict, f: dict,
                 manual: bool = False, broke: str | None = None) -> dict:
    """Pure transition rule for a symbol that is NOT held: BUY (strict entry, looser keep, soft exit),
    WATCH (automatic potential or manual tracking), or nothing. Hard invalidation exits at once."""
    hard = dz.invalidated(st, fl, sc, f) or broke
    b = None if broke else dz.buy_rule(st, fl, sc, f)
    if b:
        return {"state": "BUY", "action": None, "why": b["why"] or [f"research state {st}"], "pending": 0,
                "stage": b["stage"], "stage_rank": b["stage_rank"]}

    def soft(keep, why):
        n = pending + (1 if new_data else 0)
        if n < EXIT_CONFIRMATIONS:
            return {"state": keep, "action": "BUY WATCH" if keep == "WATCH" else None, "soft": True, "pending": n,
                    "why": [f"weakening ({n}/{EXIT_CONFIRMATIONS} confirmations to exit): {why}"]}
        return None

    if prev == "BUY" and not hard:
        if dz.buy_keep(st, fl, sc, f):
            return {"state": "BUY", "why": ["BUY evidence weaker but above the exit threshold"], "pending": 0}
        k = soft("BUY", "BUY conditions no longer fully met")
        if k:
            return k
    w = dz.watch_rule(st, fl, sc, f)
    if w:
        return {"state": "WATCH", "action": "BUY WATCH", "why": w["why"], "pending": 0}
    if manual:
        return {"state": "WATCH", "action": "BUY WATCH", "why": ["manually tracked (no automatic signal)"], "pending": 0}
    if prev == "WATCH" and not hard:
        k = soft("WATCH", "potential faded")
        if k:
            return k
    if hard and prev != "NONE":
        return {"state": None, "why": [hard], "pending": 0, "exit_kind": "INVALIDATED"}
    return {"state": None, "why": ["conditions no longer met"] if prev != "NONE" else [], "pending": 0,
            "exit_kind": "NONE"}


def merged_inputs(r) -> tuple:
    det = json.loads(r["detail_json"]) if r and r["detail_json"] else {}
    f = json.loads(r["features_json"]) if r and r["features_json"] else {}
    return det, det.get("flags") or {}, det.get("scores") or {}, (r["state"] if r else None), f


def _flow(conn, symbol: str, session_date: str | None) -> dict | None:
    """Latest aggressor-side ratios (flow.py) when they belong to the current or a later session."""
    try:
        from .flow import metrics
        m = metrics(conn, symbol)
    except Exception:  # noqa: BLE001 - table absent on old schema
        return None
    if not m or (session_date and m["session_date"] < session_date):
        return None
    return m


def _decide(cur, r, pos, manual: bool, portfolio_ok: bool, now: datetime, conn) -> dict:
    """Target for one symbol in experimental mode, applying hysteresis to the current stored state `cur`."""
    prev = cur["state"] if cur else "NONE"
    det, fl, sc, st, f = merged_inputs(r)
    dt = r["data_through"] if r else None
    owned = pos is not None and portfolio_ok
    stale = dt is None or (now - parse_iso(dt)) > timedelta(days=STALE_DATA_DAYS)
    res = {"state": None, "action": None, "why": [], "exit_kind": "NONE", "soft": False, "owned": owned,
           "held": pos is not None, "stale": stale, "manual": manual}
    if pos is not None and not portfolio_ok:
        res["why"] = ["holding not confirmed recently: SELL/HOLD paused"]
        return res
    if stale:
        res.update(exit_kind="EXPIRED", why=["market data too old to evaluate"])
        if manual and not owned:
            res.update(state="WATCH", action="BUY WATCH", why=["manually tracked; data too old to evaluate"])
        return res
    px, _ = _intraday_price(conn, r["symbol"], dt)
    inv_level = (det.get("state") or {}).get("invalidation_level")
    broke = (f"delayed intraday price {px:.2f} below invalidation level {inv_level:.2f}"
             if (px is not None and inv_level and px < inv_level) else None)
    fm = _flow(conn, r["symbol"], r["session_date"]) if r is not None else None
    if fm:
        f = {**f, "brtc": fm.get("brtc"), "srtc": fm.get("srtc"), "flow_imbalance": fm.get("imbalance")}
    res["flow"] = fm
    pending = (cur["pending_exit"] or 0) if cur else 0
    new_data = cur is None or cur["pending_data"] != dt
    step = (owned_step(prev, pending, new_data, st, fl, sc, f, pos.get("unrealised_pct"), broke) if owned
            else unowned_step(prev, pending, new_data, st, fl, sc, f, manual, broke))
    res.update({k: v for k, v in step.items() if k in ("state", "action", "why", "pending", "soft", "exit_kind",
                                                        "stage", "stage_rank")})
    res["action"] = step.get("action")
    return res


def evaluate(conn, now: datetime | None = None, trigger: str = "scan", in_transaction: bool = False) -> dict:
    """Re-evaluates every symbol and applies the changes atomically. Safe to call repeatedly (idempotent)."""
    if in_transaction:
        return _evaluate(conn, now or utcnow(), trigger)
    with transaction(conn):
        return _evaluate(conn, now or utcnow(), trigger)


def _evaluate(conn, now: datetime, trigger: str) -> dict:
    from .portfolio import positions
    last, inputs = _inputs(conn)
    pf = positions(conn, now)
    portfolio_ok = not pf["stale"]
    held = {p["symbol"]: p for p in pf["positions"] if p["held"] and p.get("scanner_coverage", True)}
    manual = {r[0] for r in conn.execute("SELECT symbol FROM watchlist")}
    names = {r[0]: r[1] for r in conn.execute("SELECT symbol, name FROM symbols")}
    current = {r["symbol"]: r for r in conn.execute(
        "SELECT * FROM idea_states WHERE mode=? AND horizon=?", (EXPERIMENTAL, ALL_HORIZON))}
    symbols = set(inputs) | set(held) | manual | set(current)
    val = dz.validation(conn)
    cost = dz.round_trip_cost()["round_trip_pct"]
    ts = iso(now)
    targets: dict = {}
    for sym in sorted(symbols):
        r = inputs.get(sym) or _fallback_row(conn, sym)
        if r is None and sym not in manual:
            targets[sym] = None
            continue
        d = _decide(current.get(sym), r, held.get(sym), sym in manual, portfolio_ok, now, conn)
        row, det, f = _row(sym, r, names, now)
        targets[sym] = (d, row)
    changes = {"transitions": 0, "alerts": 0}
    for mode, horizons in ((EXPERIMENTAL, (ALL_HORIZON,)), (VALIDATED, VALIDATED_HORIZONS)):
        for h in horizons:
            cur = current if mode == EXPERIMENTAL else {r["symbol"]: r for r in conn.execute(
                "SELECT * FROM idea_states WHERE mode=? AND horizon=?", (mode, h))}
            for sym in sorted(set(cur) | set(targets)):
                t = targets.get(sym)
                d, row = (t if t else (None, None))
                state = d["state"] if d else None
                validated = False
                if d and state and mode == EXPERIMENTAL:      # experimental row: is this decision validated anywhere?
                    validated = any((val["by"].get(f"{state.lower()}|{x}") or {}).get("validated") for x in VALIDATED_HORIZONS)
                if d and state and mode == VALIDATED:
                    v = val["by"].get(f"{state.lower()}|{h}") or {}
                    validated = bool(v.get("validated"))
                    if not validated:
                        state = None
                    else:
                        stats = v.get("stats") or {}
                        row = {**row, "expected_net_return": (stats["mean_net"] - cost) if stats.get("mean_net") is not None else None,
                               "win_rate": stats.get("win_rate"), "win_rate_ci95": stats.get("win_rate_ci95")}
                _apply(conn, mode, h, sym, cur.get(sym), d, row, state, now, ts, trigger, validated, changes, val)
    conn.execute("DELETE FROM idea_transitions WHERE at < ?", (iso(now - timedelta(days=RETENTION_DAYS)),))
    if changes["transitions"]:
        kv_set(conn, "ideas.version", str(int(kv_get(conn, "ideas.version") or "0") + 1))
    kv_set(conn, "ideas.evaluated_at", ts)
    kv_set(conn, "ideas.evaluated_trigger", trigger)
    counts = {s: n for s, n in conn.execute(
        "SELECT state, COUNT(*) FROM idea_states WHERE mode=? AND horizon=? GROUP BY state", (EXPERIMENTAL, ALL_HORIZON))}
    return {"session_date": last, "evaluated_at": ts, "trigger": trigger, "counts": counts, **changes}


def _apply(conn, mode, h, sym, cur, d, row, state, now, ts, trigger, validated, changes, val):
    prev = cur["state"] if cur else "NONE"
    if state is None:
        if cur is None:
            return
        conn.execute("DELETE FROM idea_states WHERE mode=? AND horizon=? AND symbol=?", (mode, h, sym))
        kind = "POSITION CLOSED" if (prev in ("HOLD", "SELL") and (d is None or not d["held"])) else (
            d["exit_kind"] if d else "NONE")
        _transition(conn, mode, h, sym, prev, kind, None, row or json.loads(cur["row_json"]), cur["strength"],
                    None, d["why"] if d else ["no longer evaluated"], d, ts, trigger, validated, changes)
        return
    reasons = d["why"]
    action = d.get("action")
    if prev in ("HOLD", "SELL") and not d["held"] and state not in ("HOLD", "SELL"):
        # sold out: close the position in the history first, then the symbol may re-enter as BUY/WATCH
        _transition(conn, mode, h, sym, prev, "POSITION CLOSED", None, row, cur["strength"], None,
                    ["position fully sold (portfolio)"], d, ts, trigger, validated, changes)
        conn.execute("DELETE FROM idea_states WHERE mode=? AND horizon=? AND symbol=?", (mode, h, sym))
        cur, prev = None, "NONE"
    fm = d.get("flow") or {}
    row = {**row, **{k: fm.get(k) for k in ("brtc", "srtc", "buy_pct", "sell_pct", "unknown_pct", "imbalance",
                                           "baseline_sessions", "classification_coverage", "quote_coverage")},
           "flow_method": fm.get("method"), "flow_through": fm.get("through")}
    full = {**row, "decision": state, "action": action, "reasons": reasons, "owned": d["owned"],
            "manual_watch": d["manual"], "data_stale": d["stale"], "stage": d.get("stage"),
            "stage_rank": d.get("stage_rank"), "validated": validated, "mode": mode,
            "one_line": dz._one_line({"BUY": "buy", "SELL": "sell", "HOLD": "hold", "WATCH": "buy"}[state],
                                     row.get("research_state"), reasons).replace(
                                         "Possible entry", "Watching" if state == "WATCH" else "Possible entry")}
    pending = d.get("pending", 0) if d.get("soft") else 0
    pdata = row.get("data_through") if d.get("soft") else None
    dt = row.get("data_through")
    valid_until = iso(parse_iso(dt) + timedelta(days=2 * VALID_SESSIONS)) if dt else None
    same = cur is not None and prev == state and (cur["action"] or None) == (action or None)
    first = cur["first_detected"] if same else ts
    changed = (not same) or cur["row_json"] != json.dumps(full, sort_keys=True, default=str)
    conn.execute(
        "INSERT INTO idea_states(mode,horizon,symbol,state,action,first_detected,last_evaluated,last_updated,valid_until,"
        "data_through,strength,risk,price,reason,pending_exit,pending_data,manual_watch,row_json) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(mode,horizon,symbol) DO UPDATE SET "
        "state=excluded.state, action=excluded.action, first_detected=excluded.first_detected, "
        "last_evaluated=excluded.last_evaluated, last_updated=CASE WHEN ? THEN excluded.last_updated ELSE "
        "idea_states.last_updated END, valid_until=excluded.valid_until, data_through=excluded.data_through, "
        "strength=excluded.strength, risk=excluded.risk, price=excluded.price, reason=excluded.reason, "
        "pending_exit=excluded.pending_exit, pending_data=excluded.pending_data, manual_watch=excluded.manual_watch, "
        "row_json=excluded.row_json",
        (mode, h, sym, state, action, first, ts, ts, valid_until, dt, _strength(full, state), full.get("risk"),
         full.get("price"), "; ".join(reasons), pending, pdata, int(d["manual"]),
         json.dumps(full, sort_keys=True, default=str), int(changed)))
    if not same:
        _transition(conn, mode, h, sym, prev, state, action, full, cur["strength"] if cur else None,
                    _strength(full, state), reasons, d, ts, trigger, validated, changes)
    elif (mode == EXPERIMENTAL and cur["strength"] is not None and _strength(full, state) is not None
          and abs(_strength(full, state) - cur["strength"]) >= STRENGTH_ALERT_DELTA and cur["data_through"] != dt):
        _alert(conn, sym, prev, state, action, full, reasons, ts, "strength_change", validated, changes,
               prev_strength=cur["strength"])


def _strength(row: dict, state: str | None):
    return row.get("bearish") if state == "SELL" else row.get("bullish")


def _transition(conn, mode, h, sym, prev, new, action, row, prev_score, new_score, why, d, ts, trigger, validated, changes):
    owned = bool(d and d["owned"])
    conn.execute(
        "INSERT INTO idea_transitions(at,symbol,mode,horizon,prev_state,new_state,action,data_through,price,prev_score,"
        "new_score,risk,reason,evidence_json,owned,validated,strategy_version,trigger) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (ts, sym, mode, h, prev, new, action, row.get("data_through"), row.get("price"), prev_score, new_score,
         row.get("risk"), "; ".join(why), json.dumps({"supporting": row.get("supporting", []),
                                                       "contradicting": row.get("contradicting", []),
                                                       "data_delay_min": row.get("data_delay_min"),
                                                       "data_source": "Alpaca SIP (delayed)"}),
         int(owned), int(validated), dz.DECISION_VERSION + "/" + STRATEGY_VERSION, trigger))
    changes["transitions"] += 1
    if mode == EXPERIMENTAL:
        key = NOTIFY.get((prev, new)) or ("position_closed" if new == "POSITION CLOSED" else None)
        if key:
            _alert(conn, sym, prev, new, action, row, why, ts, key, validated, changes)


def _alert(conn, sym, prev, new, action, row, why, ts, kind, validated, changes, prev_strength=None):
    details = {"transition": kind, "previous": prev, "new": new, "action": action, "price": row.get("price"),
               "strength": _strength(row, new), "previous_strength": prev_strength, "risk": row.get("risk"),
               "risk_level": row.get("risk_level"), "reason": "; ".join(why)[:300], "data_through": row.get("data_through"),
               "data_delay_min": row.get("data_delay_min"), "mode": EXPERIMENTAL,
               "validated": bool(row.get("validated")), "owned": bool(row.get("owned"))}
    dedupe = f"idea|{sym}|{prev}>{new}|{action or ''}|{kind}|{row.get('data_through')}"
    cur = conn.execute(
        "INSERT OR IGNORE INTO alerts(created_at,symbol,kind,session_date,bar_ts,score,feed,realtime,quality,suppressed,"
        "details_json,dedupe_key) VALUES(?,?,?,?,?,?,?,0,'normal',0,?,?)",
        (ts, sym, "idea", (row.get("data_through") or ts)[:10], row.get("data_through") or ts, _strength(row, new),
         "sip", json.dumps(details, sort_keys=True), dedupe))
    changes["alerts"] += cur.rowcount


def extra_intraday_symbols(conn) -> list[tuple[str, str]]:
    """Holdings first, then current BUY ideas: monitored intraday on top of the daily top-N (prioritised)."""
    rows = conn.execute(
        "SELECT symbol, state FROM idea_states WHERE mode=? AND horizon=? AND state IN ('SELL','HOLD','BUY') "
        "ORDER BY CASE state WHEN 'SELL' THEN 0 WHEN 'HOLD' THEN 1 ELSE 2 END, strength DESC",
        (EXPERIMENTAL, ALL_HORIZON)).fetchall()
    return [(r["symbol"], "holding" if r["state"] != "BUY" else "BUY idea") for r in rows][:MAX_EXTRA_INTRADAY]


def history(conn, symbol: str, limit: int = 100) -> list[dict]:
    rows = conn.execute("SELECT at, prev_state, new_state, action, mode, horizon, price, prev_score, new_score, risk, "
                        "reason, data_through, owned, validated, trigger, evidence_json FROM idea_transitions "
                        "WHERE symbol=? ORDER BY at DESC, id DESC LIMIT ?", (symbol, limit)).fetchall()
    return [{**{k: r[k] for k in r.keys() if k != "evidence_json"}, "evidence": json.loads(r["evidence_json"])}
            for r in rows]
