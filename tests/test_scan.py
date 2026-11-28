from datetime import date, datetime, timedelta, timezone

import pytest

from scanner.collector import Collector
from scanner.db import iso
from scanner.scan import is_candidate, is_eligible, run_daily_scan, run_intraday_scan
from tests.conftest import FakeAlpaca, listed, seed_symbols, synth_daily

UTC = timezone.utc
NOW = datetime(2025, 11, 26, 22, 0, tzinfo=UTC)
D = date(2025, 11, 26)


def _load(conn, cal, settings, store, syms):
    Collector(conn, FakeAlpaca(store), cal, settings).collect("1Day", syms, NOW)


def test_daily_candidates_vs_eligibility(conn, cal, settings):
    syms = ["HOT", "FLAT", "PRICY", "THIN", "ETFX", "DOWN"]
    from scanner.universe import refresh_universe
    refresh_universe(conn, [listed(s) for s in syms[:-2]] + [listed("ETFX", etf=True), listed("DOWN")])
    store = {
        ("HOT", "1Day"): synth_daily(cal, "HOT", D, 30, base_vol=200_000, last_vol=1_000_000, last_close=11.0),
        ("FLAT", "1Day"): synth_daily(cal, "FLAT", D, 30, base_vol=200_000),
        ("PRICY", "1Day"): synth_daily(cal, "PRICY", D, 30, base_price=150, base_vol=200_000, last_vol=1_000_000, last_close=170),
        ("THIN", "1Day"): synth_daily(cal, "THIN", D, 30, base_vol=50_000, last_vol=600_000, last_close=11.0),
        ("ETFX", "1Day"): synth_daily(cal, "ETFX", D, 30, base_vol=200_000, last_vol=1_000_000, last_close=11.0),
        ("DOWN", "1Day"): synth_daily(cal, "DOWN", D, 30, base_vol=300_000, last_vol=2_000_000, last_close=9.0),
    }
    _load(conn, cal, settings, store, syms)
    out = run_daily_scan(conn, cal, settings, NOW)
    assert out["session_date"] == "2025-11-26"
    rows = {r["symbol"]: dict(r) for r in conn.execute("SELECT * FROM scan_results WHERE run_id='daily-2025-11-26'")}
    assert rows["HOT"]["is_candidate"] == 1 and rows["DOWN"]["is_candidate"] == 1
    assert "PRICY" in rows and rows["PRICY"]["is_candidate"] == 0 and rows["PRICY"]["eligible"] == 1
    assert "THIN" not in rows  # avg20 < 100k -> not eligible
    assert "ETFX" not in rows  # not common -> not eligible
    # DOWN rvol ~6.67 > HOT 5 -> rank 1
    assert rows["DOWN"]["rank"] == 1 and rows["HOT"]["rank"] == 2
    assert out["top"] == ["DOWN", "HOT"]
    tracked = conn.execute("SELECT symbol, reason FROM intraday_state ORDER BY rank").fetchall()
    assert [r[0] for r in tracked][:2] == ["DOWN", "HOT"]                     # daily top-N first
    assert all(r[1] in ("holding", "BUY idea") for r in tracked[2:])          # then holdings / BUY ideas
    run = conn.execute("SELECT realtime, feed FROM scan_runs WHERE run_id='daily-2025-11-26'").fetchone()
    assert run["realtime"] == 0 and run["feed"] == "sip"


def test_rerun_is_idempotent_and_alerts_deduped(conn, cal, settings):
    seed_symbols(conn, ["HOT"])
    _load(conn, cal, settings, {("HOT", "1Day"): synth_daily(cal, "HOT", D, 30, last_vol=1_000_000, last_close=11)}, ["HOT"])
    run_daily_scan(conn, cal, settings, NOW)
    run_daily_scan(conn, cal, settings, NOW + timedelta(minutes=5))
    assert conn.execute("SELECT COUNT(*) FROM alerts WHERE kind='daily_candidate'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM scan_results").fetchone()[0] == 1


def test_missing_baseline_session_makes_rvol_unavailable(conn, cal, settings):
    seed_symbols(conn, ["GAP"])
    bars = synth_daily(cal, "GAP", D, 30, last_vol=1_000_000, last_close=11)
    del bars[-5]  # missing session inside the 20-session baseline (e.g. halt)
    _load(conn, cal, settings, {("GAP", "1Day"): bars}, ["GAP"])
    out = run_daily_scan(conn, cal, settings, NOW)
    assert out["candidates"] == 0 and out["baseline_unavailable"] == 1


def test_scan_refuses_unfinished_session(conn, cal, settings):
    with pytest.raises(ValueError):
        run_daily_scan(conn, cal, settings, NOW, session=date(2025, 11, 27))


def test_filters_unit():
    th = __import__("scanner.config", fromlist=["ScannerThresholds"]).ScannerThresholds()
    el = __import__("scanner.config", fromlist=["Eligibility"]).Eligibility()
    m = dict(price=1.0, volume=500_000, rvol=1.5, change_pct=-0.03, avg20_volume=100_000)
    assert is_candidate(m, th)
    assert not is_candidate({**m, "price": 100.01}, th)
    assert not is_candidate({**m, "rvol": None}, th)
    assert not is_candidate({**m, "change_pct": 0.0299}, th)
    assert is_eligible(True, 1.0, 100_000, el)
    assert not is_eligible(False, 5, 1e6, el)
    assert not is_eligible(True, 0.99, 1e6, el)
    assert not is_eligible(True, 5, None, el)


def _intraday_store(cal, sym, sessions, spike_last=False):
    bars = []
    for d in sessions:
        s = cal.session(d)
        t = s.open_utc
        while t + timedelta(minutes=5) <= s.close_utc:
            bars.append({"t": iso(t), "o": 10, "h": 10.2, "l": 9.8, "c": 10, "v": 1000})
            t += timedelta(minutes=5)
    if spike_last:
        bars[-1] = {**bars[-1], "v": 10_000, "c": 10.5, "h": 10.6}
    return bars


def test_intraday_metrics_and_alert(conn, cal, settings):
    seed_symbols(conn, ["HOT"])
    _load(conn, cal, settings, {("HOT", "1Day"): synth_daily(cal, "HOT", D, 30, last_vol=1_000_000, last_close=11)}, ["HOT"])
    run_daily_scan(conn, cal, settings, NOW)
    # intraday on 2025-11-28 (early close 13:00 ET = 18:00Z); 12 prior sessions of history
    day = date(2025, 11, 28)
    sessions = cal.previous_sessions(day, 12) + [day]
    bars = _intraday_store(cal, "HOT", sessions)
    # truncate current session at 11:00 ET (16:00Z), make last bar a spike
    bars = [b for b in bars if not (b["t"].startswith("2025-11-28") and b["t"] >= "2025-11-28T16:00:00Z")]
    bars[-1] = {**bars[-1], "v": 10_000, "c": 10.5, "h": 10.6}
    now = datetime(2025, 11, 28, 16, 20, tzinfo=UTC)  # completed_end 16:00Z
    Collector(conn, FakeAlpaca({("HOT", "5Min"): bars}), cal, settings).collect("5Min", ["HOT"], now)
    out = run_intraday_scan(conn, cal, settings, now)
    assert out["with_data"] == 1 and out["new_alerts"] == 1
    import json
    m = json.loads(conn.execute("SELECT metrics_json FROM scan_results WHERE run_id LIKE 'intraday-%'").fetchone()[0])
    assert m["bar_ts"] == "2025-11-28T15:55:00Z"
    assert m["rvol_slot"] == pytest.approx(10.0)
    assert m["spike"] == pytest.approx(10.0)
    assert m["momentum_15m"] == pytest.approx(0.05)
    assert m["slot_samples"] == 12
    # rerun -> no duplicate alert
    assert run_intraday_scan(conn, cal, settings, now)["new_alerts"] == 0


def test_intraday_insufficient_slot_history_unavailable(conn, cal, settings):
    seed_symbols(conn, ["NEW"])
    conn.execute("INSERT INTO intraday_state VALUES('NEW',1,'2025-11-26','x','t')")
    day = date(2025, 11, 26)
    bars = _intraday_store(cal, "NEW", cal.previous_sessions(day, 3) + [day])
    Collector(conn, FakeAlpaca({("NEW", "5Min"): bars}), cal, settings).collect("5Min", ["NEW"], NOW)
    out = run_intraday_scan(conn, cal, settings, NOW)
    import json
    m = json.loads(conn.execute("SELECT metrics_json FROM scan_results WHERE run_id LIKE 'intraday-%'").fetchone()[0])
    assert m["rvol_slot"] is None and out["new_alerts"] == 0


def test_alert_cooldown_suppresses_repeats_without_deleting(conn):
    from scanner.scan import in_cooldown, insert_alert
    seed_symbols(conn, ["AAA"])
    now = datetime(2025, 11, 26, 16, 0, tzinfo=UTC)
    sd = "2025-11-26"
    ts = ["2025-11-26T15:00:00Z", "2025-11-26T15:05:00Z", "2025-11-26T15:30:00Z", "2025-11-26T15:35:00Z"]
    shown = []
    for t in ts:
        prev = in_cooldown(conn, "AAA", "intraday_volume", sd, t, 30)
        insert_alert(conn, now, "AAA", "intraday_volume", sd, t, 4.0, "sip", {"price": 10, "volume": 50_000},
                     suppressed=bool(prev))
        shown.append(prev is None)
    # 15:00 shown; 15:05 and 15:30 within 30 min of the last SHOWN (15:00) -> suppressed; 15:35 shown again.
    assert shown == [True, False, False, True]
    assert conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0] == 4          # nothing dropped
    # Re-processing an already-stored bar stays idempotent and does not look at itself.
    assert in_cooldown(conn, "AAA", "intraday_volume", sd, ts[0], 30) is None
    assert in_cooldown(conn, "AAA", "intraday_volume", sd, ts[1], 0) is None           # 0 disables
    # Another session / symbol is independent.
    assert in_cooldown(conn, "AAA", "intraday_volume", "2025-11-27", "2025-11-27T15:00:00Z", 30) is None


def test_intraday_evaluates_every_new_bar_not_only_the_newest(conn, cal, settings):
    """A 15-min timer sees 3 new 5-min bars; a spike on the middle one must still alert (audit P0)."""
    import json
    seed_symbols(conn, ["MID"])
    _load(conn, cal, settings, {("MID", "1Day"): synth_daily(cal, "MID", D, 30, last_vol=1_000_000, last_close=11)}, ["MID"])
    run_daily_scan(conn, cal, settings, NOW)
    day = date(2025, 11, 28)
    bars = _intraday_store(cal, "MID", cal.previous_sessions(day, 12) + [day])
    bars = [b for b in bars if not (b["t"].startswith("2025-11-28") and b["t"] >= "2025-11-28T16:00:00Z")]
    # first scan at 15:45 bar end (now 16:05Z -> completed_end 15:45Z)
    first_now = datetime(2025, 11, 28, 16, 5, tzinfo=UTC)
    Collector(conn, FakeAlpaca({("MID", "5Min"): bars}), cal, settings).collect("5Min", ["MID"], first_now)
    assert run_intraday_scan(conn, cal, settings, first_now)["new_alerts"] == 0
    # 15 minutes later: bars 15:45, 15:50, 15:55 are new; the spike is on 15:50 (NOT the newest)
    bars = [{**b, "v": 10_000} if b["t"] == "2025-11-28T15:50:00Z" else b for b in bars]
    now = datetime(2025, 11, 28, 16, 20, tzinfo=UTC)
    Collector(conn, FakeAlpaca({("MID", "5Min"): bars}), cal, settings).collect("5Min", ["MID"], now)
    out = run_intraday_scan(conn, cal, settings, now)
    assert out["bars_evaluated"] == 3 and out["new_alerts"] == 1
    a = conn.execute("SELECT bar_ts, details_json FROM alerts WHERE kind='intraday_volume'").fetchone()
    assert a[0] == "2025-11-28T15:50:00Z"
    d = json.loads(a[1])
    assert d["bar_end_utc"] == "2025-11-28T15:55:00Z" and d["detect_latency_s"] == 25 * 60
    # newest bar still describes the symbol in the ranking
    m = json.loads(conn.execute("SELECT metrics_json FROM scan_results WHERE run_id LIKE 'intraday-%' "
                                "ORDER BY run_id DESC").fetchone()[0])
    assert m["bar_ts"] == "2025-11-28T15:55:00Z"
    assert run_intraday_scan(conn, cal, settings, now)["new_alerts"] == 0      # idempotent


def test_daily_features_snapshot_point_in_time(conn, cal, settings):
    """Every eligible symbol gets one versioned feature row per session; re-scans never rewrite it (v0.11.0)."""
    import json
    seed_symbols(conn, ["HOT", "FLAT"])
    _load(conn, cal, settings, {("HOT", "1Day"): synth_daily(cal, "HOT", D, 30, last_vol=1_000_000, last_close=11),
                                ("FLAT", "1Day"): synth_daily(cal, "FLAT", D, 30)}, ["HOT", "FLAT"])
    out = run_daily_scan(conn, cal, settings, NOW)
    rows = conn.execute("SELECT symbol, feature_version, score_version, coverage, candidate, computed_at, features_json "
                        "FROM daily_features ORDER BY symbol").fetchall()
    assert out["features_written"] == 2 and [r[0] for r in rows] == ["FLAT", "HOT"]
    hot = json.loads(rows[1][6])
    assert rows[1][1] == "2" and rows[1][4] == 1 and "relative_trade_count" in hot and hot["rvol"] > 1 and "components" in hot and "extension_atr" in hot
    first_at = rows[1][5]
    again = run_daily_scan(conn, cal, settings, NOW)                       # re-scan: kept, not rewritten
    assert again["features_written"] == 0
    assert conn.execute("SELECT computed_at FROM daily_features WHERE symbol='HOT'").fetchone()[0] == first_at


def test_signal_states_written_with_age_and_transition_alert(conn, cal, settings):
    """R2: one research state per eligible symbol-session, insert-once, age carried over, alert only on transition."""
    import json
    seed_symbols(conn, ["HOT"])
    _load(conn, cal, settings, {("HOT", "1Day"): synth_daily(cal, "HOT", D, 30, last_vol=1_000_000, last_close=11)}, ["HOT"])
    out = run_daily_scan(conn, cal, settings, NOW)
    row = conn.execute("SELECT state, since, age, detail_json FROM signal_states WHERE symbol='HOT'").fetchone()
    assert row is not None and row[2] == 1 and isinstance(out["states"], dict)
    detail = json.loads(row[3])
    assert "supporting" in detail["state"] and detail["scores"]["version"] == "x1"
    stored = json.loads(conn.execute("SELECT metrics_json FROM scan_results WHERE symbol='HOT'").fetchone()[0])
    assert stored["setup"]["state"]["state"] == row[0]
    n_setup = conn.execute("SELECT COUNT(*) FROM alerts WHERE kind='setup'").fetchone()[0]
    run_daily_scan(conn, cal, settings, NOW)                                      # re-scan: nothing duplicated
    assert conn.execute("SELECT COUNT(*) FROM alerts WHERE kind='setup'").fetchone()[0] == n_setup
    assert conn.execute("SELECT COUNT(*) FROM signal_states").fetchone()[0] == 1
