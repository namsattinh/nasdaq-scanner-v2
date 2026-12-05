"""Trade classification (flow.py): quote rule, tick rule, edge cases, storage, ratios, budgets. Synthetic ticks only."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from scanner import flow
from scanner.alpaca import BudgetExceeded
from scanner.market_calendar import MarketCalendar

CAL = MarketCalendar()
SESS = CAL.session(date(2026, 11, 24))
OPEN = int(SESS.open_utc.timestamp()) * 10**9
CLOSE = int(SESS.close_utc.timestamp()) * 10**9


def t_at(sec: float) -> str:
    """RFC3339 with nanoseconds, `sec` after the open."""
    ns = OPEN + int(sec * 1e9)
    base = datetime.fromtimestamp(ns // 10**9, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return f"{base}.{ns % 10**9:09d}Z"


def tr(sec, p, c=None):
    return {"t": t_at(sec), "p": p, "s": 100, "x": "Q", "c": c or ["@"]}


def qt(sec, bid, ask):
    return {"t": t_at(sec), "bp": bid, "ap": ask, "bs": 1, "as": 1}


def test_ts_ns_exact_and_offsets():
    assert flow.ts_ns("2026-11-24T14:30:00Z") == OPEN
    assert flow.ts_ns("2026-11-24T14:30:00.000000001Z") == OPEN + 1
    assert flow.ts_ns("2026-11-24T14:30:00.5Z") == OPEN + 500_000_000
    assert flow.ts_ns("2026-11-24T09:30:00.25-05:00") == OPEN + 250_000_000


def test_quote_rule_midpoint_tick_and_no_future_quotes():
    quotes = [qt(0.5, 10.00, 10.10), qt(10.0, 10.20, 10.30)]          # second quote is AFTER the trades below
    trades = [tr(1, 10.09), tr(2, 10.01), tr(3, 10.05), tr(4, 10.05)]  # buy, sell, mid (tick: up from 10.01) , mid zero tick
    b = flow.classify(trades, quotes, OPEN, CLOSE)[OPEN]
    assert b["total"] == 4 and b["by_quote"] == 4
    assert (b["lr_buy"], b["lr_sell"], b["lr_unknown"]) == (3, 1, 0)   # midpoint trades use the tick rule
    # a quote from the future must never classify an earlier trade
    b2 = flow.classify([tr(1, 10.25)], [qt(5, 10.20, 10.30)], OPEN, CLOSE)[OPEN]
    assert b2["by_quote"] == 0 and b2["no_quote"] == 1 and b2["lr_unknown"] == 1


def test_stale_locked_and_crossed_quotes_fall_back_to_tick():
    trades = [tr(1, 10.0), tr(20, 10.1), tr(21, 10.2)]
    b = flow.classify(trades, [qt(0.1, 10.0, 10.05)], OPEN, CLOSE)[OPEN]       # quote 20 s old for later trades
    assert b["by_quote"] == 1 and b["no_quote"] == 2 and b["lr_buy"] == 2       # upticks
    b = flow.classify([tr(1, 10.0), tr(2, 9.9)], [qt(0.5, 10.0, 10.0)], OPEN, CLOSE)[OPEN]
    assert b["locked_crossed"] == 2 and b["lr_sell"] == 1 and b["lr_unknown"] == 1


def test_conditions_excluded_auction_and_session_window():
    trades = [tr(-60, 10.0), tr(1, 10.0, ["O"]), tr(2, 10.1, ["T"]), tr(3, 10.2), {"t": flow_iso(CLOSE + 10**9), "p": 9, "c": []}]
    b = flow.classify(trades, None, OPEN, CLOSE)
    assert list(b) == [OPEN]
    x = b[OPEN]
    assert x["total"] == 2 and x["excluded"] == 1 and x["auction"] == 1
    assert x["tick_buy"] == 1                                             # 10.2 > 10.0 (auction print sets the price)


def flow_iso(ns):
    return datetime.fromtimestamp(ns / 1e9, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + "Z"


def test_quote_stream_failure_falls_back_to_tick_rule():
    def quotes():
        yield qt(0.5, 10.0, 10.1)
        raise BudgetExceeded("budget")
    b = flow.classify([tr(1, 10.09), tr(2, 10.0), tr(3, 10.05)], quotes(), OPEN, CLOSE)[OPEN]
    assert b["total"] == 3 and b["lr_buy"] + b["lr_sell"] + b["lr_unknown"] == 3


class FakeClient:
    feed = "sip"

    def __init__(self, trades, quotes, page=2):
        self.data = {"trades": trades, "quotes": quotes}
        self.page = page
        self.requests_made = 0

    def iter_ticks(self, kind, symbol, start, end, limit=10000, max_pages=None):
        lo, hi = flow.ts_ns(start), flow.ts_ns(end)
        items = [x for x in self.data[kind] if lo <= flow.ts_ns(x["t"]) < hi]
        pages = 0
        for i in range(0, max(len(items), 1), self.page):
            self.requests_made += 1
            pages += 1
            yield from items[i:i + self.page]
            if i + self.page >= len(items):
                return
            if max_pages is not None and pages >= max_pages:
                raise BudgetExceeded("page budget")


def test_collect_session_resumes_after_budget(conn):
    trades = [tr(30 + 60 * i, 10 + 0.01 * i) for i in range(20)]           # 20 trades over 20 minutes
    c = FakeClient(trades, [qt(1, 9.9, 10.5)], page=3)
    end = SESS.open_utc + timedelta(minutes=20)
    r1 = flow.collect_session(conn, c, "AAA", SESS, end, with_quotes=True, max_pages=2)
    assert not r1["complete"] and r1["buckets"] == 1                        # only the complete first bucket
    r2 = flow.collect_session(conn, c, "AAA", SESS, end, with_quotes=True, max_pages=50)
    assert r2["complete"]
    rows = conn.execute("SELECT slot, total FROM trade_flow WHERE symbol='AAA' ORDER BY slot").fetchall()
    assert [r[0] for r in rows] == [0, 1, 2, 3] and sum(r[1] for r in rows) == 20   # no gap, no double count
    assert flow.collect_session(conn, c, "AAA", SESS, end, True, 50)["skipped"] == "up to date"


def _seed_flow(conn, sym, days, buy, sell, total=None, by_quote=None):
    for i, d in enumerate(days):
        conn.execute("INSERT INTO trade_flow(symbol,session_date,slot,bucket_start,method_version,total,lr_buy,lr_sell,"
                     "lr_unknown,tick_buy,tick_sell,tick_unknown,by_quote,no_quote,excluded,auction,locked_crossed) "
                     "VALUES(?,?,?,?,?,?,?,?,0,?,?,0,?,0,0,0,0)",
                     (sym, d, 0, d + "T14:30:00Z", flow.METHOD_VERSION, total or buy[i] + sell[i], buy[i], sell[i],
                      buy[i], sell[i], by_quote if by_quote is not None else buy[i] + sell[i]))


def test_ratios_need_baseline_and_use_same_time_window(conn):
    days = [f"2026-10-{d:02d}" for d in range(1, 13)]
    _seed_flow(conn, "AAA", days, [10] * 12, [10] * 12)
    _seed_flow(conn, "AAA", ["2026-11-24"], [180], [20])
    m = flow.metrics(conn, "AAA", "2026-11-24")
    assert m["method"] == "lee_ready" and m["baseline_sessions"] == 12
    assert m["brtc"] == 18.0 and m["srtc"] == 2.0 and m["rtc"] == 10.0
    assert m["buy_pct"] == 90.0 and m["imbalance"] == 0.8
    _seed_flow(conn, "BBB", days[:5], [10] * 5, [10] * 5)
    _seed_flow(conn, "BBB", ["2026-11-24"], [50], [5])
    assert flow.metrics(conn, "BBB", "2026-11-24")["brtc"] is None          # 5 < 10 baseline sessions
    _seed_flow(conn, "ZZZ", days, [0] * 12, [0] * 12, total=5, by_quote=5)
    _seed_flow(conn, "ZZZ", ["2026-11-24"], [5], [0])
    assert flow.metrics(conn, "ZZZ", "2026-11-24")["brtc"] is None          # zero baseline: no infinite ratio


def test_metrics_searches_past_recent_incomplete_sessions(conn):
    # Twenty recent sessions have only two buckets; twelve older sessions are complete through slot 2.
    def seed_slots(day, slots, buy=10, sell=10):
        for slot in slots:
            conn.execute(
                "INSERT INTO trade_flow(symbol,session_date,slot,bucket_start,method_version,total,lr_buy,lr_sell,"
                "lr_unknown,tick_buy,tick_sell,tick_unknown,by_quote,no_quote,excluded,auction,locked_crossed) "
                "VALUES('AAA',?,?,?,?,?,?,?,0,?,?,0,?,0,0,0,0)",
                (day, slot, f"{day}T14:{30 + 5 * slot:02d}:00Z", flow.METHOD_VERSION,
                 buy + sell, buy, sell, buy, sell, buy + sell),
            )

    for day in range(1, 13):
        seed_slots(f"2026-09-{day:02d}", range(3))
    for day in range(1, 21):
        seed_slots(f"2026-10-{day:02d}", range(2))
    seed_slots("2026-11-24", range(3), buy=30, sell=10)

    m = flow.metrics(conn, "AAA", "2026-11-24", upto_slot=2)
    assert m["baseline_sessions"] == 12
    assert m["method"] == "lee_ready"
    assert m["brtc"] == 3.0

def test_tick_rule_used_when_quotes_missing(conn):
    days = [f"2026-10-{d:02d}" for d in range(1, 13)]
    _seed_flow(conn, "AAA", days, [10] * 12, [10] * 12, by_quote=0)
    _seed_flow(conn, "AAA", ["2026-11-24"], [40], [10])
    m = flow.metrics(conn, "AAA", "2026-11-24")
    assert m["method"] == "tick_rule" and m["brtc"] == 4.0


def test_probe_reports_fields(conn):
    c = FakeClient([tr(301, 10.0)], [qt(300, 9.9, 10.1)])
    res = flow.probe(conn, c, CAL, now=SESS.close_utc + timedelta(hours=2))
    assert res["ok"] and res["has"]["bid_price"] and res["has"]["aggressor_side"] is False
    assert json.loads(conn.execute("SELECT value FROM kv WHERE key='flow.probe'").fetchone()[0])["ok"]


def test_study_point_in_time_and_groups(conn):
    from scanner.db import iso as _iso
    days = [CAL.session(d) for d in CAL.sessions_between(date(2026, 10, 1), date(2026, 11, 24))][-14:]
    for i, s in enumerate(days):
        sd = s.open_et.date().isoformat()
        for k in range(12):
            hot = i == len(days) - 1
            conn.execute("INSERT INTO trade_flow(symbol,session_date,slot,bucket_start,method_version,total,lr_buy,lr_sell,"
                         "lr_unknown,tick_buy,tick_sell,tick_unknown,by_quote,no_quote,excluded,auction,locked_crossed) "
                         "VALUES('AAA',?,?,?,?,?,?,?,0,?,?,0,?,0,0,0,0)",
                         (sd, k, _iso(s.open_utc + timedelta(minutes=5 * k)), flow.METHOD_VERSION,
                          100 if hot else 20, 90 if hot else 10, 10, 90 if hot else 10, 10, 100 if hot else 20))
        for k in range(78):
            ts = s.open_utc + timedelta(minutes=5 * k)
            px = 10 + (0.01 * k if i == len(days) - 1 else 0)
            conn.execute("INSERT INTO bars(symbol,timeframe,ts,session_date,open,high,low,close,volume,feed,ingested_at) "
                         "VALUES('AAA','5Min',?,?,?,?,?,?,100,'synthetic',?)", (_iso(ts), sd, px, px, px, px, _iso(ts)))
    rep = flow.study(conn, 0.0)
    g = rep["groups"]
    assert g["brtc_lee_ready_ge2"]["60"]["n"] > 0 and g["brtc_lee_ready_ge2"]["60"]["mean_net"] > 0
    assert g["baseline_all_events"]["60"]["n"] >= g["brtc_lee_ready_ge2"]["60"]["n"]
    assert g["brtc_lee_ready_ge2"]["60"]["insufficient_sample"] is True


def test_run_stops_at_deadline(conn):
    from datetime import datetime, timezone
    c = FakeClient([tr(30, 10.0)], [qt(1, 9.9, 10.1)])
    past = datetime(2000, 1, 1, tzinfo=timezone.utc)
    r = flow._run(conn, c, [(SESS, True)], [("AAA", "holding"), ("BBB", "idea")], SESS.close_utc, 1000, deadline=past)
    assert r["skipped_for_budget"] == 2 and r["requests"] == 0
