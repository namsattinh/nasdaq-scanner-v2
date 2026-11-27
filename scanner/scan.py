"""Daily candidate scan, global eligibility, intraday top-N metrics, alert generation."""
from __future__ import annotations

import json
import sqlite3
from itertools import groupby
from datetime import date, datetime, timedelta

from . import indicators as ind
from . import setups
from . import signals as sig
from .collector import completed_end
from .db import iso, kv_get, kv_set, parse_iso, transaction
from .market_calendar import MarketCalendar, slot_of

INTRADAY_SPIKE_LOOKBACK = 12


def is_eligible(is_common: bool, price: float | None, avg20: float | None, elig) -> bool:
    """Shared global eligibility: common stock, price >= 1, avg20 volume >= 100k."""
    return bool(is_common) and price is not None and price >= elig.price_min \
        and avg20 is not None and avg20 >= elig.avg20_volume_min


def is_candidate(m: dict, th) -> bool:
    """Daily candidate filters (narrower than eligibility)."""
    return (
        m["price"] is not None and th.price_min <= m["price"] <= th.price_max
        and m["volume"] is not None and m["volume"] >= th.volume_min
        and m["rvol"] is not None and m["rvol"] >= th.rvol_min
        and m["change_pct"] is not None and abs(m["change_pct"]) >= th.abs_move_min
        and m["avg20_volume"] is not None and m["avg20_volume"] >= th.avg20_volume_min
    )


def rank_key(m: dict):
    """Rank: RVOL desc, then |move| desc, then symbol (deterministic)."""
    return (-m["rvol"], -abs(m["change_pct"]), m["symbol"])


def _to_bar(r) -> ind.Bar:
    keys = r.keys() if hasattr(r, "keys") else ()
    return ind.Bar(r["ts"], r["open"], r["high"], r["low"], r["close"], r["volume"],
                   r["vwap"] if "vwap" in keys else None, r["trade_count"] if "trade_count" in keys else None)


def daily_metrics(conn: sqlite3.Connection, cal: MarketCalendar, d: date, th) -> list[dict]:
    prior = cal.previous_sessions(d, th.baseline_sessions)
    window = [s.isoformat() for s in prior] + [d.isoformat()]
    # Stream rows symbol by symbol (low memory: only one symbol's ~21 bars are held at a time).
    cursor = conn.execute(
        """SELECT b.*, s.is_common FROM bars b JOIN symbols s ON s.symbol=b.symbol
           WHERE b.timeframe='1Day' AND b.session_date BETWEEN ? AND ? AND s.active=1
           ORDER BY b.symbol, b.ts""", (window[0], window[-1]))
    out = []
    for sym, group in groupby(cursor, key=lambda r: r["symbol"]):
        bars = {}
        is_common = False
        for r in group:
            bars[r["session_date"]] = r
            is_common = bool(r["is_common"])
        m = metrics_for_session(sym, is_common, bars, window, th)
        if m is not None:
            out.append(m)
    return out


def metrics_for_session(sym: str, is_common: bool, bars: dict, window: list[str], th,
                        with_flow: bool = True, with_signals: bool = True) -> dict | None:
    """Daily metrics of one symbol for session window[-1], using ONLY bars inside `window`
    (the session itself + its baseline sessions): no look-ahead. Shared by the live scan and evaluation."""
    cur = bars.get(window[-1])
    if cur is None:
        return None
    prior_rows = [bars[s] for s in window[:-1] if s in bars]
    complete = len(prior_rows) == th.baseline_sessions  # missing session => baseline unavailable
    prior_vol = [r["volume"] for r in prior_rows] if complete else []
    prev = bars.get(window[-2])
    m = {
        "symbol": sym, "is_common": is_common, "session_date": window[-1],
        "price": cur["close"], "volume": cur["volume"],
        "rvol": ind.daily_rvol(cur["volume"], prior_vol, th.baseline_sessions),
        "avg20_volume": ind.avg_volume(prior_vol, th.baseline_sessions),
        "change_pct": ind.pct_change(cur["close"], prev["close"] if prev else None),
        "close_location": ind.close_location(cur["high"], cur["low"], cur["close"]),
        "feed": cur["feed"],
    }
    if with_flow:
        seq = [_to_bar(r) for r in prior_rows] + [_to_bar(cur)]
        m["cmf20"] = ind.cmf(seq, 20) if complete else None
        m["mfi14"] = ind.mfi(seq, 14)
    if with_signals:
        seq = [_to_bar(r) for r in prior_rows] + [_to_bar(cur)]
        m["signals"] = sig.daily_signals(seq, complete)
        m["score"] = sig.score(m["rvol"], m["change_pct"], m["close_location"], m["signals"])
        # Experimental research layer (R2): flags, separate bullish/bearish/risk scores, state (no previous state here).
        m["setup"] = setups.analyse(seq, m)
    return m


def run_daily_scan(conn: sqlite3.Connection, cal: MarketCalendar, settings, now: datetime,
                   session: date | None = None) -> dict:
    end = completed_end(now, settings.feed_delay_minutes)
    d = session or cal.last_completed_session(end)
    sess = cal.session(d)
    if sess is None or sess.close_utc > end:
        raise ValueError(f"session {d} is not a completed session; unfinished daily bars are excluded")
    th, el = settings.thresholds, settings.eligibility
    metrics = daily_metrics(conn, cal, d, th)
    for m in metrics:
        m["eligible"] = is_eligible(m["is_common"], m["price"], m["avg20_volume"], el)
        m["candidate"] = m["eligible"] and is_candidate(m, th)
    _apply_previous_states(conn, cal, metrics, d)
    cands = sorted((m for m in metrics if m["candidate"]), key=rank_key)
    for i, m in enumerate(cands, 1):
        m["rank"] = i
    # Also persist the top 100 eligible by RVOL and the top 200 eligible by composite score (bounded storage).
    others = sorted((m for m in metrics if m["eligible"] and not m["candidate"] and m["rvol"] is not None),
                    key=lambda m: (-m["rvol"], m["symbol"]))[:100]
    seen = {m["symbol"] for m in cands} | {m["symbol"] for m in others}
    by_score = sorted((m for m in metrics if m["eligible"] and m["symbol"] not in seen
                       and m["score"]["score"] is not None),
                      key=lambda m: (-m["score"]["score"], m["symbol"]))[:200]
    others += by_score
    run_id = f"daily-{d.isoformat()}"
    feeds = sorted({m["feed"] for m in metrics}) or [settings.feed]
    stats = {"symbols_with_bar": len(metrics), "eligible": sum(m["eligible"] for m in metrics),
             "candidates": len(cands), "baseline_unavailable": sum(m["rvol"] is None for m in metrics)}
    with transaction(conn):
        conn.execute("DELETE FROM scan_results WHERE run_id=?", (run_id,))
        conn.execute(
            """INSERT INTO scan_runs(run_id,kind,session_date,started_at,finished_at,status,feed,realtime,data_through,stats_json)
               VALUES(?,?,?,?,?,?,?,0,?,?) ON CONFLICT(run_id) DO UPDATE SET finished_at=excluded.finished_at,
               status=excluded.status, feed=excluded.feed, data_through=excluded.data_through, stats_json=excluded.stats_json""",
            (run_id, "daily", d.isoformat(), iso(now), iso(now), "ok", ",".join(feeds), iso(sess.close_utc),
             json.dumps(stats)))
        for m in cands + others:
            conn.execute(
                """INSERT INTO scan_results(run_id,symbol,rank,is_candidate,eligible,price,volume,rvol,change_pct,avg20_volume,metrics_json)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (run_id, m["symbol"], m.get("rank"), int(m["candidate"]), int(m["eligible"]), m["price"],
                 m["volume"], m["rvol"], m["change_pct"], m["avg20_volume"],
                 json.dumps({k: m.get(k) for k in ("close_location", "cmf20", "mfi14", "signals", "score", "setup")})))
        for m in cands:
            insert_alert(conn, now, m["symbol"], "daily_candidate", d.isoformat(), iso(sess.close_utc),
                         m["rvol"], m["feed"], {"rank": m["rank"], "rvol": m["rvol"], "change_pct": m["change_pct"],
                                                "price": m["price"], "volume": m["volume"]})
        stats["features_written"] = write_daily_features(conn, metrics, d.isoformat(), iso(now), iso(sess.close_utc))
        stats["states"] = write_signal_states(conn, cal, metrics, d, now, sess.close_utc)
        stats["idea_alerts"] = write_idea_alerts(conn, d, now, sess.close_utc, feeds[0])
        # Intraday top-N (<=10) selection for the next session.
        conn.execute("DELETE FROM intraday_state")
        for m in cands[: settings.intraday_top_n]:
            conn.execute("INSERT INTO intraday_state(symbol,rank,session_date,selected_at,reason) VALUES(?,?,?,?,?)",
                         (m["symbol"], m["rank"], d.isoformat(), iso(now), "daily candidate rank"))
    return {"run_id": run_id, "session_date": d.isoformat(), **stats,
            "top": [m["symbol"] for m in cands[: settings.intraday_top_n]]}


FEATURE_VERSION = "2"     # v2 (v0.13.0): + executed-trade-count features
_FEATURE_KEYS = ("price", "volume", "rvol", "avg20_volume", "change_pct", "close_location", "cmf20", "mfi14")
_SIGNAL_KEYS = ("gap_pct", "atr14_pct", "volume_z", "volume_acceleration", "avg20_dollar_volume", "breakout_up",
                "breakout_down", "trend_vs_sma20", "roc5", "price_acceleration", "consolidation_range_atr",
                "consolidating", "unusual_volume", "extension_atr", "extension_atr_prev", "overextended_up",
                "overextended_down", "trades", "relative_trade_count", "trade_count_z", "trade_count_accel",
                "avg_trade_size", "relative_trade_size")


def _compact(v):
    if isinstance(v, float):
        return float(f"{v:.6g}")              # 6 significant digits: exact enough, ~40 % smaller rows
    return v


def write_daily_features(conn, metrics: list[dict], session_date: str, computed_at: str, data_through: str) -> int:
    """Point-in-time snapshot of every ELIGIBLE symbol's daily features (v0.11.0, table daily_features).
    INSERT OR IGNORE: the first computation for (session, symbol, feature_version) is kept as the record;
    a later re-scan never rewrites history. Missing values stay null (never 0)."""
    from .signals import SCORE_VERSION
    n = 0
    for m in metrics:
        if not m.get("eligible"):
            continue
        s = m.get("signals") or {}
        sc = m.get("score") or {}
        feats = {k: _compact(m.get(k)) for k in _FEATURE_KEYS}
        feats.update({k: _compact(s.get(k)) for k in _SIGNAL_KEYS})
        feats["score"] = _compact(sc.get("score"))
        feats["direction"] = sc.get("direction")
        feats["components"] = {k: _compact(v) for k, v in (sc.get("components") or {}).items()}
        cur = conn.execute(
            "INSERT OR IGNORE INTO daily_features(session_date,symbol,feature_version,score_version,computed_at,"
            "data_through,coverage,candidate,features_json) VALUES(?,?,?,?,?,?,?,?,?)",
            (session_date, m["symbol"], FEATURE_VERSION, SCORE_VERSION, computed_at, data_through,
             sc.get("coverage"), int(bool(m.get("candidate"))), json.dumps(feats, separators=(",", ":"))))
        n += cur.rowcount
    return n


def _apply_previous_states(conn, cal: MarketCalendar, metrics: list[dict], d: date) -> None:
    """Re-decide each research state with the PREVIOUS session's stored state (needed for EXIT WATCH and age)."""
    prev = cal.previous_sessions(d, 1)
    if not prev:
        return
    rows = conn.execute("SELECT symbol, state, since, age FROM signal_states WHERE session_date=? AND setup_version=?",
                        (prev[0].isoformat(), setups.SETUP_VERSION)).fetchall()
    before = {r["symbol"]: r for r in rows}
    for m in metrics:
        su = m.get("setup")
        if not su:
            continue
        p = before.get(m["symbol"])
        su["state"] = setups.decide_state(m, su["flags"], su["scores"], p["state"] if p else None)
        su["_prev"] = dict(p) if p else None


def write_signal_states(conn, cal: MarketCalendar, metrics: list[dict], d: date, now: datetime, close_utc) -> dict:
    """Insert-once research state per eligible symbol + a 'setup' alert on a transition INTO an alert state.
    Returns counts per state."""
    counts: dict = {}
    for m in metrics:
        su = m.get("setup")
        if not m.get("eligible") or not su:
            continue
        stt = su["state"].get("state")
        p = su.get("_prev")
        same = p is not None and p["state"] == stt
        since = p["since"] if same else d.isoformat()
        age = (p["age"] or 0) + 1 if same else 1
        sc = su["scores"]
        detail = {"state": su["state"], "scores": sc,
                  "flags": {k: v for k, v in su["flags"].items() if v not in (None, False)}}
        cur = conn.execute(
            "INSERT OR IGNORE INTO signal_states(session_date,symbol,setup_version,state,since,age,bullish,bearish,risk,"
            "strength,computed_at,detail_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (d.isoformat(), m["symbol"], setups.SETUP_VERSION, stt, since, age, sc.get("bullish"), sc.get("bearish"),
             sc.get("risk"), sc.get("strength"), iso(now), json.dumps(detail, separators=(",", ":"), default=str)))
        if stt:
            counts[stt] = counts.get(stt, 0) + 1
        su["state"]["since"], su["state"]["age"] = since, age
        su.pop("_prev", None)
        if cur.rowcount and stt in setups.ALERT_STATES and not same:
            insert_alert(conn, now, m["symbol"], "setup", d.isoformat(), iso(close_utc), sc.get("bullish"), m["feed"],
                         {"state": stt, "previous_state": p["state"] if p else None,
                          "invalidation": su["state"].get("invalidation"),
                          "invalidation_level": su["state"].get("invalidation_level"),
                          "bullish": sc.get("bullish"), "bearish": sc.get("bearish"), "risk": sc.get("risk"),
                          "price": m["price"], "note": "research state, not a trading instruction"})
    return counts


def alert_quality(price: float | None, volume: int | None) -> str:
    if price is not None and price < 2:
        return "low_price"
    if volume is not None and volume < 5000:
        return "low_liquidity"
    return "normal"


def write_idea_alerts(conn, d: date, now: datetime, close_utc, feed: str, horizon: str = "5") -> int:
    """'idea' alert only when an OFFICIAL (validated) BUY/SELL/HOLD idea appears or changes action.
    Shadow ideas never alert. One alert per symbol per session at most (dedupe key) and only on a transition."""
    from .decisions import ideas
    r = ideas(conn, horizon=horizon, limit=None)
    prev = json.loads(kv_get(conn, "ideas.official_prev") or "{}")
    cur, n = {}, 0
    for dec in ("buy", "sell", "hold"):
        for x in r[dec]:
            label = x["decision"] + (f":{x['action']}" if x.get("action") else "")
            cur[x["symbol"]] = label
            if prev.get(x["symbol"]) != label:
                n += insert_alert(conn, now, x["symbol"], "idea", d.isoformat(), iso(close_utc), x.get("bullish"),
                                  feed, {"decision": x["decision"], "action": x.get("action"), "previous": prev.get(x["symbol"]),
                                          "horizon": horizon, "reason": x["one_line"], "price": x.get("price"),
                                          "validated": True})
    kv_set(conn, "ideas.official_prev", json.dumps(cur, sort_keys=True))
    return n


def insert_alert(conn, now: datetime, symbol: str, kind: str, session_date: str, bar_ts: str,
                 score: float | None, feed: str, details: dict, realtime: bool = False,
                 suppressed: bool = False) -> bool:
    """Idempotent (dedupe_key unique). Returns True if newly inserted. Alerts are never deleted."""
    key = f"{kind}|{symbol}|{bar_ts}"
    cur = conn.execute(
        """INSERT OR IGNORE INTO alerts(created_at,symbol,kind,session_date,bar_ts,score,feed,realtime,quality,suppressed,details_json,dedupe_key)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (iso(now), symbol, kind, session_date, bar_ts, score, feed, int(realtime),
         alert_quality(details.get("price"), details.get("volume")), int(suppressed),
         json.dumps(details, sort_keys=True), key))
    return cur.rowcount == 1


def in_cooldown(conn, symbol: str, kind: str, session_date: str, bar_ts: str, minutes: int) -> str | None:
    """bar_ts of the last SHOWN (not suppressed) alert of this kind/symbol/session within `minutes`
    before bar_ts, else None. Only earlier bars count, so re-runs of the same bar stay idempotent."""
    if minutes <= 0:
        return None
    since = iso(parse_iso(bar_ts) - timedelta(minutes=minutes))
    row = conn.execute(
        """SELECT bar_ts FROM alerts WHERE symbol=? AND kind=? AND session_date=? AND suppressed=0
           AND bar_ts>=? AND bar_ts<? ORDER BY bar_ts DESC LIMIT 1""",
        (symbol, kind, session_date, since, bar_ts)).fetchone()
    return row[0] if row else None


def _intraday_rows(conn, settings, symbol: str, end: datetime) -> list:
    """Completed 5-min bars (bar end <= end) of one symbol over the intraday cap window, oldest first."""
    since = (end - timedelta(days=settings.intraday_cap_days)).date().isoformat()
    rows = conn.execute(
        "SELECT * FROM bars WHERE symbol=? AND timeframe='5Min' AND session_date>=? ORDER BY ts",
        (symbol, since)).fetchall()
    return [r for r in rows if parse_iso(r["ts"]) + timedelta(minutes=5) <= end]


class _IntradayContext:
    """Per-symbol precomputation so that every bar of the session can be evaluated cheaply (point-in-time)."""

    def __init__(self, rows: list, settings):
        self.rows, self.settings = rows, settings
        self.bars = [_to_bar(r) for r in rows]
        self.slots = [slot_of(parse_iso(r["ts"])) for r in rows]
        self.by_slot: dict[str, list[tuple[str, int, int | None]]] = {}
        for r, sl in zip(rows, self.slots):
            self.by_slot.setdefault(sl, []).append((r["session_date"], r["volume"], r["trade_count"]))
        self.sessions = sorted({r["session_date"] for r in rows})

    def metrics_at(self, k: int, symbol: str) -> dict:
        """Metrics of bar k using ONLY bars 0..k (no look-ahead)."""
        rows, st = self.rows, self.settings
        last = rows[k]
        sd = last["session_date"]
        first = k
        while first > 0 and rows[first - 1]["session_date"] == sd:
            first -= 1
        same_session = rows[first:k + 1]
        slot = self.slots[k]
        ps = set([x for x in self.sessions if x < sd][-st.intraday_slot_lookback_sessions:])
        slot_rows = [(v, n) for (sess, v, n) in self.by_slot.get(slot, ()) if sess in ps]
        slot_hist = [v for v, _ in slot_rows]
        slot_trades = [n for _, n in slot_rows if n]
        n_now = last["trade_count"]
        prev_bars = same_session[:-1][-INTRADAY_SPIKE_LOOKBACK:]
        t15 = iso(parse_iso(last["ts"]) - timedelta(minutes=15))
        c15 = next((r["close"] for r in same_session if r["ts"] == t15), None)
        sess_bars = self.bars[first:k + 1]
        return {
            "symbol": symbol, "bar_ts": last["ts"], "session_date": sd, "slot_et": slot,
            "price": last["close"], "volume": last["volume"], "feed": last["feed"],
            "rvol_slot": ind.intraday_slot_rvol(last["volume"], slot_hist, st.intraday_slot_min_samples),
            "slot_samples": len(slot_hist),
            # Executed trades in this 5-min bar vs the same ET slot of prior sessions (>= 10 samples; else None).
            "trades": n_now,
            "rel_trade_count_slot": (n_now / (sum(slot_trades) / len(slot_trades)))
                                    if (n_now and len(slot_trades) >= st.intraday_slot_min_samples) else None,
            "spike": ind.volume_spike(last["volume"], [r["volume"] for r in prev_bars]),
            "momentum_15m": ind.momentum(last["close"], c15),
            "close_location": ind.close_location(last["high"], last["low"], last["close"]),
            # v0.11.0: money flow uses ONLY this session's bars (no overnight gap mixed in); None until enough bars.
            "cmf20": ind.cmf(sess_bars, 20), "mfi14": ind.mfi(sess_bars, 14),
            "ad_session": ind.accumulation_distribution(sess_bars),
            "vwap": sig.vwap(sess_bars),
        }


def intraday_metrics_for(conn, cal: MarketCalendar, settings, symbol: str, end: datetime) -> dict | None:
    """Metrics of the latest completed 5-min bar (kept for callers that only need the newest bar)."""
    rows = _intraday_rows(conn, settings, symbol, end)
    return _IntradayContext(rows, settings).metrics_at(len(rows) - 1, symbol) if rows else None


def latest_avg20(conn, symbol: str) -> float | None:
    rows = conn.execute("SELECT volume FROM bars WHERE symbol=? AND timeframe='1Day' ORDER BY ts DESC LIMIT 21",
                        (symbol,)).fetchall()
    # exclude most recent bar so this matches the prior-20 baseline definition
    return ind.avg_volume([r[0] for r in rows[1:]][::-1], 20)


def _alert_due(m: dict, settings) -> bool:
    return (m["eligible"] and m["rvol_slot"] is not None and m["rvol_slot"] >= settings.intraday_rvol_alert
            and (m["spike"] is None or m["spike"] >= settings.intraday_spike_alert))


def run_intraday_scan(conn: sqlite3.Connection, cal: MarketCalendar, settings, now: datetime) -> dict:
    """Evaluates EVERY completed 5-min bar of the current session that was not evaluated before
    (checkpoint kv `intraday.last_eval.<SYMBOL>`), not only the newest one: a 15-minute timer otherwise
    skips two of every three bars. Ranking/storage still describe the newest bar of each symbol.
    Alerts record detection latency (scan time minus bar end) for live validation."""
    end = completed_end(now, settings.feed_delay_minutes)
    tracked = conn.execute(
        "SELECT i.symbol, s.is_common FROM intraday_state i JOIN symbols s ON s.symbol=i.symbol ORDER BY i.rank").fetchall()
    results, evaluations, checkpoints = [], [], {}
    for r in tracked:
        sym = r["symbol"]
        rows = _intraday_rows(conn, settings, sym, end)
        if not rows:
            continue
        ctx = _IntradayContext(rows, settings)
        avg20 = latest_avg20(conn, sym)
        sd = rows[-1]["session_date"]
        done = kv_get(conn, f"intraday.last_eval.{sym}") or ""
        todo = [k for k, row in enumerate(rows) if row["session_date"] == sd and row["ts"] > done]
        if not todo or todo[-1] != len(rows) - 1:
            todo.append(len(rows) - 1)           # the newest bar is always described (ranking/storage)
        latest = None
        for k in todo:
            m = ctx.metrics_at(k, sym)
            m["avg20_volume"] = avg20
            m["price_vs_vwap"] = (m["price"] / m["vwap"] - 1) if m.get("vwap") else None
            m["eligible"] = is_eligible(r["is_common"], m["price"], avg20, settings.eligibility)
            if rows[k]["ts"] > done:
                evaluations.append(m)
            latest = m
        results.append(latest)
        checkpoints[sym] = rows[-1]["ts"]
    run_id = f"intraday-{iso(end)}"
    new_alerts = 0
    with transaction(conn):
        conn.execute(
            """INSERT INTO scan_runs(run_id,kind,session_date,started_at,finished_at,status,feed,realtime,data_through,stats_json)
               VALUES(?,?,?,?,?,?,?,0,?,?) ON CONFLICT(run_id) DO UPDATE SET finished_at=excluded.finished_at,
               stats_json=excluded.stats_json""",
            (run_id, "intraday", end.astimezone(cal_tz()).date().isoformat(), iso(now), iso(now), "ok",
             settings.feed, iso(end), json.dumps({"tracked": len(tracked), "with_data": len(results),
                                                  "bars_evaluated": len(evaluations)})))
        conn.execute("DELETE FROM scan_results WHERE run_id=?", (run_id,))
        for i, m in enumerate(sorted(results, key=lambda m: (-(m["rvol_slot"] or 0), m["symbol"])), 1):
            conn.execute(
                """INSERT INTO scan_results(run_id,symbol,rank,is_candidate,eligible,price,volume,rvol,change_pct,avg20_volume,metrics_json)
                   VALUES(?,?,?,0,?,?,?,?,?,?,?)""",
                (run_id, m["symbol"], i, int(m["eligible"]), m["price"], m["volume"], m["rvol_slot"],
                 m["momentum_15m"], m["avg20_volume"], json.dumps(m, default=str)))
        for m in sorted(evaluations, key=lambda m: (m["bar_ts"], m["symbol"])):      # chronological: cooldown order
            if not _alert_due(m, settings):
                continue
            details = {k: m[k] for k in ("price", "volume", "rvol_slot", "spike", "momentum_15m", "close_location")}
            bar_end = parse_iso(m["bar_ts"]) + timedelta(minutes=5)
            details.update(bar_end_utc=iso(bar_end), detected_at=iso(now),
                           detect_latency_s=int((now - bar_end).total_seconds()))
            prev = in_cooldown(conn, m["symbol"], "intraday_volume", m["session_date"], m["bar_ts"],
                               settings.intraday_alert_cooldown_min)
            if prev:
                details["suppressed_reason"] = f"cooldown: repeat within {settings.intraday_alert_cooldown_min} min of {prev}"
            new_alerts += insert_alert(conn, now, m["symbol"], "intraday_volume", m["session_date"], m["bar_ts"],
                                       m["rvol_slot"], m["feed"], details, suppressed=bool(prev))
        for sym, ts in checkpoints.items():
            kv_set(conn, f"intraday.last_eval.{sym}", ts)
    return {"run_id": run_id, "tracked": len(tracked), "with_data": len(results),
            "bars_evaluated": len(evaluations), "new_alerts": new_alerts}


def cal_tz():
    from .market_calendar import ET
    return ET
