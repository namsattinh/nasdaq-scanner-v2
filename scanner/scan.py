"""Daily candidate scan, global eligibility, intraday top-N metrics, alert generation."""
from __future__ import annotations

import json
import sqlite3
from itertools import groupby
from datetime import date, datetime, timedelta

from . import indicators as ind
from . import signals as sig
from .collector import completed_end
from .db import iso, parse_iso, transaction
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
    return ind.Bar(r["ts"], r["open"], r["high"], r["low"], r["close"], r["volume"])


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
                 json.dumps({k: m[k] for k in ("close_location", "cmf20", "mfi14", "signals", "score")})))
        for m in cands:
            insert_alert(conn, now, m["symbol"], "daily_candidate", d.isoformat(), iso(sess.close_utc),
                         m["rvol"], m["feed"], {"rank": m["rank"], "rvol": m["rvol"], "change_pct": m["change_pct"],
                                                "price": m["price"], "volume": m["volume"]})
        # Intraday top-N (<=10) selection for the next session.
        conn.execute("DELETE FROM intraday_state")
        for m in cands[: settings.intraday_top_n]:
            conn.execute("INSERT INTO intraday_state(symbol,rank,session_date,selected_at,reason) VALUES(?,?,?,?,?)",
                         (m["symbol"], m["rank"], d.isoformat(), iso(now), "daily candidate rank"))
    return {"run_id": run_id, "session_date": d.isoformat(), **stats,
            "top": [m["symbol"] for m in cands[: settings.intraday_top_n]]}


def alert_quality(price: float | None, volume: int | None) -> str:
    if price is not None and price < 2:
        return "low_price"
    if volume is not None and volume < 5000:
        return "low_liquidity"
    return "normal"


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


def intraday_metrics_for(conn, cal: MarketCalendar, settings, symbol: str, end: datetime) -> dict | None:
    since = (end - timedelta(days=settings.intraday_cap_days)).date().isoformat()
    rows = conn.execute(
        "SELECT * FROM bars WHERE symbol=? AND timeframe='5Min' AND session_date>=? ORDER BY ts",
        (symbol, since)).fetchall()
    rows = [r for r in rows if parse_iso(r["ts"]) + timedelta(minutes=5) <= end]
    if not rows:
        return None
    last = rows[-1]
    sd = last["session_date"]
    same_session = [r for r in rows if r["session_date"] == sd]
    slot = slot_of(parse_iso(last["ts"]))
    prior_sessions = sorted({r["session_date"] for r in rows if r["session_date"] < sd})[-settings.intraday_slot_lookback_sessions:]
    ps = set(prior_sessions)
    slot_hist = [r["volume"] for r in rows if r["session_date"] in ps and slot_of(parse_iso(r["ts"])) == slot]
    prev_bars = same_session[:-1][-INTRADAY_SPIKE_LOOKBACK:]
    t15 = iso(parse_iso(last["ts"]) - timedelta(minutes=15))
    c15 = next((r["close"] for r in same_session if r["ts"] == t15), None)
    seq = [_to_bar(r) for r in rows]
    return {
        "symbol": symbol, "bar_ts": last["ts"], "session_date": sd, "slot_et": slot,
        "price": last["close"], "volume": last["volume"], "feed": last["feed"],
        "rvol_slot": ind.intraday_slot_rvol(last["volume"], slot_hist, settings.intraday_slot_min_samples),
        "slot_samples": len(slot_hist),
        "spike": ind.volume_spike(last["volume"], [r["volume"] for r in prev_bars]),
        "momentum_15m": ind.momentum(last["close"], c15),
        "close_location": ind.close_location(last["high"], last["low"], last["close"]),
        "cmf20": ind.cmf(seq, 20), "mfi14": ind.mfi(seq, 14),
        "ad_session": ind.accumulation_distribution([_to_bar(r) for r in same_session]),
        "vwap": sig.vwap([_to_bar(r) for r in same_session]),
    }


def latest_avg20(conn, symbol: str) -> float | None:
    rows = conn.execute("SELECT volume FROM bars WHERE symbol=? AND timeframe='1Day' ORDER BY ts DESC LIMIT 21",
                        (symbol,)).fetchall()
    # exclude most recent bar so this matches the prior-20 baseline definition
    return ind.avg_volume([r[0] for r in rows[1:]][::-1], 20)


def run_intraday_scan(conn: sqlite3.Connection, cal: MarketCalendar, settings, now: datetime) -> dict:
    end = completed_end(now, settings.feed_delay_minutes)
    tracked = conn.execute(
        "SELECT i.symbol, s.is_common FROM intraday_state i JOIN symbols s ON s.symbol=i.symbol ORDER BY i.rank").fetchall()
    results, new_alerts = [], 0
    for r in tracked:
        m = intraday_metrics_for(conn, cal, settings, r["symbol"], end)
        if m is None:
            continue
        m["avg20_volume"] = latest_avg20(conn, r["symbol"])
        m["price_vs_vwap"] = (m["price"] / m["vwap"] - 1) if m.get("vwap") else None
        m["eligible"] = is_eligible(r["is_common"], m["price"], m["avg20_volume"], settings.eligibility)
        results.append(m)
    run_id = f"intraday-{iso(end)}"
    with transaction(conn):
        conn.execute(
            """INSERT INTO scan_runs(run_id,kind,session_date,started_at,finished_at,status,feed,realtime,data_through,stats_json)
               VALUES(?,?,?,?,?,?,?,0,?,?) ON CONFLICT(run_id) DO UPDATE SET finished_at=excluded.finished_at,
               stats_json=excluded.stats_json""",
            (run_id, "intraday", end.astimezone(cal_tz()).date().isoformat(), iso(now), iso(now), "ok",
             settings.feed, iso(end), json.dumps({"tracked": len(tracked), "with_data": len(results)})))
        conn.execute("DELETE FROM scan_results WHERE run_id=?", (run_id,))
        for i, m in enumerate(sorted(results, key=lambda m: (-(m["rvol_slot"] or 0), m["symbol"])), 1):
            conn.execute(
                """INSERT INTO scan_results(run_id,symbol,rank,is_candidate,eligible,price,volume,rvol,change_pct,avg20_volume,metrics_json)
                   VALUES(?,?,?,0,?,?,?,?,?,?,?)""",
                (run_id, m["symbol"], i, int(m["eligible"]), m["price"], m["volume"], m["rvol_slot"],
                 m["momentum_15m"], m["avg20_volume"], json.dumps(m, default=str)))
            if (m["eligible"] and m["rvol_slot"] is not None and m["rvol_slot"] >= settings.intraday_rvol_alert
                    and (m["spike"] is None or m["spike"] >= settings.intraday_spike_alert)):
                details = {k: m[k] for k in ("price", "volume", "rvol_slot", "spike", "momentum_15m", "close_location")}
                prev = in_cooldown(conn, m["symbol"], "intraday_volume", m["session_date"], m["bar_ts"],
                                   settings.intraday_alert_cooldown_min)
                if prev:
                    details["suppressed_reason"] = f"cooldown: repeat within {settings.intraday_alert_cooldown_min} min of {prev}"
                new_alerts += insert_alert(conn, now, m["symbol"], "intraday_volume", m["session_date"], m["bar_ts"],
                                           m["rvol_slot"], m["feed"], details, suppressed=bool(prev))
    return {"run_id": run_id, "tracked": len(tracked), "with_data": len(results), "new_alerts": new_alerts}


def cal_tz():
    from .market_calendar import ET
    return ET
