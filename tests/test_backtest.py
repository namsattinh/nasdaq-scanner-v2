"""Phase 5A backtesting engine: formulas, integrity (no look-ahead, splits, missing data), costs, resume."""
import json
from datetime import date, datetime, timezone

import pytest

from scanner.backtest import (HOLDING_PERIODS, BacktestConfig, Stat, _is_split_like, outcomes, run_backtest,
                              signal_flags)
from scanner.collector import Collector
from scanner.db import iso
from tests.conftest import FakeAlpaca, cal_et, seed_symbols

UTC = timezone.utc
END = date(2025, 11, 26)
NOW = datetime(2025, 11, 26, 22, 0, tzinfo=UTC)


def _bars(cal, closes, vols, opens=None, highs=None, lows=None, end=END):
    days = cal.previous_sessions(end, len(closes) - 1) + [end]
    out = []
    for i, d in enumerate(days):
        c = closes[i]; o = opens[i] if opens else c
        h = highs[i] if highs else max(o, c) * 1.01
        lo = lows[i] if lows else min(o, c) * 0.99
        t = datetime(d.year, d.month, d.day, tzinfo=cal_et())
        out.append({"t": iso(t), "o": o, "h": h, "l": lo, "c": c, "v": vols[i], "n": 1, "vw": c})
    return days, out


def _load(conn, cal, settings, store):
    seed_symbols(conn, sorted({k[0] for k in store}))
    Collector(conn, FakeAlpaca(store), cal, settings).collect("1Day", sorted({k[0] for k in store}), NOW)


def _rows(days, bars):
    return {d.isoformat(): {"open": b["o"], "high": b["h"], "low": b["l"], "close": b["c"]} for d, b in zip(days, bars)}


def test_outcomes_entry_next_open_mfe_mae_costs(cal):
    closes = [10.0] * 5 + [11.0, 12.0, 9.0, 12.5]
    opens = [10.0] * 5 + [10.5, 11.5, 11.0, 9.5]
    highs = [10.1] * 5 + [11.2, 13.0, 11.5, 12.6]
    lows = [9.9] * 5 + [10.4, 11.4, 8.0, 9.4]
    days, b = _bars(cal, closes, [1] * 9, opens, highs, lows)
    sess = [d.isoformat() for d in days]
    out, why = outcomes(_rows(days, b), sess, 4, cost=0.002)
    assert why is None
    net1, gross1, mfe1, mae1 = out[1]
    assert gross1 == pytest.approx(11.0 / 10.5 - 1)             # entry = NEXT open (10.5), not the signal close
    assert net1 == pytest.approx(gross1 - 0.002)
    assert mfe1 == pytest.approx(11.2 / 10.5 - 1) and mae1 == pytest.approx(10.4 / 10.5 - 1)
    net3, gross3, mfe3, mae3 = out[3]
    assert gross3 == pytest.approx(9.0 / 10.5 - 1)
    assert mfe3 == pytest.approx(13.0 / 10.5 - 1) and mae3 == pytest.approx(8.0 / 10.5 - 1)
    assert out[5] is None and out[20] is None                   # horizon not complete: None, never 0


def test_split_like_jumps_are_excluded(cal):
    assert _is_split_like(100.0, 50.0) and _is_split_like(10.0, 100.0) and _is_split_like(30.0, 10.05)
    assert not _is_split_like(10.0, 11.0)
    closes = [10.0] * 6 + [5.0, 5.1]                            # 2:1 split inside the window
    days, b = _bars(cal, closes, [1] * 8, opens=[10.0] * 6 + [5.0, 5.05])
    out, why = outcomes(_rows(days, b), [d.isoformat() for d in days], 4, cost=0.0)
    assert why == "corporate_action" and out[2] is None


def test_missing_bar_stops_longer_horizons(cal):
    closes = [10.0] * 10
    days, b = _bars(cal, closes, [1] * 10)
    rows = _rows(days, b)
    del rows[days[7].isoformat()]                               # gap at t+3
    out, why = outcomes(rows, [d.isoformat() for d in days], 4, cost=0.0)
    assert out[1] is not None and out[2] is not None and out[3] is None and out[5] is None


def test_stat_summary_formulas():
    s = Stat()
    for r in (0.10, -0.05, 0.02, -0.01):
        s.add(r, r, 0.0, 0.0)
    out = s.summary()
    assert out["n"] == 4 and out["mean_net"] == pytest.approx(0.015)
    assert out["win_rate"] == 0.5 and out["profit_factor"] == pytest.approx(0.12 / 0.06, abs=1e-3)
    assert out["insufficient_sample"] is True
    lo, hi = out["win_rate_ci95"]
    assert 0 < lo < 0.5 < hi < 1                                # Wilson interval
    assert out["median_net"] == pytest.approx(-0.01, abs=0.0025)  # lower median (even n), 0.25 % bins


def _universe(cal, settings, conn, n=45):
    # HOT spikes at index 25 and rises afterwards; FLAT never moves; MID drifts up slowly.
    closes = [10.0] * n; vols = [200_000] * n; opens = [10.0] * n
    closes[25], vols[25] = 11.0, 1_000_000
    for i in range(26, n):
        closes[i], opens[i] = 12.0, 12.0
    opens[26] = 11.0
    days, hot = _bars(cal, closes, vols, opens)
    _, flat = _bars(cal, [20.0] * n, [300_000] * n)
    _, mid = _bars(cal, [5 + 0.01 * i for i in range(n)], [250_000] * n)
    _load(conn, cal, settings, {("HOT", "1Day"): hot, ("FLAT", "1Day"): flat, ("MID", "1Day"): mid})
    return days


def test_run_backtest_end_to_end(conn, cal, settings):
    days = _universe(cal, settings, conn)
    rep = run_backtest(conn, cal, settings, BacktestConfig(cost_bps=0, slippage_bps=0))
    assert rep["coverage"]["symbols"] == 3 and rep["holding_periods"] == list(HOLDING_PERIODS)
    cand = rep["signal_evaluation"]["by_signal"]["daily_candidate"]
    assert cand["1"]["n"] == 1 and cand["1"]["mean_net"] == pytest.approx(12.0 / 11.0 - 1, abs=1e-6)
    assert "excess_vs_all_eligible" in cand["1"]
    assert rep["strategy"]["periods"] >= 1 and "equity_curve" in rep["strategy"]
    assert "not a guarantee" in rep["limitations"][0]
    assert rep["integrity"]["point_in_time"] is True
    json.dumps(rep)                                             # serialisable for storage/API


def test_costs_lower_net_returns(conn, cal, settings):
    _universe(cal, settings, conn)
    free = run_backtest(conn, cal, settings, BacktestConfig(cost_bps=0, slippage_bps=0))
    costly = run_backtest(conn, cal, settings, BacktestConfig(cost_bps=20, slippage_bps=10))
    a = free["signal_evaluation"]["by_signal"]["daily_candidate"]["1"]["mean_net"]
    b = costly["signal_evaluation"]["by_signal"]["daily_candidate"]["1"]["mean_net"]
    assert b == pytest.approx(a - 0.004)


def test_no_look_ahead_signals_unchanged_by_future_bars(conn, cal, settings):
    days = _universe(cal, settings, conn)
    cfg = BacktestConfig(end=days[25].isoformat())
    before = run_backtest(conn, cal, settings, cfg)["signal_evaluation"]["by_signal"]
    conn.execute("UPDATE bars SET volume=9000000, close=40 WHERE symbol='FLAT' AND session_date=?", (days[40].isoformat(),))
    after = run_backtest(conn, cal, settings, cfg)["signal_evaluation"]["by_signal"]
    assert set(before) == set(after)                            # which signals fired did not change
    assert before["daily_candidate"]["1"]["n"] == after["daily_candidate"]["1"]["n"] == 1


def test_checkpoint_resume_gives_identical_result(conn, cal, settings, tmp_path):
    _universe(cal, settings, conn)
    ck = str(tmp_path / "bt.json")
    full = run_backtest(conn, cal, settings, BacktestConfig())
    part = run_backtest(conn, cal, settings, BacktestConfig(), checkpoint_path=ck, stop_after_symbols=1)
    assert part["interrupted"] and (tmp_path / "bt.json").exists()
    resumed = run_backtest(conn, cal, settings, BacktestConfig(), checkpoint_path=ck)
    for k in ("signal_evaluation", "strategy", "coverage"):
        assert resumed[k] == full[k]
    assert not (tmp_path / "bt.json").exists()                  # removed after completion


def test_signal_flags_documented_names():
    m = {"candidate": True, "rvol": 4, "close_location": 0.7, "change_pct": 0.08, "mfi14": 85,
         "signals": {"unusual_volume": True, "breakout_up": True, "gap_up": True, "cmf20": 0.2,
                     "volume_acceleration": 2.5, "trend_vs_sma20": 0.1, "price_acceleration": 0.06}}
    f = set(signal_flags(m))
    assert {"daily_candidate", "rvol_ge_3", "buy_pressure_est", "momentum_up_5pct", "mfi_ge_80", "unusual_volume_z3",
            "breakout_up", "gap_up", "cmf_pos", "volume_accel_ge_2", "above_sma20", "price_accel_pos"} <= f
    assert "sell_pressure_est" not in f


def test_empty_db(conn, cal, settings):
    assert "error" in run_backtest(conn, cal, settings)


def test_weekly_storage_api_and_rollback_compat(conn, cal, settings):
    import dataclasses, hashlib
    from fastapi.testclient import TestClient
    from scanner.api import create_app
    from scanner.db import rollback_compatible, schema_version
    from scanner.workers import refresh_backtest
    _universe(cal, settings, conn)
    first = refresh_backtest(conn, cal, settings)
    assert first["ok"] and first["status"] == "ok"
    assert "skipped" in refresh_backtest(conn, cal, settings)            # weekly, not daily
    assert conn.execute("SELECT COUNT(*) FROM backtest_runs").fetchone()[0] == 1
    ok, _ = rollback_compatible(schema_version(conn), 1)                  # 0002 is additive: code rollback allowed
    assert ok
    tok = "t" * 20
    c = TestClient(create_app(dataclasses.replace(settings, api_token_sha256=hashlib.sha256(tok.encode()).hexdigest())))
    H = {"Authorization": f"Bearer {tok}"}
    assert c.get("/api/backtest").status_code == 401
    full = c.get("/api/backtest", headers=H).json()
    assert full["run"]["status"] == "ok" and "signal_evaluation" in full["report"]
    part = c.get("/api/backtest", params={"section": "strategy"}, headers=H).json()["report"]
    assert set(part) == {"strategy", "coverage", "config", "limitations", "generated_at"}
    assert c.get("/api/backtest/runs", headers=H).json()["runs"][0]["config"]["hold"] == 5


def test_strategy_is_long_only_on_up_move_candidates(conn, cal, settings):
    """Engine v2: a candidate that FELL is evaluated as a signal but never bought by the strategy (audit P0)."""
    n = 45
    closes = [10.0] * n; vols = [200_000] * n
    closes[25], vols[25] = 9.0, 1_000_000          # DROP: -10 % on 5x volume -> down-move daily candidate
    for i in range(26, n):
        closes[i] = 9.0
    days, drop = _bars(cal, closes, vols)
    _, flat = _bars(cal, [20.0] * n, [300_000] * n)
    _load(conn, cal, settings, {("DROP", "1Day"): drop, ("FLAT", "1Day"): flat})
    rep = run_backtest(conn, cal, settings, BacktestConfig(cost_bps=0, slippage_bps=0))
    assert rep["signal_evaluation"]["by_signal"]["daily_candidate"]["1"]["n"] == 1     # still evaluated
    picks = [p for row in rep["strategy"].get("equity_curve", []) for p in row["picks"]]
    assert "DROP" not in picks
    st_ = rep["state_transitions"]
    assert set(st_) >= {"counts", "watch_to_buy_conversion", "positions", "forward_returns_after_transition"}
    assert all(">" in k for k in st_["counts"])
    assert rep["engine_version"] == "6"


def test_overextension_flag_names():
    m = {"candidate": True, "change_pct": 0.12, "signals": {"overextended_up": True}}
    assert "overextended_up" in signal_flags(m)


def test_bh_and_newey_west_basics():
    from scanner.backtest import _bh, _nw_t
    q = _bh({"a": 0.01, "b": 0.04, "c": 0.5})
    assert q["a"] == pytest.approx(0.03) and q["b"] == pytest.approx(0.06) and q["c"] == pytest.approx(0.5)
    assert _nw_t([0.01] * 5, 0) is None                                   # < 10 observations
    xs = [0.01 + (0.001 if i % 2 else -0.001) for i in range(40)]
    t0, t4 = _nw_t(xs, 0), _nw_t(xs, 4)
    assert t0 > 0 and t4 > 0


def test_split_vs_genuine_crash_uses_dollar_volume():
    from scanner.backtest import _classify_jump
    avg_dv = 10.0 * 100_000                                               # $1M per day before
    split = {"open": 5.0, "close": 5.0, "volume": 200_000}                 # 2:1 split: price /2, volume x2 -> $1M
    crash = {"open": 5.0, "close": 4.8, "volume": 3_000_000}               # -50 % on 15x dollar volume
    spike = {"open": 16.0, "close": 16.5, "volume": 2_000_000}             # +60 %, not a split ratio
    assert _classify_jump(10.0, split, avg_dv) == "split"
    assert _classify_jump(10.0, crash, avg_dv) == "extreme_gap"
    assert _classify_jump(10.0, spike, avg_dv) == "extreme_gap"
    assert _classify_jump(10.0, {"open": 10.3, "close": 10.3, "volume": 1}, avg_dv) is None
    assert _classify_jump(10.0, crash, None) == "split"                   # no volume context -> conservative


def test_validation_section_verdicts_and_qqq(conn, cal, settings):
    days = _universe(cal, settings, conn)
    _, qqq = _bars(cal, [100 + 0.1 * i for i in range(45)], [1_000_000] * 45)
    conn.execute("INSERT INTO symbols(symbol,name,is_etf,is_common,classification,active,first_seen,last_seen,updated_at) "
                 "VALUES('QQQ','Invesco QQQ',1,0,'etf',1,'t','t','t')")
    Collector(conn, FakeAlpaca({("QQQ", "1Day"): qqq}), cal, settings).collect("1Day", ["QQQ"], NOW)
    rep = run_backtest(conn, cal, settings, BacktestConfig(cost_bps=0, slippage_bps=0))
    v = rep["validation"]
    assert v["benchmark_qqq_available"] is True and "Newey-West" in v["method"]
    t = v["tests"]["daily_candidate|5"]
    assert t["verdict"] == "INSUFFICIENT EVIDENCE" and t["excess_vs_qqq"] is not None
    assert "candidate_up|1" in v["tests"]
    assert set(v["cost_sensitivity_5d"]["all_eligible"]) == {"0bps", "20bps", "50bps", "100bps", "200bps"}
    assert len(v["rolling_walk_forward_score"]["folds"]) == 4
    json.dumps(rep)


def test_status_carries_compact_backtest_summary(conn, cal, settings):
    from scanner.api import build_status
    from scanner.workers import refresh_backtest
    _universe(cal, settings, conn)
    assert build_status(conn, settings)["workers"]["backtest"]["last_run"] is None
    refresh_backtest(conn, cal, settings, force=True)
    lr = build_status(conn, settings)["workers"]["backtest"]["last_run"]
    msg = json.loads(lr["message"])
    assert lr["status"] == "ok" and msg["engine"] == "6" and "verdicts" in msg and len(lr["message"]) < 1500


def test_backtest_reruns_once_after_engine_upgrade(conn, cal, settings):
    from scanner.workers import refresh_backtest
    _universe(cal, settings, conn)
    assert refresh_backtest(conn, cal, settings)["ok"]
    assert "skipped" in refresh_backtest(conn, cal, settings)                       # weekly
    conn.execute("UPDATE backtest_runs SET engine_version='old'")
    assert "skipped" not in refresh_backtest(conn, cal, settings)                   # engine changed -> rerun once
    assert "skipped" in refresh_backtest(conn, cal, settings)
