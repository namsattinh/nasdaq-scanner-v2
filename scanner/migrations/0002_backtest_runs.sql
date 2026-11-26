-- additive: true
-- Phase 5A: versioned backtest results (config + full report). New table only; v0.5.x code ignores it,
-- so a code-only rollback stays possible.
CREATE TABLE IF NOT EXISTS backtest_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    config_key TEXT NOT NULL,
    config_json TEXT NOT NULL,
    status TEXT NOT NULL,
    seconds REAL,
    report_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_backtest_runs_created ON backtest_runs(created_at);
