-- additive: true
-- v0.11.0: point-in-time daily feature snapshot for EVERY eligible symbol-session, versioned.
-- Written once per (session, symbol, feature_version) by the daily scan; never rewritten afterwards
-- (the first computation is the point-in-time record). Older code ignores this table (rollback-safe).
CREATE TABLE IF NOT EXISTS daily_features (
    session_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    feature_version TEXT NOT NULL,
    score_version TEXT NOT NULL,
    computed_at TEXT NOT NULL,
    data_through TEXT,
    coverage REAL,
    candidate INTEGER NOT NULL DEFAULT 0,
    features_json TEXT NOT NULL,
    PRIMARY KEY (session_date, symbol, feature_version)
);
CREATE INDEX IF NOT EXISTS ix_daily_features_symbol ON daily_features(symbol, session_date);
