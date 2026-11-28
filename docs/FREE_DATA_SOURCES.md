# Free data sources — research notes (v0.13.0)

Rule: a source is integrated only after its **licence (personal, non-display use), quota and data quality are
verified** and it costs $0 with no trial. Claims below that are not verified against the provider's current terms
are marked *unverified*. Nothing here is integrated yet except Alpaca.

| Source | Coverage | Realtime? | Trade count | Order flow / book | Quota (free) | Status |
|---|---|---|---|---|---|---|
| **Alpaca Basic** (in use) | All US equities; SIP history | SIP **delayed** (we use ≥ 20 min); IEX realtime only | **Yes**: bar field `n` = executed trades | No (no L2; quotes only latest NBBO on IEX) | 200 req/min | **Integrated**. Licence self-confirmed by owner (`licence-confirm`); not independently verified. |
| Alpaca IEX realtime feed | IEX venue only (~2–3 % of volume) | Yes | Yes (IEX trades only) | No | same | Not used: partial-venue data would bias RVOL/trade-count signals. |
| Nasdaq Data Link (free datasets) | Mostly fundamentals/macro; few free equity price sets | No | No | No | API key, rate-limited | *Unverified*; not useful for intraday. |
| Finnhub free tier | US quotes, candles (some endpoints premium) | Possibly near-realtime quotes *(unverified)* | Not in free candles *(unverified)* | No | ~60 req/min *(unverified)* | Candidate for **earnings calendar / news** context only; licence to check. |
| Polygon.io / Massive free tier | US stocks, EOD + aggregates | No (EOD / delayed) | Aggregates include trade count `n` *(unverified on free)* | No | ~5 req/min *(unverified)* | Too slow for 3,500 symbols; cross-check use only. |
| Alpha Vantage free | Daily/intraday OHLCV | No | No | No | ~25 req/day *(unverified)* | Not suitable at this scale. |
| SEC EDGAR | Filings, shares outstanding (XBRL) | n/a | n/a | n/a | 10 req/s, User-Agent required | Candidate for **float / shares outstanding** (free, public domain). |
| Nasdaq Trader symbol directory | Listings (already used for the universe) | daily | n/a | n/a | free | **Integrated** (universe). |

## Findings
- **Order flow / order book (L2) is not available for free** from any source checked. The app shows
  "order flow imbalance: not available" and uses OHLCV-based pressure *estimates*, clearly labelled.
- **Executed trade count** is available for free from Alpaca SIP bars and is now used (relative trade count,
  acceleration, trade size). It counts prints, not orders.
- **Realtime full-market data is not free.** Signals stay "delayed SIP", and no screen claims realtime.

## Next candidates (each needs owner confirmation of licence/terms before any collection)
1. SEC EDGAR shares outstanding → float/market-cap context (free, public).
2. An earnings calendar (Finnhub free or Nasdaq public calendar) → "earnings in N days" risk flag.
Neither is integrated until terms are verified.
