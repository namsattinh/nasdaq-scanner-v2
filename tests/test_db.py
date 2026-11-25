import sqlite3

import pytest

from scanner import db
from scanner.db import connect, migrate, rollback_compatible, schema_version, table_counts, upsert_bars


def _bar(ts="2025-11-25T05:00:00Z", close=10.0, vol=100):
    return {"symbol": "AAA", "timeframe": "1Day", "ts": ts, "session_date": "2025-11-25", "open": 1, "high": 2,
            "low": 0.5, "close": close, "volume": vol, "vwap": None, "trade_count": None, "feed": "sip",
            "ingested_at": "2025-11-26T00:00:00Z"}


def test_migrate_idempotent_and_wal(tmp_path):
    c = connect(tmp_path / "a.db")
    assert migrate(c) == list(range(1, db.LATEST_SCHEMA_VERSION + 1))
    assert migrate(c) == []
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert c.execute("PRAGMA busy_timeout").fetchone()[0] == 30000
    c.close()


def test_upsert_idempotent_unique_key(conn):
    upsert_bars(conn, [_bar()])
    upsert_bars(conn, [_bar(close=11.0)])
    rows = conn.execute("SELECT close FROM bars").fetchall()
    assert len(rows) == 1 and rows[0][0] == 11.0


def test_timeframe_check_constraint(conn):
    b = _bar()
    b["timeframe"] = "1Min"
    with pytest.raises(sqlite3.IntegrityError):
        upsert_bars(conn, [b])


def test_counts_preserved_across_remigration(tmp_path):
    p = tmp_path / "b.db"
    c = connect(p)
    migrate(c)
    upsert_bars(c, [_bar(ts=f"2025-11-{d:02d}T05:00:00Z") for d in range(3, 8)])
    before = table_counts(c)
    c.close()
    c = connect(p)
    migrate(c)
    assert table_counts(c) == before
    assert db.integrity_ok(c)
    c.close()


def test_transaction_rolls_back(conn):
    with pytest.raises(RuntimeError):
        with db.transaction(conn):
            upsert_bars(conn, [_bar()])
            raise RuntimeError("boom")
    assert conn.execute("SELECT COUNT(*) FROM bars").fetchone()[0] == 0


def test_rollback_compatibility(monkeypatch):
    assert rollback_compatible(1, 1)[0]
    fake = [(1, "a", "", True), (2, "b", "", True), (3, "c", "", False)]
    monkeypatch.setattr(db, "list_migrations", lambda: fake)
    assert rollback_compatible(2, 1)[0]
    ok, why = rollback_compatible(3, 1)
    assert not ok and "3" in why


def test_all_shipped_migrations_marked(conn):
    for v, name, sql, additive in db.list_migrations():
        assert sql.splitlines()[0].startswith("-- additive:"), name


def test_readonly_connection_cannot_write(settings, conn):
    with db.session(settings.db_path, readonly=True) as ro:
        with pytest.raises(sqlite3.OperationalError):
            ro.execute("INSERT INTO kv(key,value,updated_at) VALUES('a','b','c')")


def test_worker_disabled_by_default(conn):
    assert not db.worker_enabled(conn, "daily")
    db.kv_set(conn, "worker.daily.enabled", "true")
    assert db.worker_enabled(conn, "daily")
