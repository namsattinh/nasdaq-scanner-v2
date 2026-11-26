# Review package (audit 2026-11-26)

- `../../NASDAQ_SCANNER_V2_COMPLETE_REVIEW.md` is the single, self-contained file for an independent AI reviewer.
- `NASDAQ_SCANNER_V2_REVIEW_PACKAGE.zip` bundles that file with the five audit documents, the formula, backtest and signal docs, the schema, the screenshots and the scenario script.
- `screenshots/web-*.png` are real screenshots of Web Dashboard v0.9.0, taken with headless Chromium on **SYNTHETIC** data (`seed-synthetic`). They are not market data.
  - There are no Android screenshots: none were taken from the phone, and the app cannot be run in the build sandbox.
- `scenarios.py` runs 5 **SYNTHETIC** scenarios through the production signal code. Run it from the repo root: `python docs/review/scenarios.py`.

The package contains no secrets, keys, tokens, VM IP or raw market data.
