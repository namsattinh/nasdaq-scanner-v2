# Portfolio integration (Sharesies) — v0.13.0

Goal: know which NASDAQ stocks the owner **actually holds** so SELL/HOLD ideas only cover real holdings.
The watchlist is never treated as holdings, and ownership is never inferred from unknown or stale data.

## Source priority and status
| # | Source | Status (2026-11-27) |
|---|---|---|
| 1 | Official free Sharesies sync/API for third parties | **Not available.** Sharesies has no public API. |
| 2 | Official free third-party integration (Sharesies → Sharesight) | Exists on Sharesight's side. Sharesight API access appears to need a paid plan; **unverified**, so not used ($0 rule). |
| 3 | **Sharesies transaction-report CSV** (app/web: Manage → Download reports / transaction report) | **Implemented**: `POST /api/portfolio/import` (dry run first). |
| 4 | **Manual entry** | **Implemented**: `POST /api/portfolio/transactions`. |

Never used: unofficial APIs, password storage or scraping, MFA bypass, browser automation of the Sharesies site.

## CSV import
- Header names are matched case-insensitively against aliases (`scanner/portfolio.py: ALIASES`): date, instrument
  code/symbol, market, transaction type (buy/sell), quantity, price, transaction fee, exchange rate, exchange fee,
  currency, order id.
- **The exact Sharesies column names are not yet confirmed.** The owner is asked for a sample CSV (personal values
  may be blanked). Missing required columns are reported, never guessed.
- Dates: `YYYY-MM-DD`, `DD/MM/YYYY`, `DD-MM-YYYY`, `YYYY/MM/DD`, `DD Mon YYYY`. US-style `MM/DD/YYYY` is deliberately
  not accepted (ambiguous with NZ dates).
- Non-NASDAQ markets (e.g. NZX, ASX) are skipped with a per-line reason.
- Dedupe: the order id (or a hash of date/symbol/side/qty/price/fee) is unique, so re-importing the same report is safe.
- Dry run (default) returns the column mapping, unmapped columns, errors and a 20-row preview, and writes nothing.

## Sharesies holdings summary report (owner sample, 2026-11-28)
The owner's first sample was `holdings-summary-report_*.csv`, with columns Date, NZD/USD/AUD Wallet, Wallets total,
Save total, NZ/AU/US Investments, Investments total and FIF cost. It holds **daily totals per market only, with no
per-stock rows**, so holdings cannot be derived from it. The importer recognises it (`report_type =
sharesies_holdings_summary`), imports nothing and asks for the **transaction report**. The file itself is personal
data and is not stored in the repo.

## Sharesies transaction report: confirmed format (owner sample, 2026-11-28)
Columns: `Trade ID, Trade date, Instrument code, Instrument name, Market code, Quantity, Price, Transaction type,
Currency, Amount, Transaction fee, Transaction method, Portfolio, Initiated by`.
- Dates look like `2025-11-13 14:30:02.489000 (UTC)`; the date part is used. Currency is lower case (`usd`, `aud`).
- `Trade ID` is the dedupe key; `Amount` = quantity × price; `Transaction fee` is in the trade currency.
- There is no exchange-rate or FX-fee column, so NZD cost and FX fees stay unknown (shown as unavailable).
- Markets: NASDAQ is covered by the scanner. Other US markets (NYSE …) are imported as holdings with
  `scanner_coverage = false`, so no SELL/HOLD idea is generated for them. ASX/NZX trades are skipped.
- **The report covers only the chosen date range.** A sale of shares bought before the range start shows up as a
  `problem` (oversell) and positions opened earlier are missing. Export from the account's first trade date.
- The fee data matches the assumption: 1.9 % of the order value, capped at US$5 (e.g. a US$270 order paid US$5.00).

## Import history, undo and re-evaluation (v0.13.0)
- **History**: every confirmed import is one batch in `portfolio_imports` (time, file hash, new, duplicate and skipped
  rows). `POST /api/portfolio/imports/{id}/rollback` removes exactly that batch's transactions.
- **Re-evaluation**: imports, manual entries, deletes, confirmations and rollbacks re-evaluate all Trade Ideas in the
  same transaction (`docs/SIGNAL_STATE_MANAGEMENT.md`). Ownership never waits for the next market scan. If the market
  data is too old, ownership still updates, but no new trading signal is created.
- **Step-by-step guide**: `docs/CSV_IMPORT_GUIDE.md`.

## Freshness
Every import, manual entry or `POST /api/portfolio/confirm` updates `portfolio.confirmed_at`. After 14 days without a
refresh, SELL/HOLD ideas pause with a warning (holdings may have changed in Sharesies).

## Privacy
Transactions live only in the VM database (and its private backups (local + off-VM copy)). They are never committed,
logged or sent to third parties. The API requires the bearer token like every other endpoint.
