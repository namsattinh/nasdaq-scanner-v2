# Sharesies CSV import guide

## Export from Sharesies
1. Sharesies (app or web) → **Manage** → **Download reports**.
2. Choose the **transaction report** (not the "holdings summary": that one has daily totals only, with no stocks).
3. Choose the date range **from your first trade** to today. A shorter range misses older purchases, and sales of
   those shares show up as problems.
4. Download the CSV.

## Import in the app or web dashboard
1. **Portfolio → Import Sharesies CSV** (Android), or **Portfolio** → choose the file (web dashboard).
2. The file is **checked first**: rows found, how many are new, skipped lines and their reasons. Nothing is saved yet.
3. Confirm the import. The server then, in one step:
   - adds only the trades whose `Trade ID` is new;
   - recalculates positions: shares, average cost, realised/unrealised P/L, fees;
   - re-evaluates every Trade Idea (BUY / SELL / HOLD / WATCH), without waiting for the next market scan.
4. **Next time**, upload the full history again. Duplicates are skipped automatically, so you never need to cut the file.

## What is imported
- **US shares**:
  - NASDAQ symbols are scanned and get SELL/HOLD ideas;
  - NYSE and other US markets are imported as holdings, marked "not scanned".
- **ASX/NZX trades** are skipped (listed in the check).
- **Fees**: the `Transaction fee` column (trade currency).
- **Not available in the report**: exchange rate and FX fee, so NZD cost and FX fees are not calculated.
- **Ownership**: never inferred from the watchlist or from old data. After 14 days without an import or a "Confirm up to date",
  SELL/HOLD pause until you refresh.

## Undo (rollback)
**Portfolio → Import history → Undo** removes exactly the transactions that import added and re-evaluates the
ideas. Other imports and manual entries are not touched.

## Privacy
- **Storage**: transactions are stored only in the server database (and its private backups). They are never
  committed to GitHub, logged or sent to third parties.
- **Credentials**: no Sharesies password or login is used.
