-- additive: true
-- v0.13.0: dynamic Trade Ideas state (docs/SIGNAL_STATE_MANAGEMENT.md).
-- idea_states: exactly ONE current state per (mode, horizon, symbol) — the primary key makes duplicates impossible.
CREATE TABLE IF NOT EXISTS idea_states (
    mode TEXT NOT NULL,              -- experimental | validated
    horizon TEXT NOT NULL,           -- '*' (experimental) or 1|3|5|10|20 (validated)
    symbol TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('BUY', 'SELL', 'HOLD', 'WATCH')),
    action TEXT,                     -- SELL ALL | REDUCE | TAKE PROFIT
    first_detected TEXT NOT NULL,    -- when the symbol entered this state
    last_evaluated TEXT NOT NULL,
    last_updated TEXT NOT NULL,      -- last time any stored value changed
    valid_until TEXT,
    data_through TEXT,
    strength REAL,
    risk REAL,
    price REAL,
    reason TEXT NOT NULL DEFAULT '',
    pending_exit INTEGER NOT NULL DEFAULT 0,   -- consecutive evaluations (distinct data) that failed the keep rule
    pending_data TEXT,
    manual_watch INTEGER NOT NULL DEFAULT 0,
    row_json TEXT NOT NULL,
    PRIMARY KEY (mode, horizon, symbol)
);
CREATE INDEX IF NOT EXISTS ix_idea_states_state ON idea_states(mode, horizon, state);

CREATE TABLE IF NOT EXISTS idea_transitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    symbol TEXT NOT NULL,
    mode TEXT NOT NULL,
    horizon TEXT NOT NULL,
    prev_state TEXT NOT NULL,        -- BUY/SELL/HOLD/WATCH or NONE
    new_state TEXT NOT NULL,         -- BUY/SELL/HOLD/WATCH, NONE, EXPIRED, INVALIDATED, POSITION CLOSED
    action TEXT,
    data_through TEXT,
    price REAL,
    prev_score REAL,
    new_score REAL,
    risk REAL,
    reason TEXT NOT NULL DEFAULT '',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    owned INTEGER NOT NULL DEFAULT 0,
    validated INTEGER NOT NULL DEFAULT 0,
    strategy_version TEXT NOT NULL,
    trigger TEXT NOT NULL DEFAULT ''            -- scan | intraday | portfolio | expiry
);
CREATE INDEX IF NOT EXISTS ix_idea_transitions_symbol ON idea_transitions(symbol, at);
CREATE INDEX IF NOT EXISTS ix_idea_transitions_at ON idea_transitions(at);

-- CSV import history (preview → import → optional rollback of exactly that batch).
CREATE TABLE IF NOT EXISTS portfolio_imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    file_sha256 TEXT NOT NULL,
    report_type TEXT NOT NULL,
    rows_parsed INTEGER NOT NULL,
    rows_added INTEGER NOT NULL,
    duplicates INTEGER NOT NULL,
    skipped INTEGER NOT NULL,
    rolled_back_at TEXT
);
ALTER TABLE portfolio_transactions ADD COLUMN import_id INTEGER;
