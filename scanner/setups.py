"""Experimental decision-support layer (R2, SETUP_VERSION "x1"). See docs/FORMULAS.md §Setups.

Everything here is a RESEARCH aid computed from the same point-in-time daily window as the scanner
(the signal session + its 20 prior sessions; nothing after the session). It is NOT a trading instruction:
- scores are heuristic 0-100 ranks, not probabilities, and are not used for the default ranking;
- states carry their supporting/contradicting reasons, risks and invalidation rules;
- historical performance of each flag/state is measured by the backtest (labels INSUFFICIENT EVIDENCE /
  NOT VALIDATED until proven), never assumed.
Missing inputs give None / no flag, never 0 or a fabricated value. Unavailable data (quotes, spread, float,
market cap, fundamentals, news) is reported as unavailable, never guessed.
"""
from __future__ import annotations

from typing import Sequence

from .indicators import Bar, cmf, mean
from .signals import atr

SETUP_VERSION = "x1"

STATES = ("INSUFFICIENT DATA", "AVOID", "FAILED SETUP", "CHASE RISK", "BEARISH SETUP", "EXIT WATCH",
          "BULLISH SETUP", "TREND CONTINUATION", "SETUP FORMING", "EARLY WATCH")
# States that may create a transition alert (others are shown in the app only).
ALERT_STATES = ("BULLISH SETUP", "SETUP FORMING", "FAILED SETUP", "CHASE RISK", "EXIT WATCH", "BEARISH SETUP")

UNAVAILABLE = ["quote/spread", "float", "market cap", "fundamentals", "news/earnings calendar"]


def _c(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def early_flags(seq: Sequence[Bar], m: dict) -> dict:
    """Experimental early-opportunity / risk pattern flags for the LAST bar of `seq` (prior bars + signal bar)."""
    s = m.get("signals") or {}
    cur, prior = seq[-1], list(seq[:-1])
    out: dict = {}
    if len(prior) < 20 or m.get("avg20_volume") in (None, 0):
        return {"available": False}
    avg20 = m["avg20_volume"]
    chg = m.get("change_pct")
    a14 = atr(seq)
    a5 = atr(seq, 5)
    hi20 = max(b.high for b in prior[-20:])
    hi19_before_prev = max(b.high for b in prior[-20:-1])              # breakout level as of yesterday
    sma20 = mean([b.close for b in prior[-20:]])
    sma_first, sma_last = mean([b.close for b in prior[-20:-10]]), mean([b.close for b in prior[-10:]])
    lows_first, lows_last = min(b.low for b in prior[-20:-10]), min(b.low for b in prior[-10:])
    cmf10_now = cmf(list(seq[-10:]), 10)
    cmf10_then = cmf(list(seq[-15:-5]), 10)
    prev = prior[-1]
    prev_breakout = prev.close > hi19_before_prev
    vol_ratio = cur.volume / avg20
    consolidating = s.get("consolidating")
    out["available"] = True
    out["volatility_contraction"] = (a5 / a14 < 0.7) if (a5 and a14) else None
    out["volume_dry_up"] = bool(vol_ratio < 0.6 and consolidating) if consolidating is not None else None
    out["near_resistance"] = cur.close >= 0.97 * hi20 and not s.get("breakout_up")
    out["quiet_accumulation"] = bool(
        chg is not None and abs(chg) < 0.03 and (s.get("cmf20") or 0) > 0.05
        and (s.get("volume_acceleration") or 0) >= 1.2 and consolidating and (m.get("close_location") or 0) > 0
        and (s.get("trend_vs_sma20") or 0) >= 0)
    out["early_volume_expansion"] = bool(chg is not None and abs(chg) < 0.02 and (m.get("rvol") or 0) >= 2)
    out["improving_money_flow"] = ((cmf10_now - cmf10_then) > 0.1) if (cmf10_now is not None and cmf10_then is not None) else None
    out["pre_breakout_setup"] = bool(out["near_resistance"] and (out["volatility_contraction"] or consolidating)
                                     and (s.get("cmf20") or 0) >= 0)
    out["breakout_confirmation"] = bool(prev_breakout and cur.close >= hi19_before_prev and vol_ratio >= 1.0)
    out["failed_breakout"] = bool(prev_breakout and cur.close < hi19_before_prev)
    # Pullback/retest needs a breakout earlier than the 20-session window the scanner keeps: not computed (None)
    # until a longer point-in-time lookback is added. Never guessed.
    out["pullback_retest"] = None
    out["trend_continuation"] = bool(
        cur.close > sma20 and sma_last > sma_first and lows_last > lows_first and not s.get("overextended_up"))
    weak = [b for b in prior[-10:] if b.high > b.low and (2 * b.close - b.high - b.low) / (b.high - b.low) <= -0.5
            and b.volume >= avg20]
    out["distribution_proxy"] = len(weak) >= 3
    g = s.get("gap_pct")
    out["gap_fade"] = bool(g is not None and g >= 0.08 and (m.get("close_location") is not None)
                           and m["close_location"] <= -0.3)        # big gap up that closed near the day's low
    out["chase_risk"] = bool(s.get("overextended_up") or (
        (m.get("mfi14") or 0) >= 85 and (s.get("extension_atr") or 0) >= 2.5 and (s.get("trend_vs_sma20") or 0) >= 0.08))
    out["breakout_level"] = round(hi19_before_prev, 4)
    out["atr14"] = round(a14, 4) if a14 else None
    out["sma20"] = round(sma20, 4) if sma20 else None
    return out


def experimental_scores(m: dict, ef: dict) -> dict:
    """Separate 0-100 heuristics (EXPERIMENTAL, version x1): bullish, bearish, risk, strength, data quality.
    Direction (bullish/bearish) is kept apart from 'how unusual' (strength) and from risk."""
    s = m.get("signals") or {}
    chg, cl, c20 = m.get("change_pct"), m.get("close_location"), s.get("cmf20")
    tr, pa = s.get("trend_vs_sma20"), s.get("price_acceleration")
    rvol, z, va = m.get("rvol"), s.get("volume_z"), s.get("volume_acceleration")
    parts_b, parts_s = {}, {}

    def put(d, k, w, v):
        d[k] = round(w * _c(v), 2) if v is not None else None

    put(parts_b, "trend", 15, (tr / 0.10) if tr is not None else None)
    put(parts_s, "trend", 15, (-tr / 0.10) if tr is not None else None)
    put(parts_b, "close_location", 10, ((cl + 1) / 2) if cl is not None else None)
    put(parts_s, "close_location", 10, ((1 - cl) / 2) if cl is not None else None)
    put(parts_b, "money_flow", 15, (c20 / 0.3) if c20 is not None else None)
    put(parts_s, "money_flow", 15, (-c20 / 0.3) if c20 is not None else None)
    parts_b["breakout"] = 15.0 if s.get("breakout_up") else (0.0 if s.get("breakout_up") is not None else None)
    parts_s["breakdown"] = 15.0 if s.get("breakout_down") else (0.0 if s.get("breakout_down") is not None else None)
    parts_b["setup"] = (15.0 if (ef.get("pre_breakout_setup") or ef.get("quiet_accumulation") or ef.get("breakout_confirmation"))
                        else 0.0) if ef.get("available") else None
    parts_s["setup"] = (15.0 if (ef.get("distribution_proxy") or ef.get("failed_breakout")) else 0.0) if ef.get("available") else None
    put(parts_b, "acceleration", 10, (pa / 0.1) if pa is not None else None)
    put(parts_s, "acceleration", 10, (-pa / 0.1) if pa is not None else None)
    put(parts_b, "move", 10, (chg / 0.05) if chg is not None else None)
    put(parts_s, "move", 10, (-chg / 0.05) if chg is not None else None)
    up = chg is not None and chg > 0
    vol_conf = _c(((rvol or 0) - 1) / 2) if rvol is not None else None
    parts_b["volume_confirmation"] = round(10 * vol_conf, 2) if (vol_conf is not None and up) else (0.0 if vol_conf is not None else None)
    parts_s["volume_confirmation"] = round(10 * vol_conf, 2) if (vol_conf is not None and not up) else (0.0 if vol_conf is not None else None)

    strength = None
    if rvol is not None:
        strength = round(40 * _c(rvol / 5) + 30 * _c((z or 0) / 4) + 30 * _c(((va or 1) - 1) / 2), 2)

    risk_parts = {}
    dv, price = s.get("avg20_dollar_volume"), m.get("price")
    risk_parts["liquidity"] = (25 if dv < 1e6 else 15 if dv < 5e6 else 0) if dv is not None else None
    risk_parts["low_price"] = (25 if price < 2 else 15 if price < 5 else 0) if price is not None else None
    a = s.get("atr14_pct")
    risk_parts["volatility"] = (15 if a > 0.08 else 8 if a > 0.05 else 0) if a is not None else None
    ext = s.get("extension_atr")
    risk_parts["chase"] = (20 if ef.get("chase_risk") else 8 if (ext or 0) >= 2.5 else 0) if ef.get("available") else None
    g = s.get("gap_pct")
    risk_parts["gap"] = ((10 if abs(g) > 0.10 else 0) + (15 if ef.get("gap_fade") else 0)) if g is not None else None
    risk_parts["abnormal_move"] = (15 if (rvol or 0) >= 10 and abs(chg or 0) >= 0.3 else 0) if rvol is not None else None
    have = [v for v in risk_parts.values() if v is not None]
    risk = min(100.0, float(sum(have))) if have else None

    def total(parts):
        vals = [v for v in parts.values() if v is not None]
        return round(sum(vals), 2) if vals else None

    cov = round(sum(v is not None for v in parts_b.values()) / len(parts_b), 2)
    return {"version": SETUP_VERSION, "bullish": total(parts_b), "bearish": total(parts_s), "risk": risk,
            "strength": strength, "coverage": cov,
            "components": {"bullish": parts_b, "bearish": parts_s, "risk": risk_parts},
            "note": "EXPERIMENTAL heuristic ranks 0-100, not probabilities; not validated"}


def decide_state(m: dict, ef: dict, sc: dict, prev_state: str | None = None) -> dict:
    """Point-in-time research state with reasons, risks and invalidation. First matching rule wins (priority)."""
    s = m.get("signals") or {}
    price, dv = m.get("price"), s.get("avg20_dollar_volume")
    level, a14, sma20 = ef.get("breakout_level"), ef.get("atr14"), ef.get("sma20")
    pro, con, risks = [], [], []
    if (s.get("cmf20") or 0) > 0.05: pro.append("positive money flow proxy (CMF20 from OHLCV, not order flow)")
    if (s.get("cmf20") or 0) < -0.05: con.append("negative money flow proxy (CMF20)")
    if s.get("breakout_up"): pro.append("close above the 20-session high")
    if ef.get("volatility_contraction"): pro.append("volatility contraction (ATR5 < 0.7 x ATR14)")
    if ef.get("quiet_accumulation"): pro.append("quiet accumulation proxy: small move, rising volume, positive CMF")
    if ef.get("trend_continuation"): pro.append("rising 20-day trend with higher lows")
    if ef.get("distribution_proxy"): con.append("3+ high-volume weak closes in 10 sessions (distribution proxy)")
    if (s.get("trend_vs_sma20") or 0) < 0: con.append("below the 20-day average")
    if sc.get("risk") is not None and sc["risk"] >= 40: risks.append(f"risk score {sc['risk']:.0f}/100")
    if dv is not None and dv < 5e6: risks.append(f"low liquidity (avg ${dv / 1e6:.1f}M/day)")
    if price is not None and price < 5: risks.append(f"low price (${price:.2f})")
    if ef.get("chase_risk"): risks.append("price stretched far above its 20-day average (chase risk)")
    if s.get("gap_pct") is not None and abs(s["gap_pct"]) > 0.1: risks.append(f"large gap {s['gap_pct']:+.0%}")

    def out(state, invalidation=None, inv_level=None):
        chase = None
        if ef.get("chase_risk") and price is not None and sma20 is not None and sma20 > 0:
            distance = price / sma20 - 1.0
            extension = s.get("extension_atr")
            risk_level = ("HIGH" if distance >= 0.08 or (extension is not None and extension >= 3.0)
                          else "MEDIUM" if distance >= 0.05 or (extension is not None and extension >= 2.5)
                          else "LOW")
            guidance = ("Wait for a pullback toward SMA20; avoid chasing at this extended price."
                        if distance >= 0.15 else
                        "Wait for sideways consolidation or a pullback toward SMA20; avoid chasing.")
            chase = {"price": round(price, 4), "sma20": round(sma20, 4),
                     "distance_pct": round(distance, 6),
                     "extension_atr": round(extension, 3) if extension is not None else None,
                     "risk_level": risk_level, "guidance": guidance}
        return {"state": state, "version": SETUP_VERSION, "supporting": pro, "contradicting": con, "risks": risks,
                "invalidation": invalidation, "invalidation_level": (round(inv_level, 4) if inv_level else None),
                "chase_risk": chase, "unavailable_data": UNAVAILABLE,
                "validation": "NOT VALIDATED (research label)", "previous_state": prev_state}

    if not ef.get("available") or (sc.get("coverage") or 0) < 0.6:
        return out("INSUFFICIENT DATA")
    if (price is not None and price < 2) or (dv is not None and dv < 1e6) or (sc.get("risk") or 0) >= 60:
        return out("AVOID", "re-evaluated each session; liquidity/price/risk must improve")
    if ef.get("failed_breakout"):
        return out("FAILED SETUP", "a close back above the breakout level would void the failure", level)
    if ef.get("gap_fade"):
        risks.append("gap up faded into a weak close")
        return out("FAILED SETUP", "a close above the gap-day high would void the failure", None)
    if ef.get("chase_risk"):
        return out("CHASE RISK", "risk eases if price consolidates back toward the 20-day average", sma20)
    if (sc.get("bearish") or 0) >= 60 and (sc.get("bearish") or 0) > (sc.get("bullish") or 0) + 15:
        return out("BEARISH SETUP", "a close back above the 20-day average voids it", sma20)
    if prev_state in ("BULLISH SETUP", "TREND CONTINUATION") and (
            ((s.get("trend_vs_sma20") or 0) < 0) or ef.get("distribution_proxy")):
        return out("EXIT WATCH", "a close back above the 20-day average without distribution clears it", sma20)
    if ef.get("breakout_confirmation") or (s.get("breakout_up") and (sc.get("bullish") or 0) >= 60):
        return out("BULLISH SETUP", "a close back below the breakout level invalidates it", level)
    if ef.get("trend_continuation") and (sc.get("bullish") or 0) >= 45:
        return out("TREND CONTINUATION", "a close below the 20-day average invalidates it", sma20)
    if ef.get("pre_breakout_setup") or ef.get("pullback_retest"):
        inv = (level - a14) if (level and a14) else None
        return out("SETUP FORMING", "a close more than 1 ATR below the resistance/breakout level voids it", inv)
    if ef.get("quiet_accumulation") or ef.get("early_volume_expansion") or (ef.get("volume_dry_up") and ef.get("near_resistance")):
        return out("EARLY WATCH", "watch only; no setup yet", None)
    return {"state": None, "version": SETUP_VERSION}


def analyse(seq: Sequence[Bar], m: dict, prev_state: str | None = None) -> dict:
    ef = early_flags(seq, m)
    sc = experimental_scores(m, ef)
    st = decide_state(m, ef, sc, prev_state)
    return {"flags": ef, "scores": sc, "state": st}
