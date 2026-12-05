"""Aggressor-side trade classification and buy/sell trade-count ratios (v0.14.0, METHOD_VERSION "lr1").
See docs/TRADE_CLASSIFICATION.md.

Free data (Alpaca Basic, feed=sip, historical endpoints >= 20 min old) has trades and quotes but NO exchange-
reported aggressor side, so every buyer/seller count here is an ESTIMATE:
- Lee-Ready-style: quote rule against the NBBO in force at the trade time (latest quote with t <= trade t, never a
  later one), midpoint trades and trades without a usable quote fall back to the tick rule;
- tick rule alone (trades only) is ALSO stored for every bucket: it is ~10x cheaper (no quotes) and gives a
  complete, consistent baseline; the Lee-Ready counts are used only where quotes covered the bucket.
Counts are executed trades (prints), never submitted orders, share volume or dollar volume.
Trades are aggregated into 5-minute regular-session buckets; raw ticks are never stored.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from .db import iso, kv_get, kv_set, utcnow

log = logging.getLogger(__name__)

METHOD_VERSION = "lr1"
BUCKET_NS = 300 * 10**9
QUOTE_MAX_AGE_NS = 5 * 10**9         # older quotes are not used (stale NBBO) -> tick rule
MIN_BASELINE_SESSIONS = 10           # fewer prior sessions at the same time of day -> ratio None
BASELINE_SESSIONS = 20
BASELINE_LOOKBACK_SESSIONS = 60  # scan beyond incomplete recent sessions to find 20 comparable days
# SIP sale conditions (CTA/UTP letters as returned by Alpaca). Excluded: not regular-way trades at the time they
# print (extended hours, out of sequence, average/derivatively priced, prior reference). Auction prints are
# counted but have no aggressor side (unknown). Verify against Alpaca's condition table when it changes.
EXCLUDE_CONDITIONS = frozenset({"T", "U", "Z", "W", "4", "7", "9", "H", "P"})
AUCTION_CONDITIONS = frozenset({"O", "Q", "M", "6", "5"})


def ts_ns(ts: str) -> int:
    """RFC3339 (Alpaca: up to nanoseconds, 'Z') -> integer nanoseconds since epoch (exact, no float)."""
    s = ts.strip()
    if s.endswith("Z"):
        s = s[:-1]
        off = 0
    else:
        off = None
    frac = "0"
    if "." in s:
        s, frac = s.split(".", 1)
        if off is None:                       # fraction followed by an offset, e.g. .123+00:00
            for sign in ("+", "-"):
                if sign in frac:
                    frac, o = frac.split(sign, 1)
                    h, m = o.split(":")
                    off = (int(h) * 3600 + int(m) * 60) * (1 if sign == "+" else -1)
    if off is None:
        d = datetime.fromisoformat(s)
        off = int(d.utcoffset().total_seconds()) if d.utcoffset() else 0
        s = d.replace(tzinfo=None).isoformat()
    base = datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    return (int(base.timestamp()) - off) * 10**9 + int((frac + "000000000")[:9])


def _new_bucket() -> dict:
    return {"total": 0, "lr_buy": 0, "lr_sell": 0, "lr_unknown": 0, "tick_buy": 0, "tick_sell": 0,
            "tick_unknown": 0, "by_quote": 0, "no_quote": 0, "excluded": 0, "auction": 0, "locked_crossed": 0}


def classify(trades, quotes, open_ns: int, close_ns: int, quotes_ok: bool = True) -> dict[int, dict]:
    """Streams trades (and quotes) sorted by time and returns {bucket_start_ns: counters}.
    `quotes` may be None (tick rule only) or raise mid-stream (budget): the remaining trades use the tick rule.
    Every trade is counted once in `total`; lr_* and tick_* each partition the classified trades."""
    out: dict[int, dict] = {}
    q_cur = None                 # latest quote with t <= current trade t
    q_next = None
    q_iter = iter(quotes) if (quotes is not None and quotes_ok) else None
    last_px, last_dir = None, 0
    for t in trades:
        tn = ts_ns(t["t"])
        if tn < open_ns or tn >= close_ns:
            continue
        b = out.setdefault(open_ns + ((tn - open_ns) // BUCKET_NS) * BUCKET_NS, _new_bucket())
        conds = set(t.get("c") or [])
        if conds & EXCLUDE_CONDITIONS:
            b["excluded"] += 1
            continue
        px = float(t["p"])
        b["total"] += 1
        # tick rule (uptick = buyer-initiated; zero tick keeps the previous direction)
        if last_px is None:
            tick = 0
        elif px > last_px:
            tick = 1
        elif px < last_px:
            tick = -1
        else:
            tick = last_dir
        if conds & AUCTION_CONDITIONS:
            b["auction"] += 1
            b["lr_unknown"] += 1; b["tick_unknown"] += 1
            last_px = px
            continue
        if tick:
            last_dir = tick
        last_px = px
        b["tick_buy" if tick > 0 else "tick_sell" if tick < 0 else "tick_unknown"] += 1
        # quote rule with the NBBO in force at the trade time
        lr = None
        if q_iter is not None:
            try:
                while True:
                    if q_next is None:
                        q_next = next(q_iter)
                    if ts_ns(q_next["t"]) <= tn:
                        q_cur, q_next = q_next, None
                    else:
                        break
            except StopIteration:
                q_iter = None
            except Exception as e:  # noqa: BLE001 - quote budget/API error: tick rule for the rest
                log.info("quotes stopped: %s", e)
                q_iter = None
        if q_cur is not None:
            bid, ask = float(q_cur.get("bp") or 0), float(q_cur.get("ap") or 0)
            fresh = tn - ts_ns(q_cur["t"]) <= QUOTE_MAX_AGE_NS
            if bid > 0 and ask > 0 and ask > bid and fresh:
                mid = (bid + ask) / 2
                if px > mid + 1e-9:
                    lr = 1
                elif px < mid - 1e-9:
                    lr = -1
                else:
                    lr = tick or None        # midpoint -> tick rule
                b["by_quote"] += 1
            else:
                if bid > 0 and ask > 0 and ask <= bid:
                    b["locked_crossed"] += 1
                b["no_quote"] += 1
                lr = tick or None
        else:
            b["no_quote"] += 1
            lr = tick or None
        b["lr_buy" if lr == 1 else "lr_sell" if lr == -1 else "lr_unknown"] += 1
    return out


def store(conn, symbol: str, session_date: str, open_ns: int, buckets: dict[int, dict], through_ns: int) -> int:
    """Writes complete buckets (bucket end <= through_ns). Returns the number written."""
    n = 0
    for start, c in sorted(buckets.items()):
        if start + BUCKET_NS > through_ns:
            continue
        slot = (start - open_ns) // BUCKET_NS
        conn.execute(
            "INSERT OR REPLACE INTO trade_flow(symbol,session_date,slot,bucket_start,method_version,total,lr_buy,"
            "lr_sell,lr_unknown,tick_buy,tick_sell,tick_unknown,by_quote,no_quote,excluded,auction,locked_crossed) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (symbol, session_date, slot, iso(datetime.fromtimestamp(start / 1e9, tz=timezone.utc)), METHOD_VERSION,
             c["total"], c["lr_buy"], c["lr_sell"], c["lr_unknown"], c["tick_buy"], c["tick_sell"], c["tick_unknown"],
             c["by_quote"], c["no_quote"], c["excluded"], c["auction"], c["locked_crossed"]))
        n += 1
    return n


def collect_session(conn, client, symbol: str, sess, end: datetime, with_quotes: bool, max_pages: int) -> dict:
    """Fetches [checkpoint, end) of one session for one symbol, classifies and stores complete buckets.
    Resumable: checkpoint kv `flow.cp.<SYM>.<date>` = end of the last stored bucket."""
    from .alpaca import BudgetExceeded
    sd = sess.open_et.date().isoformat()
    open_ns = int(sess.open_utc.timestamp()) * 10**9
    close_ns = int(sess.close_utc.timestamp()) * 10**9
    end_ns = min(close_ns, int(end.timestamp()) * 10**9)
    key = f"flow.cp.{symbol}.{sd}"
    cp = int(kv_get(conn, key) or open_ns)
    if end_ns - cp < BUCKET_NS:
        return {"symbol": symbol, "buckets": 0, "skipped": "up to date"}
    start_s = iso(datetime.fromtimestamp(cp / 1e9, tz=timezone.utc))
    end_s = iso(datetime.fromtimestamp(end_ns / 1e9, tz=timezone.utc))
    before = client.requests_made
    trades = client.iter_ticks("trades", symbol, start_s, end_s, max_pages=max_pages)
    quotes = client.iter_ticks("quotes", symbol, start_s, end_s, max_pages=max_pages) if with_quotes else None
    processed_to = end_ns
    rows: list = []

    def tracked():
        nonlocal processed_to
        try:
            for t in trades:
                rows.append(ts_ns(t["t"]))
                yield t
        except BudgetExceeded:
            processed_to = ((rows[-1] - open_ns) // BUCKET_NS) * BUCKET_NS + open_ns if rows else cp

    buckets = classify(tracked(), quotes, max(open_ns, cp), close_ns)
    n = store(conn, symbol, sd, open_ns, buckets, processed_to)
    new_cp = max(cp, open_ns + ((min(processed_to, end_ns) - open_ns) // BUCKET_NS) * BUCKET_NS)
    kv_set(conn, key, str(new_cp))
    return {"symbol": symbol, "session": sd, "buckets": n, "requests": client.requests_made - before,
            "complete": processed_to >= end_ns, "with_quotes": with_quotes}


def metrics(conn, symbol: str, session_date: str | None = None, upto_slot: int | None = None) -> dict | None:
    """BRTC / SRTC / RTC for the session so far (cumulative from the open to `upto_slot`) against the same time
    window of up to 20 prior sessions. Lee-Ready figures when quotes covered the windows, tick-rule otherwise.
    Ratios are None when fewer than MIN_BASELINE_SESSIONS comparable sessions exist or the baseline is 0."""
    if session_date is None:
        r = conn.execute("SELECT MAX(session_date) FROM trade_flow WHERE symbol=?", (symbol,)).fetchone()
        session_date = r[0]
        if session_date is None:
            return None
    rows = conn.execute("SELECT * FROM trade_flow WHERE symbol=? AND session_date=? AND method_version=? "
                        "ORDER BY slot", (symbol, session_date, METHOD_VERSION)).fetchall()
    if not rows:
        return None
    k = upto_slot if upto_slot is not None else rows[-1]["slot"]
    cur = _cum([r for r in rows if r["slot"] <= k])
    prior = conn.execute(
        "SELECT session_date, COUNT(*) AS n, SUM(total) AS total, SUM(lr_buy) AS lr_buy, SUM(lr_sell) AS lr_sell, "
        "SUM(lr_unknown) AS lr_unknown, SUM(tick_buy) AS tick_buy, SUM(tick_sell) AS tick_sell, SUM(tick_unknown) AS tick_unknown, "
        "SUM(by_quote) AS by_quote FROM trade_flow WHERE symbol=? AND session_date<? AND method_version=? AND slot<=? "
        "GROUP BY session_date ORDER BY session_date DESC LIMIT ?",
        (symbol, session_date, METHOD_VERSION, k, BASELINE_LOOKBACK_SESSIONS)).fetchall()
    # Filter for complete sessions before taking the latest 20; incomplete recent dates must not crowd out older days.
    full = [p for p in prior if p["n"] == k + 1][:BASELINE_SESSIONS]
    use_lr = cur["total"] > 0 and cur["by_quote"] / cur["total"] >= 0.8
    lr_base = [p for p in full if p["total"] and p["by_quote"] / p["total"] >= 0.8]
    method = "lee_ready" if (use_lr and len(lr_base) >= MIN_BASELINE_SESSIONS) else "tick_rule"
    base = lr_base if method == "lee_ready" else full
    pre = "lr_" if method == "lee_ready" else "tick_"

    def ratio(field):
        if len(base) < MIN_BASELINE_SESSIONS:
            return None
        m = sum(p[field] for p in base) / len(base)
        return round(cur[field] / m, 2) if m > 0 else None

    buy, sell, unk = cur[pre + "buy"], cur[pre + "sell"], cur[pre + "unknown"]
    tot = cur["total"]
    return {"symbol": symbol, "session_date": session_date, "upto_slot": k, "method": method,
            "method_version": METHOD_VERSION, "baseline_sessions": len(base),
            "trades": tot, "buy_trades": buy, "sell_trades": sell, "unknown_trades": unk,
            "rtc": ratio("total"), "brtc": ratio(pre + "buy"), "srtc": ratio(pre + "sell"),
            "buy_pct": round(100 * buy / tot, 1) if tot else None, "sell_pct": round(100 * sell / tot, 1) if tot else None,
            "unknown_pct": round(100 * unk / tot, 1) if tot else None,
            "imbalance": round((buy - sell) / (buy + sell), 3) if (buy + sell) else None,
            "classification_coverage": round((buy + sell) / tot, 3) if tot else None,
            "quote_coverage": round(cur["by_quote"] / tot, 3) if tot else None,
            "through": next((r["bucket_start"] for r in rows if r["slot"] == k), rows[-1]["bucket_start"]),
            "note": "Estimated from executed trades (prints) and quotes; NOT exchange-reported buy/sell orders."}


def _cum(rows) -> dict:
    keys = ("total", "lr_buy", "lr_sell", "lr_unknown", "tick_buy", "tick_sell", "tick_unknown", "by_quote")
    return {k: sum(r[k] for r in rows) for k in keys}


def select_symbols(conn, top_n: int = 30) -> list[tuple[str, str]]:
    """Stage-2 selection: holdings (NASDAQ) first, then current BUY/WATCH ideas, then the highest daily relative
    trade count of the latest session (Stage 1 = the full-NASDAQ daily scan)."""
    out, seen = [], set()

    def add(sym, why):
        if sym not in seen:
            seen.add(sym); out.append((sym, why))
    try:
        from .portfolio import positions
        for p in positions(conn)["positions"]:
            if p["held"] and p.get("scanner_coverage", True):
                add(p["symbol"], "holding")
    except Exception:  # noqa: BLE001 - no portfolio table on old DBs
        pass
    for r in conn.execute("SELECT symbol FROM idea_states WHERE mode='experimental' AND horizon='*' "
                          "ORDER BY CASE state WHEN 'SELL' THEN 0 WHEN 'HOLD' THEN 1 WHEN 'BUY' THEN 2 ELSE 3 END, strength DESC"):
        add(r[0], "idea")
    last = conn.execute("SELECT MAX(session_date) FROM daily_features").fetchone()[0]
    if last:
        rows = conn.execute("SELECT symbol, features_json FROM daily_features WHERE session_date=?", (last,)).fetchall()
        ranked = sorted(((json.loads(r[1]).get("relative_trade_count") or 0, r[0]) for r in rows), reverse=True)
        for v, sym in ranked[:top_n]:
            if v > 0:
                add(sym, "high relative trade count")
    return out


def probe(conn, client, cal, now: datetime | None = None) -> dict:
    """Feasibility check of the account's access to historical SIP trades and quotes (stored in kv flow.probe).
    Two minutes of AAPL after the last completed session's open; reports fields and entitlement, no data kept."""
    from .alpaca import AuthError, AlpacaError
    from .collector import completed_end
    now = now or utcnow()
    end = completed_end(now, 20)
    last = cal.last_completed_session(end)
    s = cal.session(last)
    start, stop = iso(s.open_utc + timedelta(minutes=5)), iso(s.open_utc + timedelta(minutes=7))
    res = {"at": iso(now), "session": last.isoformat(), "feed": client.feed, "symbol": "AAPL"}
    for kind in ("trades", "quotes"):
        try:
            items = []
            for x in client.iter_ticks(kind, "AAPL", start, stop, limit=1000, max_pages=1):
                items.append(x)
                if len(items) >= 1000:
                    break
            res[kind] = {"ok": bool(items), "count_first_page": len(items),
                         "fields": sorted(items[0].keys()) if items else [],
                         "sample_conditions": sorted({c for x in items[:200] for c in (x.get("c") or [])})[:20]}
        except AuthError as e:
            res[kind] = {"ok": False, "error": f"auth/entitlement: {e}"[:200]}
        except AlpacaError as e:
            res[kind] = {"ok": "page budget" in str(e), "error": str(e)[:200]}
    res["ok"] = all(res.get(k, {}).get("ok") for k in ("trades", "quotes"))
    if res["ok"]:
        q = res["quotes"]["fields"]; t = res["trades"]["fields"]
        res["has"] = {"trade_price": "p" in t, "trade_size": "s" in t, "trade_conditions": "c" in t,
                      "trade_exchange": "x" in t, "bid_price": "bp" in q, "ask_price": "ap" in q,
                      "bid_size": "bs" in q, "ask_size": "as" in q, "aggressor_side": False}
    kv_set(conn, "flow.probe", json.dumps(res))
    return res


def run_live(conn, client, cal, settings, now: datetime | None = None) -> dict:
    """Intraday Stage 2: today's buckets for the selected symbols, Lee-Ready (trades + quotes), within a page
    budget. Holdings are processed first; symbols the budget cannot reach are retried on the next run."""
    from .collector import completed_end
    from .market_calendar import ET
    now = now or utcnow()
    end = completed_end(now, settings.feed_delay_minutes)
    sess = cal.session(end.astimezone(ET).date())
    if sess is None or end <= sess.open_utc:
        return {"skipped": "no session data yet"}
    return _run(conn, client, [(sess, True)], select_symbols(conn, settings.flow_top_n), end, settings.flow_live_pages)


def run_backfill(conn, client, cal, settings, now: datetime | None = None) -> dict:
    """After the close: completes today's session and fills up to FLOW_BACKFILL_SESSIONS prior sessions (most recent
    first) so each slot has a same-time-of-day baseline. Quotes (Lee-Ready) for holdings; tick rule for the rest
    (10x fewer requests). Bounded by FLOW_DAILY_PAGES; continues the next day where it stopped."""
    from .collector import completed_end
    now = now or utcnow()
    end = completed_end(now, settings.feed_delay_minutes)
    last = cal.last_completed_session(end)
    days = [last] + cal.previous_sessions(last, settings.flow_backfill_sessions)
    syms = select_symbols(conn, settings.flow_top_n)
    plan = [(cal.session(d), None) for d in days]
    from .market_calendar import ET
    hh, mm = (int(x) for x in settings.flow_daily_deadline_et.split(":"))
    local = now.astimezone(ET)
    deadline = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if deadline <= local:                      # started late (manual run): allow one hour
        deadline = local + timedelta(hours=1)
    return _run(conn, client, plan, syms, end, settings.flow_daily_pages, deadline=deadline)


def _run(conn, client, plan, syms, end, budget, deadline=None) -> dict:
    """Bounded by `budget` API pages and an optional wall-clock `deadline` (aware datetime)."""
    from .alpaca import AuthError
    start = client.requests_made
    done, errors, skipped = 0, 0, 0
    # pages one collect_session may use before the deadline is re-checked (~0.35 s per page)
    chunk = 600
    holdings = {s for s, why in syms if why == "holding"}
    for sess, quotes in plan:
        for sym, why in syms:
            left = budget - (client.requests_made - start)
            if left <= 2 or (deadline is not None and utcnow() >= deadline):
                skipped += 1
                continue
            if deadline is not None:
                left = min(left, chunk)
            wq = quotes if quotes is not None else (sym in holdings)
            try:
                r = collect_session(conn, client, sym, sess, end, wq, max_pages=max(1, left // (2 if wq else 1)))
                done += r.get("buckets", 0)
            except AuthError:
                raise
            except Exception as e:  # noqa: BLE001 - one symbol never stops the run
                errors += 1
                log.warning("flow %s %s: %s", sym, sess.open_et.date(), type(e).__name__)
    return {"symbols": len(syms), "buckets_written": done, "requests": client.requests_made - start,
            "budget": budget, "skipped_for_budget": skipped, "errors": errors,
            "deadline": iso(deadline) if deadline is not None else None}


STUDY_HORIZONS_MIN = (5, 15, 30, 60, 120, "eod")
SIGNAL_DELAY_MIN = 25      # data delay (20) + processing (~5): the earliest time the owner can act


def study(conn, cost_round_trip: float, min_ratio: float = 2.0, sessions: int = 60) -> dict:
    """Historical replay of BRTC/SRTC events vs simpler measures, point-in-time:
    an event at the end of bucket k uses only buckets <= k and baselines from EARLIER sessions; entry is the open of
    the first 5-min bar starting >= bucket end + SIGNAL_DELAY_MIN; exits after each horizon (or the session close).
    Net = gross - cost (long for buy-side events, short-equivalent sign for sell-side). Results are research
    statistics, not a guarantee; small samples are flagged."""
    out: dict = {}

    def add(name, h, r):
        g = out.setdefault(name, {}).setdefault(str(h), [0, 0.0, 0.0, 0])
        g[0] += 1; g[1] += r; g[2] += r * r; g[3] += r > 0

    syms = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM trade_flow WHERE method_version=?", (METHOD_VERSION,))]
    for sym in syms:
        rows = conn.execute("SELECT * FROM trade_flow WHERE symbol=? AND method_version=? ORDER BY session_date, slot",
                            (sym, METHOD_VERSION)).fetchall()
        by_day: dict = {}
        for r in rows:
            by_day.setdefault(r["session_date"], []).append(r)
        days = sorted(by_day)[-sessions:]
        bars = conn.execute("SELECT ts, session_date, open, close FROM bars WHERE symbol=? AND timeframe='5Min' "
                            "ORDER BY ts", (sym,)).fetchall()
        bar_by_day: dict = {}
        for b in bars:
            bar_by_day.setdefault(b["session_date"], []).append(b)
        cum: dict = {}
        for d in days:
            acc = {"total": 0, "lr_buy": 0, "lr_sell": 0, "tick_buy": 0, "tick_sell": 0}
            cum[d] = {}
            for r in by_day[d]:
                for k in acc:
                    acc[k] += r[k]
                cum[d][r["slot"]] = dict(acc)
        for i, d in enumerate(days):
            prior = days[max(0, i - BASELINE_SESSIONS):i]
            if len(prior) < MIN_BASELINE_SESSIONS or d not in bar_by_day:
                continue
            day_bars = bar_by_day[d]
            for r in by_day[d][2::3]:                     # every 15 minutes, from the 3rd bucket
                k = r["slot"]
                base = [cum[p][k] for p in prior if k in cum[p]]
                if len(base) < MIN_BASELINE_SESSIONS:
                    continue
                cur = cum[d][k]
                ratios = {}
                for f in cur:
                    m = sum(b[f] for b in base) / len(base)
                    ratios[f] = cur[f] / m if m > 0 else None
                entry_ts = iso(datetime.fromisoformat(r["bucket_start"].replace("Z", "+00:00"))
                               + timedelta(minutes=5 + SIGNAL_DELAY_MIN))
                idx = next((j for j, b in enumerate(day_bars) if b["ts"] >= entry_ts), None)
                if idx is None:
                    continue
                entry = day_bars[idx]["open"]
                if not entry:
                    continue
                for h in STUDY_HORIZONS_MIN:
                    j = len(day_bars) - 1 if h == "eod" else idx + h // 5 - 1
                    if j >= len(day_bars) or j < idx:
                        continue
                    ret = day_bars[j]["close"] / entry - 1
                    lr_imb = (cur["lr_buy"] - cur["lr_sell"]) / max(cur["lr_buy"] + cur["lr_sell"], 1)
                    tk_imb = (cur["tick_buy"] - cur["tick_sell"]) / max(cur["tick_buy"] + cur["tick_sell"], 1)
                    add("baseline_all_events", h, ret - cost_round_trip)
                    if (ratios["total"] or 0) >= min_ratio:
                        add("total_rtc_ge2", h, ret - cost_round_trip)
                    if (ratios["lr_buy"] or 0) >= min_ratio and lr_imb > 0:
                        add("brtc_lee_ready_ge2", h, ret - cost_round_trip)
                    if (ratios["tick_buy"] or 0) >= min_ratio and tk_imb > 0:
                        add("brtc_tick_ge2", h, ret - cost_round_trip)
                    if (ratios["lr_sell"] or 0) >= min_ratio and lr_imb < 0:
                        add("srtc_lee_ready_ge2_avoided", h, -ret - cost_round_trip)   # value of selling/avoiding
                    if (ratios["tick_sell"] or 0) >= min_ratio and tk_imb < 0:
                        add("srtc_tick_ge2_avoided", h, -ret - cost_round_trip)
    res = {}
    for name, hs in out.items():
        res[name] = {}
        for h, (n, s, s2, w) in hs.items():
            mean = s / n
            sd = ((s2 - n * mean * mean) / (n - 1)) ** 0.5 if n > 1 and s2 - n * mean * mean > 0 else None
            res[name][h] = {"n": n, "mean_net": round(mean, 5), "win_rate": round(w / n, 3),
                            "t_stat": round(mean / (sd / n ** 0.5), 2) if sd else None,
                            "insufficient_sample": n < 100}
    return {"method_version": METHOD_VERSION, "signal_delay_min": SIGNAL_DELAY_MIN, "cost_round_trip": cost_round_trip,
            "symbols": len(syms), "groups": res, "generated_at": iso(utcnow()),
            "note": ("Point-in-time replay. Events are not independent (overlapping windows, same symbols); t-stats are "
                     "indicative only. Short-horizon returns use delayed 5-minute bars. Not a guarantee.")}
