import pytest

from scanner import indicators as ind
from scanner.indicators import Bar


def test_daily_rvol_requires_full_baseline():
    assert ind.daily_rvol(300, [100] * 19) is None
    assert ind.daily_rvol(300, [100] * 20) == pytest.approx(3.0)
    assert ind.daily_rvol(None, [100] * 20) is None
    assert ind.daily_rvol(300, [0] * 20) is None  # zero baseline -> unavailable, not inf/zero


def test_close_location_zero_range_is_none():
    assert ind.close_location(10, 10, 10) is None
    assert ind.close_location(12, 10, 12) == 1.0
    assert ind.close_location(12, 10, 10) == -1.0
    assert ind.close_location(12, 10, 11) == 0.0


def test_momentum_and_spike():
    assert ind.momentum(10.5, 10) == pytest.approx(0.05)
    assert ind.momentum(10.5, None) is None
    assert ind.volume_spike(600, [100] * 5) is None
    assert ind.volume_spike(600, [100] * 6) == pytest.approx(6.0)
    assert ind.intraday_slot_rvol(500, [100] * 9) is None
    assert ind.intraday_slot_rvol(500, [100] * 10) == pytest.approx(5.0)


def _bars(spec):
    return [Bar(str(i), o, h, l, c, v) for i, (o, h, l, c, v) in enumerate(spec)]


def test_cmf_standard_formula():
    bars = _bars([(10, 12, 10, 12, 100)] * 20)  # closes at high -> MFM=1
    assert ind.cmf(bars, 20) == pytest.approx(1.0)
    bars = _bars([(10, 12, 10, 10, 100)] * 10 + [(10, 12, 10, 12, 100)] * 10)
    assert ind.cmf(bars, 20) == pytest.approx(0.0)
    assert ind.cmf(bars[:19], 20) is None


def test_cmf_zero_range_bars_count_zero_and_zero_volume_none():
    bars = _bars([(10, 10, 10, 10, 100)] * 20)
    assert ind.cmf(bars, 20) == 0.0
    assert ind.cmf(_bars([(10, 12, 10, 12, 0)] * 20), 20) is None


def test_mfi_known_values():
    rising = _bars([(10 + i, 11 + i, 9 + i, 10 + i, 1000) for i in range(15)])
    assert ind.mfi(rising) == 100.0
    flat = _bars([(10, 11, 9, 10, 1000)] * 15)
    assert ind.mfi(flat) is None
    # Alternating up/down with equal flows -> 50-ish
    alt = _bars([(10, 11, 9, 10 + (i % 2), 1000) for i in range(15)])
    v = ind.mfi(alt)
    assert 40 < v < 60
    assert ind.mfi(alt[:14]) is None


def test_ad_line():
    bars = _bars([(10, 12, 10, 12, 100), (10, 12, 10, 10, 50)])
    assert ind.accumulation_distribution(bars) == pytest.approx(100 - 50)
    assert ind.accumulation_distribution([]) is None
