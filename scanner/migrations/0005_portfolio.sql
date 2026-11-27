-- additive: true
-- v0.13.0: the owner's own holdings (Sharesies CSV import or manual entry). Personal data: stays on the VM and in
-- its private backups; never committed. Older code ignores this table (rollback-safe).
CREATE TABLE IF NOT EXISTS portfolio_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
    quantity REAL NOT NULL CHECK (quantity > 0),
    price REAL NOT NULL CHECK (price > 0),
    currency TEXT NOT NULL DEFAULT 'USD',
    fee REAL NOT NULL DEFAULT 0,
    fx_rate_nzd_per_usd REAL,
    fx_fee_nzd REAL NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'manual',
    external_id TEXT UNIQUE,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_portfolio_symbol ON portfolio_transactions(symbol, trade_date);
