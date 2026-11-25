"""SQLite access: WAL, 30s busy timeout, versioned additive migrations, idempotent upserts."""
from __future__ import annotations

import contextlib
import re
import sqlite3
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path
from typing import Iterator

BUSY_TIMEOUT_MS = 30_000
_MIG_RE = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def connect(path: str | Path, readonly: bool = False, cross_thread: bool = False) -> sqlite3.Connection:
    """cross_thread=True: the connection may be used from a thread other than its creator. Needed by the API,
    where FastAPI runs a request's dependency setup, endpoint and teardown on possibly different pool threads.
    The connection is still owned by ONE request and never used concurrently."""
    path = str(path)
    if readonly:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=BUSY_TIMEOUT_MS / 1000,
                               check_same_thread=not cross_thread)
    else:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000, check_same_thread=not cross_thread)
    conn.isolation_level = None  # autocommit; multi-statement writes use transaction()
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA foreign_keys=ON")
    # Low-memory profile (1 GB VM): bounded page cache, no mmap, temp B-trees on disk.
    conn.execute("PRAGMA cache_size=-8000")   # ~8 MB per connection
    conn.execute("PRAGMA mmap_size=0")
    conn.execute("PRAGMA temp_store=FILE")
    if not readonly and path != ":memory:":
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
    return conn


@contextlib.contextmanager
def session(path: str | Path, readonly: bool = False, cross_thread: bool = False) -> Iterator[sqlite3.Connection]:
    """Open, yield, always close."""
    conn = connect(path, readonly=readonly, cross_thread=cross_thread)
    try:
        yield conn
    finally:
        conn.close()


@contextlib.contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Atomic write block (BEGIN IMMEDIATE ... COMMIT / ROLLBACK on error)."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def list_migrations() -> list[tuple[int, str, str, bool]]:
    """(version, name, sql, additive) sorted by version."""
    out = []
    for entry in resources.files("scanner.migrations").iterdir():
        m = _MIG_RE.match(entry.name)
        if not m:
            continue
        sql = entry.read_text(encoding="utf-8")
        additive = "-- additive: true" in sql.splitlines()[0] if sql else False
        out.append((int(m.group(1)), m.group(2), sql, additive))
    out.sort()
    versions = [v for v, *_ in out]
    if versions != list(range(1, len(versions) + 1)):
        raise RuntimeError(f"migration versions must be contiguous from 1: {versions}")
    return out


LATEST_SCHEMA_VERSION = len(list_migrations())


def schema_version(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone()
    if not row:
        return 0
    return conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()[0]


def migrate(conn: sqlite3.Connection) -> list[int]:
    """Apply pending migrations, each in its own transaction. Returns applied versions."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    current = schema_version(conn)
    applied = []
    for version, name, sql, _ in list_migrations():
        if version <= current:
            continue
        with transaction(conn):
            for stmt in _split_sql(sql):
                conn.execute(stmt)
            conn.execute(
                "INSERT INTO schema_migrations(version, name, applied_at) VALUES (?,?,?)",
                (version, name, iso(utcnow())),
            )
        applied.append(version)
    return applied


def _split_sql(sql: str) -> list[str]:
    lines = [l for l in sql.splitlines() if not l.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def rollback_compatible(db_version: int, target_code_version: int) -> tuple[bool, str]:
    """Code-only rollback is allowed only if every migration newer than the target
    release's schema is additive (old code ignores new tables/columns)."""
    if db_version <= target_code_version:
        return True, "schema not newer than target release"
    newer = [m for m in list_migrations() if target_code_version < m[0] <= db_version]
    bad = [m[0] for m in newer if not m[3]]
    if bad:
        return False, f"non-additive migrations {bad} applied; code-only rollback unsafe"
    return True, "newer migrations are additive"


def integrity_ok(conn: sqlite3.Connection) -> bool:
    return conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}


# ---- kv helpers ----
def kv_get(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def kv_set(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO kv(key,value,updated_at) VALUES(?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
        (key, value, iso(utcnow())),
    )


def worker_enabled(conn: sqlite3.Connection, worker: str) -> bool:
    """Workers start disabled; enabling requires an explicit owner-approved command."""
    return kv_get(conn, f"worker.{worker}.enabled", "false") == "true"


# ---- bars ----
BAR_UPSERT = (
    "INSERT INTO bars(symbol,timeframe,ts,session_date,open,high,low,close,volume,vwap,trade_count,feed,ingested_at) "
    "VALUES (:symbol,:timeframe,:ts,:session_date,:open,:high,:low,:close,:volume,:vwap,:trade_count,:feed,:ingested_at) "
    "ON CONFLICT(symbol,timeframe,ts) DO UPDATE SET open=excluded.open, high=excluded.high, low=excluded.low, "
    "close=excluded.close, volume=excluded.volume, vwap=excluded.vwap, trade_count=excluded.trade_count, "
    "feed=excluded.feed, session_date=excluded.session_date, ingested_at=excluded.ingested_at"
)


def upsert_bars(conn: sqlite3.Connection, rows: list[dict]) -> int:
    conn.executemany(BAR_UPSERT, rows)
    return len(rows)
