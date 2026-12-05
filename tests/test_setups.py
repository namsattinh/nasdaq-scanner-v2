"""Experimental research states (R2). SYNTHETIC scenarios through the production metrics code."""
import random

import pytest

from scanner import setups
from scanner.config import Settings
from scanner.scan import is_candidate, is_eligible, metrics_for_session

ST = Settings()


def run(bars, prev_state=None):
    window = [f"2026-10-{i + 1:02d}" for i in range(21)]
    d = {w: {"ts": w + "T21:00:00Z", "open": b[0], "high": b[1], "low": b[2], "close": b[3], "volume": b[4],
             "feed": "synthetic"} for w, b in zip(window, bars)}
    m = metrics_for_session("SYN", True, d, window, ST.thresholds)
    m["eligible"] = is_eligible(True, m["price"], m["avg20_volume"], ST.eligibility)
    m["candidate"] = m["eligible"] and is_candidate(m, ST.thresholds)
    su = m["setup"]
    if prev_state:
        su["state"] = setups.decide_state(m, su["flags"], su["scores"], prev_state)
    return m, su


def noisy(base, n, vol, drift=0.0, spread=0.01, seed=1):
    rnd = random.Random(seed)
    out, p = [], base
    for _ in range(n):
        o = p; c = p * (1 + drift + rnd.uniform(-spread, spread))
        out.append((o, max(o, c) * (1 + spread / 2), min(o, c) * (1 - spread / 2), c, int(vol * (1 + rnd.uniform(-0.15, 0.15)))))
        p = c
    return out


def test_breakout_from_base_is_bullish_setup_with_invalidation_level():
    b = noisy(30, 20, 800_000, 0.0, 0.007, seed=7)
    hi = max(x[1] for x in b); p = b[-1][3]
    b.append((p, hi * 1.07, p * 0.995, hi * 1.06, 3_600_000))
    m, su = run(b)
    assert su["state"]["state"] == "BULLISH SETUP" and su["state"]["invalidation_level"] is not None
    assert su["scores"]["bullish"] > su["scores"]["bearish"] and "not validated" in su["scores"]["note"]


def test_multi_day_run_is_chase_risk():
    b = noisy(10, 14, 1_000_000, 0.0, 0.01, seed=3) + noisy(10, 6, 2_500_000, 0.06, 0.01, seed=4)
    p = b[-1][3]
    b.append((p * 1.03, p * 1.13, p * 1.02, p * 1.12, 6_000_000))
    _, su = run(b)
    assert su["state"]["state"] == "CHASE RISK" and su["flags"]["chase_risk"] is True
    detail = su["state"]["chase_risk"]
    assert detail["price"] > detail["sma20"] > 0
    assert detail["distance_pct"] == pytest.approx(detail["price"] / detail["sma20"] - 1.0, abs=1e-4)
    assert detail["extension_atr"] is not None
    assert detail["risk_level"] in ("LOW", "MEDIUM", "HIGH")
    assert "avoid chasing" in detail["guidance"].lower()


def test_penny_illiquid_spike_is_avoid():
    b = noisy(1.15, 20, 150_000, 0.0, 0.03, seed=5)
    p = b[-1][3]
    b.append((p, p * 1.35, p * 0.98, p * 1.08, 2_400_000))
    _, su = run(b)
    assert su["state"]["state"] == "AVOID" and su["scores"]["risk"] >= 40
    assert any("low price" in r for r in su["state"]["risks"])


def test_failed_breakout_detected():
    b = noisy(20, 19, 700_000, 0.0, 0.005, seed=9)
    hi = max(x[1] for x in b); p = b[-1][3]
    b.append((p, hi * 1.04, p, hi * 1.03, 2_000_000))              # yesterday: breakout
    b.append((hi * 1.02, hi * 1.02, hi * 0.96, hi * 0.97, 1_500_000))  # today: back below the level
    _, su = run(b)
    assert su["flags"]["failed_breakout"] is True and su["state"]["state"] == "FAILED SETUP"


def test_quiet_accumulation_is_early_watch_or_forming_not_a_buy():
    b = noisy(20, 20, 600_000, 0.0, 0.006, seed=11)
    b = [(o, h, l, c, int(v * (1 + i * 0.03))) for i, (o, h, l, c, v) in enumerate(b)]
    p = b[-1][3]
    b.append((p, p * 1.022, p * 0.998, p * 1.02, 1_200_000))
    _, su = run(b)
    assert su["state"]["state"] in ("EARLY WATCH", "SETUP FORMING", None)
    assert su["state"]["state"] not in ("BULLISH SETUP", "CHASE RISK")


def test_exit_watch_needs_previous_bullish_state():
    b = noisy(50, 20, 900_000, 0.004, 0.008, seed=13)
    p = b[-1][3]
    b.append((p * 1.0, p * 1.005, p * 0.90, p * 0.905, 2_700_000))   # breaks below the 20-day average
    _, plain = run(b)
    _, after = run(b, prev_state="BULLISH SETUP")
    assert after["state"]["state"] in ("EXIT WATCH", "BEARISH SETUP", "FAILED SETUP")
    assert plain["state"]["state"] != "EXIT WATCH"


def test_insufficient_data_never_fabricates():
    window = [f"2026-10-{i + 1:02d}" for i in range(21)]
    d = {w: {"ts": w + "T21:00:00Z", "open": 10, "high": 10.1, "low": 9.9, "close": 10, "volume": 500_000,
             "feed": "synthetic"} for w in window[-5:]}                      # only 5 sessions
    m = metrics_for_session("NEW", True, d, window, ST.thresholds)
    su = m["setup"]
    assert su["flags"] == {"available": False} and su["state"]["state"] == "INSUFFICIENT DATA"
    assert "quote/spread" in su["state"]["unavailable_data"]


def test_gap_fade_is_failed_setup_and_calm_uptrend_is_not_chase():
    b = noisy(40, 20, 900_000, 0.0, 0.008, seed=21)
    p = b[-1][3]
    b.append((p * 1.18, p * 1.20, p * 1.06, p * 1.07, 5_000_000))       # big gap up, closes near the low
    _, su = run(b)
    assert su["flags"]["gap_fade"] is True and su["state"]["state"] == "FAILED SETUP"
    c = noisy(30, 20, 1_200_000, 0.004, 0.004, seed=22)                   # steady low-volatility uptrend
    p = c[-1][3]
    c.append((p, p * 1.008, p * 0.998, p * 1.006, 1_250_000))
    _, su2 = run(c)
    assert su2["flags"]["chase_risk"] is False and su2["state"]["state"] in ("TREND CONTINUATION", "BULLISH SETUP")
