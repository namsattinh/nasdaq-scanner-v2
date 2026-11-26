-- additive: true
-- R2 (v0.12.0): experimental research states per eligible symbol-session (setup version x1).
-- Insert-once per (session, symbol, setup_version): the first computation is the point-in-time record.
-- Older code ignores this table (rollback-safe).
CREATE TABLE IF NOT EXISTS signal_states (
    session_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    setup_version TEXT NOT NULL,
    state TEXT,
    since TEXT,
    age INTEGER,
    bullish REAL,
    bearish REAL,
    risk REAL,
    strength REAL,
    computed_at TEXT NOT NULL,
    detail_json TEXT NOT NULL,
    PRIMARY KEY (session_date, symbol, setup_version)
);
CREATE INDEX IF NOT EXISTS ix_signal_states_state ON signal_states(session_date, state);
