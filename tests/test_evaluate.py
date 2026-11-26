"""Point-in-time signal evaluation: same rule as the live scan, no look-ahead, correct forward returns."""
import json
from datetime import date, datetime, timezone

import pytest

from scanner import cli
from scanner.collector import Collector
from scanner.db import iso
from scanner.evaluate import evaluate
from scanner.scan import run_daily_scan
from tests.conftest import FakeAlpaca, cal_et, seed_symbols

UTC = timezone.utc
END = date(2025, 11, 26)
NOW = datetime(2025, 11, 26, 22, 0, tzinfo=UTC)


def _bars(cal, closes, vols, opens=None):
    days = cal.previous_sessions(END, len(closes) - 1) + [END]
    out = []
    for i, d in enumerate(days):
        c = closes[i]
        o = opens[i] if opens else c
        t = datetime(d.year, d.month, d.day, tzinfo=cal_et())
        out.append({"t": iso(t), "o": o, "h": max(o, c) * 1.01, "l": min(o, c) * 0.99, "c": c, "v": vols[i],
                    "n": 100, "vw": c})
    return days, out


def _setup(conn, cal, settings, n=40, sig=25):
    # HOT: flat 10.0 / 200k, spike at index `sig` (close 11, vol 1M), next open 11.0, then closes 12.0.
    closes = [10.0] * n
    vols = [200_000] * n
    opens = [10.0] * n
    closes[sig], vols[sig] = 11.0, 1_000_000
    for i in range(sig + 1, n):
        closes[i], opens[i] = 12.0, 12.0
    opens[sig + 1] = 11.0
    days, hot = _bars(cal, closes, vols, opens)
    _, flat = _bars(cal, [20.0] * n, [300_000] * n)
    seed_symbols(conn, ["HOT", "FLAT"])
    store = {("HOT", "1Day"): hot, ("FLAT", "1Day"): flat}
    Collector(conn, FakeAlpaca(store), cal, settings).collect("1Day", ["HOT", "FLAT"], NOW)
    return days


def test_evaluation_matches_live_rule_and_forward_returns(conn, cal, settings):
    days = _setup(conn, cal, settings)
    sig_day = days[25]
    rep = evaluate(conn, cal, settings)
    c = rep["candidates"]["all"]
    assert c["1"]["n"] == 1 and c["1"]["mean"] == pytest.approx(12.0 / 11.0 - 1, abs=1e-6)   # next open -> next close
    assert c["5"]["n"] == 1 and c["5"]["mean"] == pytest.approx(12.0 / 11.0 - 1, abs=1e-6)
    assert rep["candidates"]["up"]["1"]["n"] == 1 and rep["candidates"]["down"]["1"]["n"] == 0
    assert rep["candidates_per_session"]["sessions_with_candidates"] == 1
    # Same session through the LIVE scan code gives the same single candidate.
    now = datetime(sig_day.year, sig_day.month, sig_day.day, 23, 0, tzinfo=UTC)
    out = run_daily_scan(conn, cal, settings, now, session=sig_day)
    assert out["candidates"] == 1 and out["top"] == ["HOT"]
    # Baseline includes every eligible symbol-session (FLAT returns 0 -> hit rate < 1).
    assert rep["baseline_eligible"]["1"]["n"] > c["1"]["n"] and rep["baseline_eligible"]["1"]["hit_rate"] < 1


def test_no_look_ahead_future_bars_do_not_change_signals(conn, cal, settings):
    days = _setup(conn, cal, settings)
    before = evaluate(conn, cal, settings, end=days[25])
    # Make a huge spike AFTER the evaluation window: must not affect earlier signals.
    conn.execute("UPDATE bars SET volume=9000000, close=30 WHERE symbol='FLAT' AND session_date=?", (days[35].isoformat(),))
    after = evaluate(conn, cal, settings, end=days[25])
    assert before["candidates"]["all"]["1"]["n"] == after["candidates"]["all"]["1"]["n"] == 1
    assert before["signal_range"] == after["signal_range"]


def test_incomplete_horizon_is_none_not_zero(conn, cal, settings):
    days = _setup(conn, cal, settings, n=30, sig=25)     # only 4 sessions after the signal
    rep = evaluate(conn, cal, settings)
    assert rep["candidates"]["all"]["1"]["n"] == 1
    assert rep["candidates"]["all"]["5"]["n"] == 0 and rep["candidates"]["all"]["5"]["mean"] is None


def test_delisted_symbols_are_included(conn, cal, settings):
    _setup(conn, cal, settings)
    conn.execute("UPDATE symbols SET active=0 WHERE symbol='HOT'")   # archived later: still evaluated (point-in-time)
    rep = evaluate(conn, cal, settings)
    assert rep["candidates"]["all"]["1"]["n"] == 1 and rep["symbols_scanned"] == 2


def test_cli_evaluate_publishes_report_and_api_serves_it(conn, cal, settings, capsys):
    _setup(conn, cal, settings)
    assert cli.main(["--db", settings.db_path, "evaluate"]) == 0
    row = conn.execute("SELECT value FROM kv WHERE key='evaluation.latest'").fetchone()
    assert json.loads(row[0])["candidates"]["all"]["1"]["n"] == 1
    assert "limitations" in json.loads(row[0])


def test_empty_database(conn, cal, settings):
    assert "error" in evaluate(conn, cal, settings)
