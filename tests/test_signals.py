"""Phase 4 signals: every formula, the None rules and the explainable score."""
import math

import pytest

from scanner import signals as sig
from scanner.indicators import Bar


def bars(closes, vols=None, spread=0.02, opens=None):
    vols = vols or [100_000] * len(closes)
    out = []
    for i, c in enumerate(closes):
        o = opens[i] if opens else c
        out.append(Bar(f"t{i}", o, max(o, c) * (1 + spread), min(o, c) * (1 - spread), c, vols[i]))
    return out


def test_atr_true_range_and_insufficient():
    b = [Bar("a", 10, 11, 9, 10, 1), Bar("b", 12, 13, 11.5, 12.5, 1)]
    assert sig.true_range(b[1], 10) == pytest.approx(3.0)          # high - prev close
    assert sig.atr(b, period=14) is None
    seq = bars([10.0] * 15, spread=0.01)
    assert sig.atr(seq) == pytest.approx(10.1 - 9.9)


def test_volume_zscore():
    prior = [100, 200] * 10
    m, sd = 150, math.sqrt(sum((v - 150) ** 2 for v in prior) / 19)
    assert sig.volume_zscore(500, prior) == pytest.approx((500 - m) / sd)
    assert sig.volume_zscore(500, [100] * 20) is None                  # stdev 0 -> unavailable, not 0
    assert sig.volume_zscore(500, prior[:10]) is None                  # < 20 sessions


def test_gap_roc_and_acceleration():
    assert sig.gap_pct(10.5, 10) == pytest.approx(0.05)
    assert sig.gap_pct(None, 10) is None and sig.gap_pct(10, 0) is None
    closes = [10, 10, 10, 10, 10, 10, 11, 12, 13, 14, 15]
    assert sig.roc(closes, 5) == pytest.approx(15 / 10 - 1)
    assert sig.roc(closes, 5, offset=5) == pytest.approx(0.0)
    assert sig.roc(closes[:3], 5) is None


def test_daily_signals_breakout_consolidation_and_flags():
    closes = [10.0] * 20 + [11.0]
    vols = [100_000] * 20 + [600_000]
    opens = [10.0] * 20 + [10.4]
    s = sig.daily_signals(bars(closes, vols, spread=0.005, opens=opens), complete=True)
    assert s["breakout_up"] is True and s["breakout_down"] is False
    assert s["gap_pct"] == pytest.approx(0.04) and s["gap_up"] is True and s["gap_down"] is False
    assert s["consolidating"] is True                                  # flat 10 sessions before today
    assert s["volume_acceleration"] == pytest.approx((100_000 * 2 + 600_000) / 3 / 100_000)
    assert s["avg20_dollar_volume"] == pytest.approx(10.0 * 100_000)
    assert s["trend_vs_sma20"] == pytest.approx(0.1)
    assert s["volume_z"] is None and s["unusual_volume"] is None       # flat prior volume: stdev 0
    incomplete = sig.daily_signals(bars(closes[-5:], vols[-5:]), complete=False)
    assert incomplete["volume_acceleration"] is None and incomplete["breakout_up"] is None
    assert incomplete["cmf20"] is None and incomplete["atr14_pct"] is None


def test_daily_signals_use_only_given_bars():
    seq = bars([10.0] * 20 + [11.0])
    a = sig.daily_signals(seq, True)
    b = sig.daily_signals(list(seq), True)
    assert a == b                                     # pure function of the past window


def test_score_explainable_bounded_and_not_probability():
    s = {"volume_z": 8.0, "breakout_up": True, "breakout_down": False, "volume_acceleration": 5.0,
         "cmf20": 0.5, "avg20_dollar_volume": 50_000_000}
    out = sig.score(rvol=10, change_pct=0.2, close_location=1.0, sig=s)
    assert out["score"] == 100 and out["coverage"] == 1.0 and out["direction"] == "up"
    assert sum(out["components"].values()) == pytest.approx(out["score"])
    assert "not a probability" in out["note"]
    weak = sig.score(rvol=1.0, change_pct=0.001, close_location=-1.0, sig={})
    assert 0 <= weak["score"] < 10 and weak["coverage"] < 1
    assert weak["components"]["breakout"] is None                       # unknown, not 0
    down = sig.score(rvol=10, change_pct=-0.2, close_location=-1.0,
                     sig={**s, "breakout_up": False, "breakout_down": True, "cmf20": -0.5})
    assert down["score"] == 100 and down["direction"] == "down"         # symmetric: activity, not a buy signal
    assert sig.score(5, None, 0.5, s)["score"] is None


def test_vwap():
    b = [Bar("a", 10, 11, 9, 10, 100), Bar("b", 10, 13, 11, 12, 300)]
    assert sig.vwap(b) == pytest.approx((10 * 100 + 12 * 300) / 400)
    assert sig.vwap([]) is None and sig.vwap([Bar("a", 1, 1, 1, 1, 0)]) is None


def test_weights_sum_to_100():
    assert sum(sig.WEIGHTS.values()) == 100


def test_extension_atr_flags_stretch_but_not_score():
    # 20 flat sessions at 10, then a run-up: close far above SMA20 in ATR units.
    closes = [10.0] * 17 + [12.0, 13.5, 15.0, 16.0]          # multi-day run-up (v0.11.0 rule)
    s = sig.daily_signals(bars(closes, spread=0.01), complete=True)
    assert s["extension_atr"] is not None and s["extension_atr"] >= sig.OVEREXTENDED_ATR
    assert s["overextended_up"] is True and s["overextended_down"] is False
    sc = sig.score(2.0, 0.6, 0.5, s)
    assert "extension" not in " ".join(sc["components"])            # information only, weights unchanged
    flat = sig.daily_signals(bars([10.0] * 21, spread=0.01), complete=True)
    assert flat["overextended_up"] is False
    short = sig.daily_signals(bars([10.0] * 5), complete=False)
    assert short["extension_atr"] is None and short["overextended_up"] is None


def test_vwap_uses_bar_vwap_when_present_else_typical_price():
    a = Bar("a", 10, 11, 9, 10, 100, vwap=10.5)       # feed VWAP wins over typical price (10.0)
    b = Bar("b", 12, 12, 12, 12, 300)                  # no feed VWAP -> typical price 12
    z = Bar("z", 99, 99, 99, 99, 0, vwap=99)           # zero volume adds nothing
    assert sig.vwap([a, b, z]) == pytest.approx((10.5 * 100 + 12 * 300) / 400)


def test_fresh_breakout_from_tight_base_is_not_flagged_but_multi_day_stretch_is():
    base = [10.0] * 20
    fresh = sig.daily_signals(bars(base + [11.0], spread=0.005), complete=True)     # day 1 out of a tight base
    assert fresh["extension_atr"] >= sig.OVEREXTENDED_ATR and fresh["overextended_up"] is False
    run = sig.daily_signals(bars(base[:-3] + [11.0, 12.0, 13.0, 14.0], spread=0.005), complete=True)
    assert run["extension_atr_prev"] >= sig.OVEREXTENDED_PREV_ATR and run["overextended_up"] is True


def test_trade_count_features_use_executed_trades_and_need_full_baseline():
    base = [Bar(f"t{i}", 10, 10.2, 9.8, 10, 100_000, trades=1_000) for i in range(20)]
    cur = Bar("t20", 10, 10.5, 9.9, 10.4, 300_000, trades=4_000)
    out = sig.trade_count_signals(base + [cur], complete=True)
    assert out["relative_trade_count"] == pytest.approx(4.0)
    assert out["avg_trade_size"] == pytest.approx(75.0) and out["relative_trade_size"] == pytest.approx(0.75)
    assert out["trade_count_accel"] == pytest.approx((1000 + 1000 + 4000) / 3 / 1000)
    assert out["trade_count_z"] is None                              # zero variance baseline -> None, never infinite
    gap = base[:5] + [Bar("x", 10, 10, 10, 10, 1, trades=None)] + base[6:]
    assert sig.trade_count_signals(gap + [cur], complete=True)["relative_trade_count"] is None
    assert sig.trade_count_signals(base + [cur], complete=False)["relative_trade_count"] is None
