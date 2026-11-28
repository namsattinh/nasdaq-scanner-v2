-- additive: true
-- v0.13.0: listing market of each transaction (NASDAQ / NYSE ...). Only NASDAQ symbols are covered by the scanner.
ALTER TABLE portfolio_transactions ADD COLUMN market TEXT;
