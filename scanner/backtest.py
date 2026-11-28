"""Advanced backtesting engine (Phase 5A). Specification: docs/BACKTESTING_SPEC.md.

Two clearly separated analyses, both point-in-time (only bars up to the signal session are used to
decide; prices after it are used only to measure the outcome):

1. SIGNAL EVALUATION: for every eligible symbol-session, the production signals and composite score are
   recomputed (same code as the live scan). Each event is followed forward:
     entry  = OPEN of the next session (the daily scan runs after the close + the 20-min SIP delay, so the
              next open is the first price a person could act on — never the signal bar's close);
     exit_h = CLOSE of session t+h, h in HOLDING_PERIODS;
     MFE/MAE = max(high)/entry - 1 and min(low)/entry - 1 over sessions t+1 .. t+h;
     net    = gross - round-trip costs (commission/spread bps + 2 x slippage bps).
   Results are grouped by signal type, pair combinations, score band, price/RVOL/volume/liquidity/
   volatility ranges, market regime and market direction. NO portfolio metrics are computed here.

2. STRATEGY BACKTEST (explicit rules, the only place where equity/drawdown/Sharpe/Sortino appear):
   every `hold` sessions, buy the top-N daily candidates by composite score at the next open with equal
   weight, exit at the close `hold` sessions later, pay costs; one sleeve, compounding, no leverage.
   Benchmark: the same schedule applied to ALL eligible stocks (equal weight).

Data integrity: raw (unadjusted) daily bars are stored, so a split shows up as a price jump. A holding
window containing an overnight move of more than SPLIT_JUMP (or a close-to-open ratio near a common split
ratio) is excluded and counted as `excluded_corporate_action`. Missing bars give None and are counted.

Memory: one symbol's bars at a time; group statistics use running sums plus fixed-width return
histograms (0.25 % bins) for medians/percentiles, so memory does not grow with the number of events.
A deterministic 10 % sample of events is kept for correlations, information coefficients and the
walk-forward score check. Checkpoint/resume every CHECKPOINT_EVERY symbols.
"""
from __future__ import annotations

import base64
import hashlib
import json
from array import array
import math
import os
import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import date
from itertools import combinations, groupby
from pathlib import Path

from .db import iso, utcnow
from .market_calendar import MarketCalendar
from .scan import is_candidate, is_eligible, metrics_for_session

ENGINE_VERSION = "6"   # v6: + live state-machine replay (state_transitions: WATCH->BUY conversion, lead time, flips, BUY->SELL). v5: + decision:buy/sell/hold flags (d1) and trade-count flags. v4: + R2 experimental flags/states (early:*, state:*). v3: session-clustered validation (NW t, BH-FDR, verdicts), QQQ, cost/spread sensitivity,
                      #     rolling walk-forward, split detection with dollar-volume check. v2: long-only strategy
HOLDING_PERIODS = (1, 2, 3, 5, 10, 20)
SPLIT_JUMP = 0.45                      # |open/prev_close - 1| above this inside a window = likely corporate action
SPLIT_RATIOS = (2, 3, 4, 5, 8, 10, 15, 20, 25, 30, 50)
HIST_MIN, HIST_MAX, HIST_STEP = -1.0, 2.0, 0.0025
N_BINS = int(round((HIST_MAX - HIST_MIN) / HIST_STEP))
SAMPLE_MOD = 10                        # keep events whose hash % 10 == 0 (10 % sample)
NAN = float("nan")
BENCHMARK_SYMBOL = "QQQ"                # market benchmark when its daily bars are collected (v0.11.0)
FDR_Q = 0.10                           # Benjamini-Hochberg false discovery rate for the verdicts
SPREAD_BPS_BY_LIQUIDITY = {"<$1M": 150, "$1-5M": 60, "$5-20M": 25, "$20-100M": 10, "$100M+": 4}  # assumed, round trip
MIN_GROUP_N = 30                       # below this a group is reported with "insufficient_sample"
CHECKPOINT_EVERY = 400


@dataclass
class BacktestConfig:
    cost_bps: float = 10.0             # round-trip commission + half-spread estimate, basis points
    slippage_bps: float = 5.0          # per side
    top_n: int = 5                     # strategy: names per entry
    hold: int = 5                      # strategy: holding sessions (must be one of HOLDING_PERIODS)
    in_sample_fraction: float = 0.6    # walk-forward split (chronological)
    start: str | None = None
    end: str | None = None

    def round_trip(self) -> float:
        return (self.cost_bps + 2 * self.slippage_bps) / 1e4

    def key(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()[:16]


# ------------------------------------------------------------------------------------------- statistics
class Stat:
    """Running statistics of net returns + gross mean, MFE/MAE means and a fixed-bin histogram."""

    __slots__ = ("n", "s", "s2", "pos", "neg", "wins", "gross", "mfe", "mae", "hist")

    def __init__(self):
        self.n = 0; self.s = 0.0; self.s2 = 0.0; self.pos = 0.0; self.neg = 0.0; self.wins = 0
        self.gross = 0.0; self.mfe = 0.0; self.mae = 0.0; self.hist: list[int] | None = None

    def add(self, net: float, gross: float, mfe: float, mae: float) -> None:
        self.n += 1; self.s += net; self.s2 += net * net; self.gross += gross; self.mfe += mfe; self.mae += mae
        if net > 0:
            self.pos += net; self.wins += 1
        elif net < 0:
            self.neg -= net
        if self.hist is None:
            self.hist = array("I", bytes(4 * N_BINS))           # 4 bytes per bin (compact)
        b = int((min(max(net, HIST_MIN), HIST_MAX - 1e-12) - HIST_MIN) / HIST_STEP)
        self.hist[b] += 1

    def merge_dict(self) -> dict:
        d = {k: getattr(self, k) for k in self.__slots__}
        d["hist"] = _b64(self.hist) if self.hist is not None else None
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Stat":
        st = cls()
        for k in cls.__slots__:
            setattr(st, k, d[k])
        if st.hist is not None:
            st.hist = _unb64("I", st.hist)
        return st

    def quantile(self, q: float) -> float | None:
        if not self.n or self.hist is None:
            return None
        target, acc = q * self.n, 0
        for i, c in enumerate(self.hist):
            acc += c
            if acc >= target:
                return round(HIST_MIN + (i + 0.5) * HIST_STEP, 6)
        return None

    def summary(self) -> dict:
        if self.n == 0:
            return {"n": 0}
        mean = self.s / self.n
        var = (self.s2 - self.n * mean * mean) / (self.n - 1) if self.n > 1 else None
        sd = math.sqrt(var) if var is not None and var > 0 else None
        p = self.wins / self.n
        z = 1.96
        # Wilson interval for the win rate; normal interval for the mean (large-sample).
        den = 1 + z * z / self.n
        centre = (p + z * z / (2 * self.n)) / den
        half = z * math.sqrt(p * (1 - p) / self.n + z * z / (4 * self.n * self.n)) / den
        out = {
            "n": self.n,
            "mean_net": round(mean, 6), "mean_gross": round(self.gross / self.n, 6),
            "median_net": self.quantile(0.5),
            "p10": self.quantile(0.1), "p25": self.quantile(0.25), "p75": self.quantile(0.75), "p90": self.quantile(0.9),
            "stdev": round(sd, 6) if sd else None,
            "mean_ci95": [round(mean - z * sd / math.sqrt(self.n), 6), round(mean + z * sd / math.sqrt(self.n), 6)] if sd else None,
            "win_rate": round(p, 4), "win_rate_ci95": [round(centre - half, 4), round(centre + half, 4)],
            "profit_factor": round(self.pos / self.neg, 3) if self.neg > 0 else None,
            "expectancy_net": round(mean, 6),
            "mfe_mean": round(self.mfe / self.n, 6), "mae_mean": round(self.mae / self.n, 6),
        }
        if self.n < MIN_GROUP_N:
            out["insufficient_sample"] = True
        return out

    def histogram(self, width: float = 0.01, lo: float = -0.3, hi: float = 0.3) -> dict:
        """Coarse distribution for charts: counts in `width` buckets between lo and hi, tails pooled."""
        if not self.hist:
            return {"edges": [], "counts": []}
        k = int(round(width / HIST_STEP))
        edges, counts = [], []
        under = over = 0
        for i in range(0, N_BINS, k):
            left = HIST_MIN + i * HIST_STEP
            c = sum(self.hist[i:i + k])
            if left + width <= lo:
                under += c
            elif left >= hi:
                over += c
            else:
                edges.append(round(left, 4)); counts.append(c)
        return {"edges": edges, "counts": counts, "below": under, "above": over, "width": width}


def _hset() -> dict[int, Stat]:
    return {h: Stat() for h in HOLDING_PERIODS}


# ------------------------------------------------------------------------------------------- features
def _bucket(v: float | None, edges: list[float], labels: list[str]) -> str | None:
    if v is None:
        return None
    for e, lab in zip(edges, labels):
        if v < e:
            return lab
    return labels[-1]


PRICE_B = ([5, 10, 20, 50, 1e18], ["1-5", "5-10", "10-20", "20-50", "50+"])
RVOL_B = ([1, 1.5, 2, 3, 5, 1e18], ["<1", "1-1.5", "1.5-2", "2-3", "3-5", "5+"])
VOL_B = ([2e5, 5e5, 1e6, 5e6, 1e18], ["<200k", "200k-500k", "500k-1M", "1M-5M", "5M+"])
LIQ_B = ([1e6, 5e6, 2e7, 1e8, 1e18], ["<$1M", "$1-5M", "$5-20M", "$20-100M", "$100M+"])
ATR_B = ([0.02, 0.04, 0.06, 0.1, 1e18], ["<2%", "2-4%", "4-6%", "6-10%", "10%+"])
SCORE_B = ([20, 40, 60, 80, 1e18], ["0-20", "20-40", "40-60", "60-80", "80-100"])


def signal_flags(m: dict) -> list[str]:
    """Named signal conditions of one eligible symbol-session (documented in docs/SIGNAL_EVALUATION.md)."""
    s = m.get("signals") or {}
    f = []
    if m.get("candidate"):
        f.append("daily_candidate")
        ch = m.get("change_pct")
        if ch is not None:
            f.append("candidate_up" if ch > 0 else "candidate_down")
    if m.get("rvol") is not None and m["rvol"] >= 3: f.append("rvol_ge_3")
    if s.get("unusual_volume"): f.append("unusual_volume_z3")
    if s.get("volume_acceleration") is not None and s["volume_acceleration"] >= 2: f.append("volume_accel_ge_2")
    cl = m.get("close_location")
    if cl is not None and cl >= 0.5: f.append("buy_pressure_est")
    if cl is not None and cl <= -0.5: f.append("sell_pressure_est")
    if m.get("change_pct") is not None and m["change_pct"] >= 0.05: f.append("momentum_up_5pct")
    if m.get("change_pct") is not None and m["change_pct"] <= -0.05: f.append("momentum_down_5pct")
    if s.get("price_acceleration") is not None and s["price_acceleration"] > 0.05: f.append("price_accel_pos")
    if s.get("cmf20") is not None and s["cmf20"] >= 0.1: f.append("cmf_pos")
    if s.get("cmf20") is not None and s["cmf20"] <= -0.1: f.append("cmf_neg")
    mfi = m.get("mfi14")
    if mfi is not None and mfi >= 80: f.append("mfi_ge_80")
    if mfi is not None and mfi <= 20: f.append("mfi_le_20")
    if s.get("breakout_up"): f.append("breakout_up")
    if s.get("breakout_down"): f.append("breakout_down")
    if s.get("consolidating"): f.append("after_consolidation")
    if s.get("gap_up"): f.append("gap_up")
    if s.get("gap_down"): f.append("gap_down")
    if s.get("relative_trade_count") is not None and s["relative_trade_count"] >= 2: f.append("rel_trade_count_ge_2")
    if s.get("trade_count_accel") is not None and s["trade_count_accel"] >= 1.5: f.append("trade_count_accel_ge_1_5")
    if s.get("overextended_up"): f.append("overextended_up")
    if s.get("overextended_down"): f.append("overextended_down")
    su = m.get("setup") or {}
    for k, v in (su.get("flags") or {}).items():          # R2 experimental early/risk flags -> "early:<flag>"
        if v is True and k != "available":
            f.append(f"early:{k}")
    stt = (su.get("state") or {}).get("state")            # R2 research state (no previous state in a backtest)
    if stt:
        f.append("state:" + stt.lower().replace(" ", "_"))
    from .decisions import backtest_flags                 # v5: holdings-independent BUY/SELL/HOLD conditions
    f.extend(backtest_flags(m))
    if s.get("trend_vs_sma20") is not None and s["trend_vs_sma20"] > 0: f.append("above_sma20")
    if s.get("trend_vs_sma20") is not None and s["trend_vs_sma20"] < 0: f.append("below_sma20")
    return f


SAMPLE_FEATURES = ("rvol", "volume_z", "volume_acceleration", "close_location", "change_pct", "price_acceleration",
                   "cmf20", "mfi14", "gap_pct", "atr14_pct", "trend_vs_sma20", "extension_atr", "relative_trade_count",
                   "trade_count_accel", "relative_trade_size", "score")


def _features(m: dict) -> dict:
    s = m.get("signals") or {}
    return {"rvol": m.get("rvol"), "volume_z": s.get("volume_z"), "volume_acceleration": s.get("volume_acceleration"),
            "close_location": m.get("close_location"), "change_pct": m.get("change_pct"),
            "price_acceleration": s.get("price_acceleration"), "cmf20": s.get("cmf20"), "mfi14": m.get("mfi14"),
            "gap_pct": s.get("gap_pct"), "atr14_pct": s.get("atr14_pct"), "trend_vs_sma20": s.get("trend_vs_sma20"),
            "extension_atr": s.get("extension_atr"), "relative_trade_count": s.get("relative_trade_count"),
            "trade_count_accel": s.get("trade_count_accel"), "relative_trade_size": s.get("relative_trade_size"),
            "score": (m.get("score") or {}).get("score")}


def _ratio_match(r: float) -> bool:
    for k in SPLIT_RATIOS:                # near-exact split ratios (forward or reverse)
        if abs(r * k - 1) < 0.02 or abs(r / k - 1) < 0.02:
            return True
    return False


def _is_split_like(prev_close: float, open_: float) -> bool:
    """Conservative rule used when no volume context is available: big jump OR split-ratio match."""
    if not prev_close or not open_:
        return False
    r = open_ / prev_close
    return abs(r - 1) > SPLIT_JUMP or _ratio_match(r)


def _classify_jump(prev_close: float, bar, avg_dollar_volume: float | None) -> str | None:
    """v0.11.0 corporate-action handling. Returns "split" (window excluded), "extreme_gap" (genuine large move,
    KEPT and counted) or None. A split changes price by a split ratio but leaves DOLLAR volume roughly normal;
    a genuine crash/spike at a split-like ratio comes with abnormal dollar volume. Without volume context
    (avg unknown) the old conservative rule applies."""
    if not prev_close or not bar["open"]:
        return None
    r = bar["open"] / prev_close
    big, ratio = abs(r - 1) > SPLIT_JUMP, _ratio_match(r)
    if not (big or ratio):
        return None
    vol = bar["volume"] if "volume" in bar.keys() else None
    if avg_dollar_volume and vol is not None:
        dv = bar["close"] * vol / avg_dollar_volume
        if ratio and 0.2 <= dv <= 5.0:
            return "split"
        return "extreme_gap" if big else None
    return "split"


def outcomes(bars: dict, sessions: list[str], i: int, cost: float,
             avg_dollar_volume: float | None = None) -> tuple[dict, str | None]:
    """Per holding period: (net, gross, mfe, mae) or None, plus a reason: an exclusion ("corporate_action",
    "missing_entry_bar", "no_next_session") or "extreme_gap" (a genuine large gap that was KEPT)."""
    out: dict[int, tuple | None] = {h: None for h in HOLDING_PERIODS}
    if i + 1 >= len(sessions):
        return out, "no_next_session"
    eb = bars.get(sessions[i + 1])
    sb = bars.get(sessions[i])
    if eb is None or not eb["open"] or eb["open"] <= 0:
        return out, "missing_entry_bar"
    note = None
    if sb is not None:
        j = _classify_jump(sb["close"], eb, avg_dollar_volume)
        if j == "split":
            return out, "corporate_action"
        note = note or ("extreme_gap" if j else None)
    entry = eb["open"]
    hi, lo, prev_close = -1e18, 1e18, None
    for k in range(1, max(HOLDING_PERIODS) + 1):
        if i + k >= len(sessions):
            break
        b = bars.get(sessions[i + k])
        if b is None:
            break                                     # gap in data: stop; longer horizons stay None
        if prev_close is not None:
            j = _classify_jump(prev_close, b, avg_dollar_volume)
            if j == "split":
                return {h: v if h < k else None for h, v in out.items()}, "corporate_action"
            note = note or ("extreme_gap" if j else None)
        hi = max(hi, b["high"]); lo = min(lo, b["low"]); prev_close = b["close"]
        if k in out:
            gross = b["close"] / entry - 1
            out[k] = (gross - cost, gross, hi / entry - 1, lo / entry - 1)
    return out, note


# ------------------------------------------------------------------------------------------- engine
@dataclass
class _State:
    done_symbols: list = field(default_factory=list)
    groups: dict = field(default_factory=dict)          # group name -> {h: Stat}
    pairs: dict = field(default_factory=dict)
    session_market: dict = field(default_factory=dict)  # session -> [sum change, count]
    session_bench: dict = field(default_factory=dict)   # session -> {h: [sum net, n]}
    candidate_events: list = field(default_factory=list)  # (session, score, symbol, (net per HOLDING_PERIODS))
    # 10 % sample stored column-wise in float arrays (NaN = unavailable): ~76 bytes/event instead of ~1 KB.
    sample_idx: list = field(default_factory=lambda: array("H"))
    sample_feat: dict = field(default_factory=lambda: {f: array("f") for f in SAMPLE_FEATURES})
    sample_ret: dict = field(default_factory=lambda: {str(h): array("f") for h in HOLDING_PERIODS})
    counts: dict = field(default_factory=lambda: {"events": 0, "excluded_corporate_action": 0,
                                                  "missing_entry_bar": 0, "no_next_session": 0,
                                                  "extreme_gap_kept": 0})
    # flag -> horizon -> session -> [sum net, n]: per-session means for session-clustered statistics
    session_flag: dict = field(default_factory=dict)
    symbols: int = 0
    trans: dict = field(default_factory=dict)            # state-machine study counters (v6)


class _Sim:
    """Per-symbol replay of the LIVE state machine (ideas_state.owned_step / unowned_step), one step per
    session, point-in-time. A BUY is assumed bought at the next open and then evaluated as a holding until the
    first SELL (any SELL subtype = full exit in this study)."""
    __slots__ = ("state", "pending", "held", "entry", "entry_i", "watch_i", "buy_i", "hist")

    def __init__(self):
        self.state, self.pending, self.held, self.entry = "NONE", 0, False, None
        self.entry_i = self.watch_i = self.buy_i = None
        self.hist: list = []


def _tc(st: _State, key: str, v: float = 1.0) -> None:
    st.trans[key] = st.trans.get(key, 0) + v


def _sim_step(st: _State, sim: _Sim, i: int, m: dict, out: dict, cost: float) -> None:
    from .ideas_state import owned_step, unowned_step
    su = m.get("setup") or {}
    fl, sc = su.get("flags") or {}, su.get("scores") or {}
    stt = (su.get("state") or {}).get("state")
    f = {**(m.get("signals") or {}), **{k: m.get(k) for k in ("close_location", "change_pct", "cmf20", "mfi14", "rvol")}}
    prev = sim.state
    if sim.held:
        upct = (m["price"] / sim.entry - 1) if (sim.entry and m.get("price")) else None
        r = owned_step("NONE" if prev not in ("HOLD", "SELL") else prev, sim.pending, True, stt, fl, sc, f, upct)
        new = r["state"] or "HELD-NE"            # held, not evaluable
    else:
        r = unowned_step(prev if prev in ("BUY", "WATCH") else "NONE", sim.pending, True, stt, fl, sc, f)
        new = r["state"] or "NONE"
    sim.pending = r.get("pending", 0)
    o10 = out.get(10)
    if o10 is not None and o10[0] >= 0.10:                     # big forward mover: was it flagged beforehand?
        _tc(st, "big_movers")
        if prev in ("BUY", "WATCH") or new in ("BUY", "WATCH"):
            _tc(st, "big_movers_flagged")
    if new != prev:
        _tc(st, f"n:{prev}>{new}")
        for h, o in out.items():
            if o is not None:
                _add(st.groups, f"transition:{prev}>{new}", h, o)
        if len(sim.hist) >= 2 and sim.hist[-2][1] == new and i - sim.hist[-2][0] <= 3:
            _tc(st, "flips_within_3")                           # A -> B -> A within 3 sessions
        sim.hist = (sim.hist + [(i, new)])[-3:]
        if new == "WATCH" and prev == "NONE":
            sim.watch_i = i; _tc(st, "watch_entries")
        if new == "BUY":
            _tc(st, "buy_entries")
            if prev == "WATCH" and sim.watch_i is not None:
                _tc(st, "watch_to_buy"); _tc(st, "watch_to_buy_lead_sessions", i - sim.watch_i)
            sim.buy_i = i
            if out.get(1) is not None:                         # bought at the next open
                sim.held, sim.entry, sim.entry_i = True, m["price"], i
                _tc(st, "positions_opened")
                if out.get(20) is not None:
                    _tc(st, "buy_hold20_sum", out[20][0]); _tc(st, "buy_hold20_n")
        if prev == "BUY" and new in ("WATCH", "NONE") and sim.buy_i is not None and i - sim.buy_i <= 5:
            _tc(st, "buy_short_lived")
        if new == "SELL" and sim.held:
            ret = (m["price"] / sim.entry - 1) - cost if sim.entry else None
            if ret is not None:
                _tc(st, "positions_closed"); _tc(st, "exit_ret_sum", ret); _tc(st, "exit_wins", ret > 0)
                _tc(st, "exit_hold_sessions", i - sim.entry_i)
            sim.held, sim.entry = False, None
            new = "NONE"
    sim.state = new


def _transition_report(st: _State) -> dict:
    t = st.trans
    g = {k[11:]: {str(h): s.summary() for h, s in hs.items() if h in (1, 5, 10, 20)}
         for k, hs in st.groups.items() if k.startswith("transition:")}
    div = lambda a, b: round(t.get(a, 0) / t[b], 4) if t.get(b) else None
    return {
        "note": ("Replay of the live state machine (ideas_state, strategy s1) per symbol, point-in-time. Forward "
                 "returns are net of the configured round-trip cost from the next open after the transition. "
                 "Technical transitions are not evidence of investment value; read the verdicts in `validation`."),
        "counts": {k[2:]: v for k, v in t.items() if k.startswith("n:")},
        "watch_entries": t.get("watch_entries", 0), "watch_to_buy_conversion": div("watch_to_buy", "watch_entries"),
        "watch_to_buy_mean_lead_sessions": div("watch_to_buy_lead_sessions", "watch_to_buy"),
        "buy_entries": t.get("buy_entries", 0), "buy_short_lived_rate": div("buy_short_lived", "buy_entries"),
        "flip_rate_per_transition": round(t.get("flips_within_3", 0) / max(sum(v for k, v in t.items() if k.startswith("n:")), 1), 4),
        "big_movers_10d": t.get("big_movers", 0), "big_movers_flagged_rate": div("big_movers_flagged", "big_movers"),
        "positions": {"opened": t.get("positions_opened", 0), "closed_by_sell": t.get("positions_closed", 0),
                      "mean_net_return_buy_to_sell": div("exit_ret_sum", "positions_closed"),
                      "win_rate_buy_to_sell": div("exit_wins", "positions_closed"),
                      "mean_sessions_held": div("exit_hold_sessions", "positions_closed"),
                      "mean_net_return_buy_and_hold_20": div("buy_hold20_sum", "buy_hold20_n")},
        "forward_returns_after_transition": g,
    }


def _add(groups: dict, name: str, h: int, o: tuple) -> None:
    g = groups.get(name)
    if g is None:
        g = groups[name] = _hset()
    g[h].add(*o)


def run_backtest(conn: sqlite3.Connection, cal: MarketCalendar, settings, cfg: BacktestConfig | None = None,
                 checkpoint_path: str | None = None, stop_after_symbols: int | None = None) -> dict:
    """Runs the full engine. With `checkpoint_path`, progress is saved every CHECKPOINT_EVERY symbols and
    resumed if the same config/engine version is found. `stop_after_symbols` simulates an interruption (tests)."""
    cfg = cfg or BacktestConfig()
    th, el = settings.thresholds, settings.eligibility
    lo, hi = conn.execute("SELECT MIN(session_date), MAX(session_date) FROM bars WHERE timeframe='1Day'").fetchone()
    if lo is None:
        return {"generated_at": iso(utcnow()), "error": "no daily bars"}
    sessions = [s.isoformat() for s in cal.sessions_between(date.fromisoformat(lo), date.fromisoformat(hi))]
    s0, s1 = cfg.start or sessions[0], cfg.end or sessions[-1]
    sig_idx = [i for i, s in enumerate(sessions) if s0 <= s <= s1 and i >= th.baseline_sessions]
    windows = {i: sessions[i - th.baseline_sessions:i + 1] for i in sig_idx}
    cost = cfg.round_trip()
    ck_key = f"{ENGINE_VERSION}-{cfg.key()}-{lo}-{hi}"

    st = _State()
    if checkpoint_path and Path(checkpoint_path).exists():
        try:
            d = json.loads(Path(checkpoint_path).read_text())
            if d.get("key") == ck_key:
                st = _load_state(d["state"])
        except (ValueError, KeyError):
            pass
    done = set(st.done_symbols)
    since_ck = 0
    cursor = conn.execute(
        """SELECT b.symbol, b.session_date, b.open, b.high, b.low, b.close, b.volume, b.feed, b.ts
           FROM bars b JOIN symbols s ON s.symbol=b.symbol
           WHERE b.timeframe='1Day' AND s.is_common=1 ORDER BY b.symbol, b.ts""")
    processed_now = 0
    for sym, rows in groupby(cursor, key=lambda r: r["symbol"]):
        if sym in done:
            for _ in rows:
                pass
            continue
        bars = {r["session_date"]: r for r in rows}
        st.symbols += 1
        sim = _Sim()
        for i in sig_idx:
            sess = sessions[i]
            if sess not in bars:
                continue
            m = metrics_for_session(sym, True, bars, windows[i], th, with_flow=True, with_signals=True)
            if m is None:
                continue
            if m["change_pct"] is not None:
                mk = st.session_market.setdefault(sess, [0.0, 0])
                mk[0] += m["change_pct"]; mk[1] += 1
            if not is_eligible(True, m["price"], m["avg20_volume"], el):
                continue
            m["candidate"] = is_candidate(m, th)
            out, why = outcomes(bars, sessions, i, cost, (m.get("signals") or {}).get("avg20_dollar_volume"))
            if why == "corporate_action":
                st.counts["excluded_corporate_action"] += 1
            elif why == "extreme_gap":
                st.counts["extreme_gap_kept"] = st.counts.get("extreme_gap_kept", 0) + 1
            elif why:
                st.counts[why] += 1
            st.counts["events"] += 1
            flags = signal_flags(m)
            feats = _features(m)
            sc = feats["score"]
            sig = m.get("signals") or {}
            dims = {
                "score": _bucket(sc, *SCORE_B), "price": _bucket(m["price"], *PRICE_B), "rvol": _bucket(m["rvol"], *RVOL_B),
                "volume": _bucket(m["volume"], *VOL_B), "liquidity": _bucket(sig.get("avg20_dollar_volume"), *LIQ_B),
                "volatility": _bucket(sig.get("atr14_pct"), *ATR_B),
            }
            for h, o in out.items():
                if o is None:
                    continue
                _add(st.groups, "all_eligible", h, o)
                b = st.session_bench.setdefault(sess, {})
                bh = b.setdefault(str(h), [0.0, 0]); bh[0] += o[0]; bh[1] += 1
                for fl in flags:
                    _add(st.groups, f"signal:{fl}", h, o)
                    ps = st.session_flag.setdefault(fl, {}).setdefault(str(h), {}).setdefault(sess, [0.0, 0])
                    ps[0] += o[0]; ps[1] += 1
                for a, c in combinations(sorted(flags), 2):
                    _add(st.pairs, f"{a}+{c}", h, o)
                for dim, lab in dims.items():
                    if lab is not None:
                        _add(st.groups, f"{dim}:{lab}", h, o)
            _sim_step(st, sim, i, m, out, cost)
            # Strategy universe: LONG only, so only candidates whose signal-day move was UP (engine v2).
            # Down-move candidates stay in the signal evaluation, where both directions are reported.
            if m["candidate"] and (m.get("change_pct") or 0) > 0:
                st.candidate_events.append((sess, sc, sym, tuple(out[h][0] if out[h] else None for h in HOLDING_PERIODS)))
            if int(hashlib.md5(f"{sym}{sess}".encode(), usedforsecurity=False).hexdigest(), 16) % SAMPLE_MOD == 0:
                st.sample_idx.append(i)
                for f in SAMPLE_FEATURES:
                    v = feats.get(f)
                    st.sample_feat[f].append(NAN if v is None else v)
                for h in HOLDING_PERIODS:
                    st.sample_ret[str(h)].append(out[h][0] if out[h] else NAN)
        st.done_symbols.append(sym)
        since_ck += 1; processed_now += 1
        if checkpoint_path and since_ck >= CHECKPOINT_EVERY:
            _save_checkpoint(checkpoint_path, ck_key, st); since_ck = 0
        if stop_after_symbols is not None and processed_now >= stop_after_symbols:
            if checkpoint_path:
                _save_checkpoint(checkpoint_path, ck_key, st)
            return {"interrupted": True, "symbols_done": len(st.done_symbols)}

    qqq = {r[0]: (r[1], r[2]) for r in conn.execute(
        "SELECT session_date, open, close FROM bars WHERE symbol=? AND timeframe='1Day'", (BENCHMARK_SYMBOL,))}
    report = _report(st, cfg, sessions, sig_idx)
    report["validation"] = _validation(st, cfg, sessions, sig_idx, qqq)
    report["state_transitions"] = _transition_report(st)
    if checkpoint_path:
        Path(checkpoint_path).unlink(missing_ok=True)
    return report


def _b64(a: array) -> str:
    """Compact binary encoding for checkpoints (no per-element Python objects; NaN preserved)."""
    return base64.b64encode(a.tobytes()).decode()


def _unb64(code: str, s: str) -> array:
    a = array(code)
    a.frombytes(base64.b64decode(s))
    return a


def _save_checkpoint(path: str, key: str, st: _State) -> None:
    tmp = path + ".tmp"
    d = {"done_symbols": st.done_symbols, "session_market": st.session_market, "session_bench": st.session_bench,
         "candidate_events": st.candidate_events, "counts": st.counts, "symbols": st.symbols,
         "session_flag": st.session_flag, "trans": st.trans,
         "sample_idx": _b64(st.sample_idx),
         "sample_feat": {k: _b64(a) for k, a in st.sample_feat.items()},
         "sample_ret": {k: _b64(a) for k, a in st.sample_ret.items()}}
    for coll in ("groups", "pairs"):
        d[coll] = {g: {str(h): s.merge_dict() for h, s in hs.items()} for g, hs in getattr(st, coll).items()}
    Path(tmp).write_text(json.dumps({"key": key, "state": d}))
    os.replace(tmp, path)


def _load_state(d: dict) -> _State:
    st = _State(done_symbols=d["done_symbols"], session_market=d["session_market"], session_bench=d["session_bench"],
                candidate_events=[(e[0], e[1], e[2], tuple(e[3])) for e in d["candidate_events"]],
                counts=d["counts"], symbols=d["symbols"], session_flag=d.get("session_flag", {}),
                trans=d.get("trans", {}))
    st.sample_idx = _unb64("H", d["sample_idx"])
    st.sample_feat = {k: _unb64("f", v) for k, v in d["sample_feat"].items()}
    st.sample_ret = {k: _unb64("f", v) for k, v in d["sample_ret"].items()}
    for coll in ("groups", "pairs"):
        setattr(st, coll, {g: {int(h): Stat.from_dict(s) for h, s in hs.items()} for g, hs in d[coll].items()})
    return st


# ------------------------------------------------------------------------------------------- reporting
def _spearman(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < MIN_GROUP_N:
        return None

    def ranks(v):
        order = sorted(range(n), key=lambda i: v[i])
        r = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    rx, ry = ranks(xs), ranks(ys)
    mx, my = sum(rx) / n, sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = math.sqrt(sum((a - mx) ** 2 for a in rx)); vy = math.sqrt(sum((b - my) ** 2 for b in ry))
    return round(cov / (vx * vy), 4) if vx and vy else None


def _pearson(xs, ys) -> float | None:
    n = len(xs)
    if n < MIN_GROUP_N:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    vx = math.sqrt(sum((a - mx) ** 2 for a in xs)); vy = math.sqrt(sum((b - my) ** 2 for b in ys))
    if not vx or not vy:
        return None
    return round(sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / (vx * vy), 4)


def _regimes(st: _State, sessions: list[str]) -> dict[str, str]:
    """Market regime per session from the equal-weight mean daily change of all scanned stocks (known at the
    close of that session): 'uptrend' if the 20-session cumulative mean change > 0, else 'downtrend';
    direction = sign of that session's mean change."""
    out, window = {}, []
    for s in sessions:
        mk = st.session_market.get(s)
        if not mk or not mk[1]:
            continue
        r = mk[0] / mk[1]
        window.append(r)
        window = window[-20:]
        trend = "uptrend" if sum(window) > 0 else "downtrend"
        out[s] = f"{trend}|{'up_day' if r > 0 else 'down_day'}"
    return out


def _report(st: _State, cfg: BacktestConfig, sessions: list[str], sig_idx: list[int]) -> dict:
    H = [str(h) for h in HOLDING_PERIODS]

    def table(groups: dict, min_n: int = 1) -> dict:
        return {g: {str(h): s.summary() for h, s in hs.items()} for g, hs in sorted(groups.items())
                if max(s.n for s in hs.values()) >= min_n}

    regimes = _regimes(st, sessions)
    idx, F, R = st.sample_idx, st.sample_feat, st.sample_ret
    nS = len(idx)

    def ok(v):
        return v == v                                    # not NaN

    reg_groups: dict = {}
    for j in range(nS):                                  # regime breakdown from the sample (session index kept)
        rg = regimes.get(sessions[idx[j]])
        if not rg:
            continue
        for part in rg.split("|"):
            for h in H:
                r = R[h][j]
                if ok(r):
                    _add(reg_groups, f"regime:{part}", int(h), (r, r + cfg.round_trip(), 0.0, 0.0))

    def pairs(xs, ys, sel=None):
        pts = [(xs[j], ys[j]) for j in range(nS) if ok(xs[j]) and ok(ys[j]) and (sel is None or sel(idx[j]))]
        return [p[0] for p in pts], [p[1] for p in pts]

    # Information coefficient + walk-forward on the sample (chronological split).
    cut_i = sig_idx[int(len(sig_idx) * cfg.in_sample_fraction)] if sig_idx else 0
    ic, wf = {}, {}
    for name in SAMPLE_FEATURES:
        ic[name] = {h: _spearman(*pairs(F[name], R[h])) for h in ("1", "5", "10")}
    band_lo = {"0-20": 0, "20-40": 20, "40-60": 40, "60-80": 60, "80-100": 80}
    for part, sel in (("in_sample", lambda i: i < cut_i), ("out_of_sample", lambda i: i >= cut_i)):
        wf[part] = {}
        for h in ("1", "5", "10"):
            xs, ys = pairs(F["score"], R[h], sel)
            bands = {}
            for lab_hi, lab in zip(SCORE_B[0], SCORE_B[1]):
                vals = [y for x, y in zip(xs, ys) if band_lo[lab] <= x < lab_hi]
                bands[lab] = {"n": len(vals), "mean_net": round(sum(vals) / len(vals), 6) if vals else None}
            wf[part][h] = {"ic_score": _spearman(xs, ys), "bands": bands}
    # Feature correlation matrix (redundancy) on the sample.
    corr = {}
    for a, b in combinations(SAMPLE_FEATURES, 2):
        c = _pearson(*pairs(F[a], F[b]))
        if c is not None:
            corr[f"{a}~{b}"] = c
    redundant = sorted([k for k, v in corr.items() if abs(v) >= 0.8])

    strategy = _strategy(st, cfg, sessions)
    all_elig = st.groups.get("all_eligible", _hset())
    sig_tables = table({k[7:]: v for k, v in st.groups.items() if k.startswith("signal:")})
    for name, hs in sig_tables.items():          # excess over the all-eligible benchmark (same horizon)
        for h, s in hs.items():
            b = all_elig[int(h)].summary()
            if s.get("n") and b.get("n"):
                s["excess_vs_all_eligible"] = round(s["mean_net"] - b["mean_net"], 6)
    dims = {}
    for k, v in st.groups.items():
        if ":" in k and not k.startswith(("signal:", "transition:")):
            d, lab = k.split(":", 1)
            dims.setdefault(d, {})[lab] = {str(h): s.summary() for h, s in v.items()}
    pairs = {k: v for k, v in table(st.pairs, MIN_GROUP_N).items()}
    top_pairs = sorted(pairs.items(), key=lambda kv: -(kv[1]["5"].get("mean_net") or -1e9) if kv[1]["5"].get("n", 0) >= MIN_GROUP_N else 1e9)[:25]

    return {
        "engine_version": ENGINE_VERSION, "config": asdict(cfg), "config_key": cfg.key(),
        "generated_at": iso(utcnow()),
        "coverage": {
            "sessions_total": len(sessions), "signal_sessions": len(sig_idx),
            "first_signal_session": sessions[sig_idx[0]] if sig_idx else None,
            "last_signal_session": sessions[sig_idx[-1]] if sig_idx else None,
            "symbols": st.symbols, **st.counts, "sample_events": nS,
            "candidate_events": len(st.candidate_events),
        },
        "holding_periods": list(HOLDING_PERIODS),
        "signal_evaluation": {
            "all_eligible": {h: all_elig[int(h)].summary() for h in H},
            "distribution_5d_all_eligible": all_elig[5].histogram(),
            "by_signal": sig_tables,
            "by_dimension": dims,
            "by_regime": {g: {h: {k: v for k, v in x.items() if k not in ("mfe_mean", "mae_mean", "mean_gross")}
                                 for h, x in hs.items()} for g, hs in table(reg_groups).items()},
            "top_combinations_5d": dict(top_pairs),
        },
        "score_analysis": {
            "information_coefficient": ic, "walk_forward": wf,
            "split_session": sessions[cut_i] if sig_idx else None,
            "feature_correlation": corr, "redundant_pairs_abs_ge_0_8": redundant,
            "note": ("Production weights are NOT changed by this report. A change needs better out-of-sample "
                     "results across several weekly runs (docs/SIGNAL_EVALUATION.md)."),
        },
        "strategy": strategy,
        "integrity": {
            "point_in_time": True, "entry": "next session open (signal known after close + data delay)",
            "prices": "raw (unadjusted) Alpaca SIP daily bars; windows with split-like jumps are excluded",
            "survivorship": "universe = common stocks in this database incl. archived; stocks delisted before collection began are missing",
            "classification": "today's classification (common/ADR), not historical",
            "costs": f"round trip {cfg.cost_bps} bps + slippage {cfg.slippage_bps} bps per side",
        },
        "limitations": [
            "Past results only; not a guarantee or a prediction. No trading is done by this system.",
            "History is limited to the collected window (about one year of daily bars); results by regime are therefore few.",
            "Survivorship and point-in-time universe are approximate (see integrity).",
            "Medians/percentiles come from 0.25 % histogram bins (approximate to ±0.125 %).",
            "Regime, IC, walk-forward and correlations use a deterministic 10 % sample of events.",
            "Groups with fewer than 30 events are marked insufficient_sample and must not be interpreted.",
        ],
    }


def _strategy(st: _State, cfg: BacktestConfig, sessions: list[str]) -> dict:
    h = str(cfg.hold)
    k_h = HOLDING_PERIODS.index(cfg.hold)
    by_sess: dict[str, list] = {}
    for sess, sc, sym, rets in st.candidate_events:
        if rets[k_h] is not None and sc is not None:
            by_sess.setdefault(sess, []).append((sc, sym, rets[k_h]))
    entries = [s for s in sessions if s in by_sess or s in st.session_bench]
    eq, bench, curve, rets_s, rets_b = 1.0, 1.0, [], [], []
    for k in range(0, len(entries), cfg.hold):                # non-overlapping: one cohort every `hold` sessions
        s = entries[k]
        picks = sorted(by_sess.get(s, []), key=lambda t: (-t[0], t[1]))[:cfg.top_n]
        r = sum(p[2] for p in picks) / len(picks) if picks else 0.0          # no picks -> cash (0 %)
        bh = st.session_bench.get(s, {}).get(h)
        rb = (bh[0] / bh[1]) if bh and bh[1] else 0.0
        eq *= 1 + r; bench *= 1 + rb
        rets_s.append(r); rets_b.append(rb)
        curve.append({"session": s, "equity": round(eq, 6), "benchmark": round(bench, 6), "picks": [p[1] for p in picks]})

    def dd(series):
        peak, worst = -1e18, 0.0
        for v in series:
            peak = max(peak, v); worst = min(worst, v / peak - 1)
        return round(worst, 6)

    def ratio(rs, downside=False):
        if len(rs) < 8:
            return None
        m = sum(rs) / len(rs)
        dev = [min(0.0, x) for x in rs] if downside else [x - m for x in rs]
        sd = math.sqrt(sum(d * d for d in dev) / (len(rs) - 1))
        return round(m / sd * math.sqrt(252 / cfg.hold), 3) if sd else None

    periods = len(rets_s)
    return {
        "rules": (f"Every {cfg.hold} sessions: buy the top {cfg.top_n} daily candidates by composite score at the next "
                  f"open (equal weight), sell at the close {cfg.hold} sessions later; costs included; one sleeve, "
                  "no leverage, cash when there are no candidates. Benchmark: same schedule, all eligible stocks."),
        "periods": periods,
        "total_return": round(eq - 1, 6), "benchmark_total_return": round(bench - 1, 6),
        "max_drawdown": dd([c["equity"] for c in curve]) if curve else None,
        "benchmark_max_drawdown": dd([c["benchmark"] for c in curve]) if curve else None,
        "win_rate_periods": round(sum(1 for r in rets_s if r > 0) / periods, 4) if periods else None,
        "sharpe_annualised": ratio(rets_s), "sortino_annualised": ratio(rets_s, downside=True),
        "benchmark_sharpe_annualised": ratio(rets_b),
        "equity_curve": curve,
        "note": "Sharpe/Sortino need at least 8 periods; with about one year of data they are indicative only.",
    }


# ------------------------------------------------------------------------------------------- validation (v3)
def _norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2))


def _nw_t(xs: list[float], lag: int) -> float | None:
    """t-statistic of the mean with a Newey-West (Bartlett) variance, for overlapping h-day outcomes."""
    n = len(xs)
    if n < 10:
        return None
    m = sum(xs) / n
    d = [x - m for x in xs]
    var = sum(v * v for v in d) / n
    for L in range(1, min(lag, n - 1) + 1):
        w = 1 - L / (lag + 1)
        var += 2 * w * sum(d[t] * d[t - L] for t in range(L, n)) / n
    if var <= 0:
        return None
    return m / math.sqrt(var / n)


def _bh(pvals: dict) -> dict:
    """Benjamini-Hochberg adjusted q-values for {key: p}."""
    items = sorted(((p, k) for k, p in pvals.items() if p is not None))
    m = len(items)
    q, prev = {}, 1.0
    for rank in range(m, 0, -1):
        p, k = items[rank - 1]
        prev = min(prev, p * m / rank)
        q[k] = prev
    return q


def _validation(st: _State, cfg: BacktestConfig, sessions: list[str], sig_idx: list[int], qqq: dict) -> dict:
    """Session-clustered evaluation of every signal flag against the all-eligible benchmark of the SAME session:
    one observation per session (cross-sectional correlation), Newey-West t for overlapping horizons,
    Benjamini-Hochberg FDR across all flag x horizon tests, chronological in/out-of-sample split.
    Verdicts are labels for research, never trading instructions."""
    pos = {s: i for i, s in enumerate(sessions)}
    cut = sessions[sig_idx[int(len(sig_idx) * cfg.in_sample_fraction)]] if sig_idx else None
    tests, pv = {}, {}
    for fl, by_h in st.session_flag.items():
        for h, by_s in by_h.items():
            xs, sess_used = [], []
            for sess in sorted(by_s):
                sf, nf = by_s[sess]
                b = st.session_bench.get(sess, {}).get(h)
                if not nf or not b or not b[1]:
                    continue
                xs.append(sf / nf - b[0] / b[1]); sess_used.append(sess)
            n_ev = sum(v[1] for v in by_s.values())
            t = _nw_t(xs, int(h) - 1)
            p = 2 * _norm_sf(abs(t)) if t is not None else None
            ins = [x for x, s in zip(xs, sess_used) if cut and s < cut]
            oos = [x for x, s in zip(xs, sess_used) if cut and s >= cut]
            mean = lambda v: (sum(v) / len(v)) if v else None
            vs_q = []
            for sess, (sf, nf) in by_s.items():
                i = pos.get(sess)
                if i is None or i + int(h) >= len(sessions) or not nf:
                    continue
                a, z = qqq.get(sessions[i + 1]), qqq.get(sessions[i + int(h)])
                if a and z and a[0]:
                    vs_q.append(sf / nf - (z[1] / a[0] - 1) - cfg.round_trip())
            key = f"{fl}|{h}"
            tests[key] = {"signal": fl, "horizon": int(h), "events": n_ev, "sessions": len(xs),
                          "mean_session_excess": round(mean(xs), 6) if xs else None,
                          "t_newey_west": round(t, 3) if t is not None else None,
                          "p_value": round(p, 5) if p is not None else None,
                          "in_sample_excess": round(mean(ins), 6) if ins else None,
                          "out_of_sample_excess": round(mean(oos), 6) if oos else None,
                          "oos_sessions": len(oos),
                          "excess_vs_qqq": round(mean(vs_q), 6) if vs_q else None}
            pv[key] = p
    q = _bh(pv)
    for key, r in tests.items():
        r["q_value_bh"] = round(q[key], 5) if key in q else None
        if r["events"] < MIN_GROUP_N or r["sessions"] < 20:
            v = "INSUFFICIENT EVIDENCE"
        elif r["q_value_bh"] is None or r["q_value_bh"] > FDR_Q:
            v = "NOT VALIDATED"
        elif (r["oos_sessions"] >= 20 and r["in_sample_excess"] is not None and r["out_of_sample_excess"] is not None
              and (r["in_sample_excess"] > 0) == (r["out_of_sample_excess"] > 0) == (r["mean_session_excess"] > 0)):
            v = "CONSISTENT OUT-OF-SAMPLE (statistical, not a guarantee)"
        else:
            v = "IN-SAMPLE ONLY (not confirmed out-of-sample)"
        r["verdict"] = v

    # Cost / spread sensitivity (5 sessions): net = gross - assumed round-trip cost.
    sens = {}
    for name in ("all_eligible", "signal:candidate_up", "signal:daily_candidate"):
        g = st.groups.get(name)
        if g and g[5].n:
            gm = g[5].summary().get("mean_gross")
            if gm is not None:
                sens[name] = {f"{c}bps": round(gm - c / 1e4, 6) for c in (0, 20, 50, 100, 200)}
    tier = {}
    for lab, bps in SPREAD_BPS_BY_LIQUIDITY.items():
        g = st.groups.get(f"liquidity:{lab}")
        if g and g[5].n:
            gm = g[5].summary().get("mean_gross")
            tier[lab] = {"n": g[5].n, "mean_gross": gm, "assumed_spread_bps": bps,
                         "mean_net_after_assumed_spread": round(gm - bps / 1e4 - cfg.round_trip(), 6) if gm is not None else None}

    # Rolling walk-forward of the composite score IC (4 chronological folds of the 10 % sample).
    idx, F, R = st.sample_idx, st.sample_feat, st.sample_ret
    folds = []
    if sig_idx:
        edges = [sig_idx[min(len(sig_idx) - 1, int(len(sig_idx) * k / 4))] for k in range(5)]
        edges[-1] = sig_idx[-1] + 1
        for k in range(4):
            lo, hi = edges[k], edges[k + 1]
            pts = [(F["score"][j], R["5"][j]) for j in range(len(idx))
                   if lo <= idx[j] < hi and F["score"][j] == F["score"][j] and R["5"][j] == R["5"][j]]
            folds.append({"fold": k + 1, "from": sessions[lo] if lo < len(sessions) else None,
                          "n": len(pts), "ic_score_5d": _spearman([a for a, _ in pts], [b for _, b in pts])})
    signs = [f["ic_score_5d"] for f in folds if f["ic_score_5d"] is not None]
    return {
        "method": ("one observation per session = mean net return of the flagged events minus the mean of ALL "
                   "eligible events that session (same horizon); Newey-West t with lag h-1; Benjamini-Hochberg "
                   f"q across all tests (FDR {FDR_Q}); in/out-of-sample split at {cut}"),
        "tests": dict(sorted(tests.items())),
        "benchmark_qqq_available": bool(qqq),
        "cost_sensitivity_5d": sens,
        "assumed_spread_by_liquidity_5d": tier,
        "rolling_walk_forward_score": {"folds": folds,
                                       "ic_sign_consistent": bool(signs) and (all(x > 0 for x in signs) or all(x < 0 for x in signs))},
        "note": "Verdicts are research labels. INSUFFICIENT EVIDENCE / NOT VALIDATED must not be used for decisions.",
    }
