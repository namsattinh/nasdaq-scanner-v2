"""Audit 2026-11-26. SYNTHETIC scenarios (not market data) run through the real production functions (scan.metrics_for_session)."""
import json, sys, random
import os; sys.path.insert(0, os.getcwd())  # run from the repository root
from scanner.scan import metrics_for_session, is_eligible, is_candidate
from scanner.config import Settings
from scanner.backtest import signal_flags
st = Settings(); th = st.thresholds
random.seed(7)
def run(name, bars):
    # bars: list of (o,h,l,c,v), 21 sessions: 20 baseline + signal day
    window = [f"2026-10-{i+1:02d}" for i in range(21)]
    d = {w: {"ts": w+"T21:00:00Z", "open": b[0], "high": b[1], "low": b[2], "close": b[3], "volume": b[4], "feed": "synthetic"} for w, b in zip(window, bars)}
    m = metrics_for_session("SYN", True, d, window, th)
    m["eligible"] = is_eligible(True, m["price"], m["avg20_volume"], st.eligibility)
    m["candidate"] = m["eligible"] and is_candidate(m, th)
    s = m["signals"]; sc = m["score"]
    keep = {k: m[k] for k in ("price","volume","rvol","avg20_volume","change_pct","close_location","cmf20","mfi14","eligible","candidate")}
    keep.update({k: s[k] for k in ("volume_z","volume_acceleration","roc5","price_acceleration","breakout_up","breakout_down","consolidating","consolidation_range_atr","trend_vs_sma20","atr14_pct","gap_pct","avg20_dollar_volume","extension_atr","overextended_up")})
    keep["score"] = sc["score"]; keep["direction"] = sc["direction"]; keep["components"] = sc["components"]; keep["coverage"] = sc["coverage"]
    keep["flags"] = signal_flags(m)
    print(json.dumps({"scenario": name, **{k: (round(v,4) if isinstance(v,float) else v) for k,v in keep.items()}}))
def noisy(base, n, vol, drift=0.0, spread=0.01, vjit=0.15):
    out=[]; p=base
    for i in range(n):
        o=p; c=p*(1+drift+random.uniform(-spread,spread)); h=max(o,c)*(1+spread/2); l=min(o,c)*(1-spread/2)
        out.append((o,h,l,c,int(vol*(1+random.uniform(-vjit,vjit))))); p=c
    return out
# 1 quiet accumulation: tight range, volume slowly rising, small up close near high
b = noisy(20, 20, 600_000, 0.0, 0.006); b=[(o,h,l,c,int(v*(1+i*0.03))) for i,(o,h,l,c,v) in enumerate(b)]
p=b[-1][3]; b.append((p, p*1.022, p*0.998, p*1.02, 1_200_000)); run("1_quiet_accumulation", b)
# 2 breakout after consolidation with strong volume
b = noisy(30, 20, 800_000, 0.0, 0.007); hi=max(x[1] for x in b); p=b[-1][3]
b.append((p, hi*1.07, p*0.995, hi*1.06, 3_600_000)); run("2_breakout", b)
# 3 overextended: strong run-up already, then another +12% day
b = noisy(10, 14, 1_000_000, 0.0, 0.01) + noisy(10, 6, 2_500_000, 0.06, 0.01); p=b[-1][3]
b.append((p*1.03, p*1.13, p*1.02, p*1.12, 6_000_000)); run("3_overextended_chase_risk", b)
# 4 volume spike, low price, illiquid
b = noisy(1.15, 20, 150_000, 0.0, 0.03, 0.5); p=b[-1][3]
b.append((p, p*1.35, p*0.98, p*1.08, 2_400_000)); run("4_unreliable_spike_low_price", b)
# 5 distribution / loss of momentum: uptrend then high volume, close near low, failing
b = noisy(50, 20, 900_000, 0.004, 0.008); p=b[-1][3]
b.append((p*1.01, p*1.025, p*0.955, p*0.958, 2_700_000)); run("5_distribution_momentum_loss", b)
