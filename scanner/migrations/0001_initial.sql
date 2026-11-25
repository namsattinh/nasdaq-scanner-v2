-- additive: true
-- Initial V2 schema. All timestamps are UTC ISO-8601 ('YYYY-MM-DDTHH:MM:SSZ'); session_date is America/New_York date.
CREATE TABLE IF NOT EXISTS symbols (
    symbol TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    exchange TEXT NOT NULL DEFAULT 'NASDAQ',
    market_category TEXT,
    is_test INTEGER NOT NULL DEFAULT 0,
    is_etf INTEGER NOT NULL DEFAULT 0,
    financial_status TEXT,
    round_lot INTEGER,
    is_common INTEGER NOT NULL DEFAULT 0,
    classification TEXT NOT NULL DEFAULT 'unclassified',
    classification_reason TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_symbols_active_common ON symbols(active, is_common);

CREATE TABLE IF NOT EXISTS symbol_archive (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    archived_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    metadata_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_symbol_archive_symbol ON symbol_archive(symbol);

CREATE TABLE IF NOT EXISTS bars (
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL CHECK (timeframe IN ('1Day', '5Min')),
    ts TEXT NOT NULL,
    session_date TEXT NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume INTEGER NOT NULL,
    vwap REAL,
    trade_count INTEGER,
    feed TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    PRIMARY KEY (symbol, timeframe, ts)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_bars_tf_session ON bars(timeframe, session_date);

CREATE TABLE IF NOT EXISTS scan_state (
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    last_ts TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    failures INTEGER NOT NULL DEFAULT 0,
    next_retry_at TEXT,
    last_error TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (symbol, timeframe)
);

CREATE TABLE IF NOT EXISTS intraday_state (
    symbol TEXT PRIMARY KEY,
    rank INTEGER NOT NULL,
    session_date TEXT NOT NULL,
    selected_at TEXT NOT NULL,
    reason TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scan_runs (
    run_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    session_date TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    feed TEXT NOT NULL,
    realtime INTEGER NOT NULL DEFAULT 0,
    data_through TEXT,
    stats_json TEXT
);

CREATE TABLE IF NOT EXISTS scan_results (
    run_id TEXT NOT NULL REFERENCES scan_runs(run_id),
    symbol TEXT NOT NULL,
    rank INTEGER,
    is_candidate INTEGER NOT NULL,
    eligible INTEGER NOT NULL,
    price REAL,
    volume INTEGER,
    rvol REAL,
    change_pct REAL,
    avg20_volume REAL,
    metrics_json TEXT NOT NULL,
    PRIMARY KEY (run_id, symbol)
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    symbol TEXT NOT NULL,
    kind TEXT NOT NULL,
    session_date TEXT NOT NULL,
    bar_ts TEXT NOT NULL,
    score REAL,
    feed TEXT NOT NULL,
    realtime INTEGER NOT NULL DEFAULT 0,
    quality TEXT NOT NULL DEFAULT 'normal',
    suppressed INTEGER NOT NULL DEFAULT 0,
    details_json TEXT NOT NULL,
    dedupe_key TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS ix_alerts_created ON alerts(created_at);
CREATE INDEX IF NOT EXISTS ix_alerts_symbol ON alerts(symbol);

CREATE TABLE IF NOT EXISTS watchlist (
    symbol TEXT PRIMARY KEY,
    note TEXT NOT NULL DEFAULT '',
    added_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS worker_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    worker TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    message TEXT
);
CREATE INDEX IF NOT EXISTS ix_worker_runs_worker ON worker_runs(worker, started_at);

CREATE TABLE IF NOT EXISTS calendar_overrides (
    session_date TEXT PRIMARY KEY,
    open_et TEXT,
    close_et TEXT,
    source TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS backups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    file_name TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    schema_version INTEGER NOT NULL,
    integrity_ok INTEGER NOT NULL,
    uploaded INTEGER NOT NULL DEFAULT 0,
    remote_object TEXT
);
