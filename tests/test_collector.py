from datetime import date, datetime, timedelta, timezone

import pytest

from scanner.alpaca import AuthError
from scanner.collector import Collector, backoff_delay
from scanner.db import iso
from tests.conftest import FakeAlpaca, seed_symbols, synth_daily

UTC = timezone.utc
# Wed 2025-11-26 22:00Z: session 11-26 closed 21:00Z; completed_end = 21:40Z.
NOW = datetime(2025, 11, 26, 22, 0, tzinfo=UTC)


def _store(cal, syms, end=date(2025, 11, 26), n=40):
    return {(s, "1Day"): synth_daily(cal, s, end, n) for s in syms}


def test_initial_backfill_and_checkpoint(conn, cal, settings):
    seed_symbols(conn, ["AAA", "BBB"])
    fake = FakeAlpaca(_store(cal, ["AAA", "BBB"]))
    res = Collector(conn, fake, cal, settings).collect("1Day", ["AAA", "BBB"], NOW)
    assert res.bars_written == 80 and not res.failed
    st = conn.execute("SELECT last_ts FROM scan_state WHERE symbol='AAA'").fetchone()[0]
    assert st.startswith("2025-11-26")
    # initial window capped at 365 days
    start = fake.calls[0][2]
    assert start == iso(NOW - timedelta(days=365))


def test_unfinished_daily_bar_excluded(conn, cal, settings):
    seed_symbols(conn, ["AAA"])
    fake = FakeAlpaca(_store(cal, ["AAA"]))
    early = datetime(2025, 11, 26, 20, 30, tzinfo=UTC)  # before close+delay
    Collector(conn, fake, cal, settings).collect("1Day", ["AAA"], early)
    assert conn.execute("SELECT MAX(session_date) FROM bars").fetchone()[0] == "2025-11-25"


def test_overlap_and_idempotent_rerun(conn, cal, settings):
    seed_symbols(conn, ["AAA"])
    fake = FakeAlpaca(_store(cal, ["AAA"]))
    col = Collector(conn, fake, cal, settings)
    col.collect("1Day", ["AAA"], NOW)
    n1 = conn.execute("SELECT COUNT(*) FROM bars").fetchone()[0]
    col.collect("1Day", ["AAA"], NOW)
    assert conn.execute("SELECT COUNT(*) FROM bars").fetchone()[0] == n1
    # second call window starts 3 days before checkpoint
    assert fake.calls[1][2] == "2025-11-23T05:00:00Z"


def test_auth_failure_aborts_without_symbol_failures(conn, cal, settings):
    seed_symbols(conn, ["AAA"])
    fake = FakeAlpaca(_store(cal, ["AAA"]))
    fake.auth_fail = True
    with pytest.raises(AuthError):
        Collector(conn, fake, cal, settings).collect("1Day", ["AAA"], NOW)
    assert conn.execute("SELECT COUNT(*) FROM scan_state").fetchone()[0] == 0


def test_mixed_batch_failure_retries_per_symbol_and_backoff(conn, cal, settings):
    syms = ["AAA", "BBB", "CCC"]
    seed_symbols(conn, syms)
    fake = FakeAlpaca(_store(cal, syms))
    fake.fail_symbols = {"BBB"}
    res = Collector(conn, fake, cal, settings).collect("1Day", syms, NOW)
    assert set(res.ok) == {"AAA", "CCC"} and set(res.failed) == {"BBB"}
    row = conn.execute("SELECT failures,next_retry_at,last_ts,status FROM scan_state WHERE symbol='BBB'").fetchone()
    assert row["failures"] == 1 and row["next_retry_at"] is None and row["last_ts"] is None  # cycle 0
    # failures 2 -> 0 cycles, 3 -> 1 cycle (1 day capped to 6h)
    col = Collector(conn, fake, cal, settings)
    col.collect("1Day", ["BBB"], NOW)
    col.collect("1Day", ["BBB"], NOW)
    row = conn.execute("SELECT failures,next_retry_at FROM scan_state WHERE symbol='BBB'").fetchone()
    assert row["failures"] == 3 and row["next_retry_at"] == iso(NOW + timedelta(hours=6))
    res = col.collect("1Day", ["BBB"], NOW + timedelta(hours=1))
    assert res.skipped_backoff == ["BBB"]
    # recovery resets failures
    fake.fail_symbols = set()
    col.collect("1Day", ["BBB"], NOW + timedelta(hours=7))
    row = conn.execute("SELECT failures,status FROM scan_state WHERE symbol='BBB'").fetchone()
    assert row["failures"] == 0 and row["status"] == "ok"


def test_backoff_schedule():
    cad = timedelta(minutes=15)
    assert [backoff_delay(n, cad) for n in range(1, 7)] == [
        timedelta(0), timedelta(0), timedelta(minutes=15), timedelta(minutes=45), timedelta(minutes=105),
        timedelta(minutes=105)]
    assert backoff_delay(5, timedelta(days=1)) == timedelta(hours=6)


def test_checkpoint_not_advanced_on_failure(conn, cal, settings):
    seed_symbols(conn, ["AAA"])
    fake = FakeAlpaca(_store(cal, ["AAA"]))
    col = Collector(conn, fake, cal, settings)
    col.collect("1Day", ["AAA"], NOW - timedelta(days=1))
    before = conn.execute("SELECT last_ts FROM scan_state WHERE symbol='AAA'").fetchone()[0]
    fake.fail_symbols = {"AAA"}
    col.collect("1Day", ["AAA"], NOW)
    assert conn.execute("SELECT last_ts FROM scan_state WHERE symbol='AAA'").fetchone()[0] == before


def test_batch_planning_mixed_window(conn, cal, settings):
    col = Collector(conn, None, cal, settings)
    t = NOW
    starts = {"A": t - timedelta(days=4), "B": t - timedelta(days=30), "C": t - timedelta(days=365), "D": t - timedelta(days=364)}
    batches = col.plan_batches(starts)
    groups = [sorted(b) for _, b in batches]
    assert ["C", "D"] in groups and ["A", "B"] in groups


def test_intraday_regular_session_only_and_complete(conn, cal, settings):
    seed_symbols(conn, ["AAA"])
    # 5-min bars across 2025-11-26 including premarket 13:00Z and the in-progress bar.
    bars = []
    t = datetime(2025, 11, 26, 13, 0, tzinfo=UTC)
    while t < datetime(2025, 11, 26, 21, 30, tzinfo=UTC):
        bars.append({"t": iso(t), "o": 10, "h": 10.1, "l": 9.9, "c": 10, "v": 1000})
        t += timedelta(minutes=5)
    fake = FakeAlpaca({("AAA", "5Min"): bars})
    now = datetime(2025, 11, 26, 17, 0, tzinfo=UTC)  # completed_end 16:40Z
    Collector(conn, fake, cal, settings).collect("5Min", ["AAA"], now)
    first, last = conn.execute("SELECT MIN(ts), MAX(ts) FROM bars WHERE timeframe='5Min'").fetchone()
    assert first == "2025-11-26T14:30:00Z"  # regular open 09:30 ET
    assert last == "2025-11-26T16:35:00Z"   # bar ending exactly at completed_end
