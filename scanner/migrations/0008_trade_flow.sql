-- additive: true
-- v0.14.0: estimated buyer/seller-initiated executed-trade counts per 5-minute regular-session bucket
-- (docs/TRADE_CLASSIFICATION.md). Aggregates only; raw trades/quotes are never stored.
CREATE TABLE IF NOT EXISTS trade_flow (
    symbol TEXT NOT NULL,
    session_date TEXT NOT NULL,
    slot INTEGER NOT NULL,                 -- 5-minute bucket index from the session open
    bucket_start TEXT NOT NULL,
    method_version TEXT NOT NULL,
    total INTEGER NOT NULL,
    lr_buy INTEGER NOT NULL, lr_sell INTEGER NOT NULL, lr_unknown INTEGER NOT NULL,
    tick_buy INTEGER NOT NULL, tick_sell INTEGER NOT NULL, tick_unknown INTEGER NOT NULL,
    by_quote INTEGER NOT NULL, no_quote INTEGER NOT NULL,
    excluded INTEGER NOT NULL, auction INTEGER NOT NULL, locked_crossed INTEGER NOT NULL,
    PRIMARY KEY (symbol, session_date, slot, method_version)
);
CREATE INDEX IF NOT EXISTS ix_trade_flow_session ON trade_flow(session_date, symbol);
