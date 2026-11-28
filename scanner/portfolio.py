"""Owner's holdings (v0.13.0). Sources, in order of preference (docs/PORTFOLIO_INTEGRATION.md):
1. an official free Sharesies sync: none exists for third parties (Sharesies -> Sharesight is a Sharesight feature);
2. an official free third-party integration: not verified free for API use;
3. the Sharesies transaction-report CSV (official export) -> import below;
4. manual transaction entry.
No unofficial API, no password, no MFA bypass. Watchlist is never treated as holdings.

Positions use the AVERAGE-COST method, with fractional shares supported. Amounts are in the trade currency (USD for
NASDAQ). NZD figures are reported only where the transaction carries an exchange rate. A current USD/NZD rate is not
available from the data feed, so current NZD value is reported as unavailable rather than guessed.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import datetime

from .db import iso, kv_get, kv_set, parse_iso, utcnow

EPS = 1e-9
STALE_DAYS = 14
NASDAQ_CODES = ("NASDAQ", "NAS", "NMS", "XNAS")
US_CODES = ("NYSE", "XNYS", "NYSEARCA", "ARCA", "AMEX", "NYSEAMERICAN", "BATS", "CBOE", "US")     # holdings not imported/confirmed for longer than this are not used for SELL/HOLD

# Header aliases for CSV import (case-insensitive). The Sharesies transaction report's exact columns must be
# confirmed with a real sample from the owner; unknown columns are reported, never guessed.
ALIASES = {
    "date": ("trade date", "transaction date", "order date", "date", "settlement date", "created"),
    "symbol": ("instrument code", "code", "symbol", "ticker", "stock code", "security code"),
    "market": ("market code", "market", "exchange"),
    "side": ("transaction type", "type", "order type", "buy/sell", "side", "action"),
    "quantity": ("quantity", "shares", "units", "number of shares", "share quantity"),
    "price": ("price", "share price", "average price", "price per share", "unit price", "trade price"),
    "fee": ("transaction fee", "fees", "fee", "brokerage", "transaction fees"),
    "fx_rate": ("exchange rate", "fx rate", "currency exchange rate"),
    "fx_fee": ("exchange fee", "fx fee", "currency exchange fee", "foreign exchange fee"),
    "currency": ("currency", "trade currency", "instrument currency"),
    "order_id": ("order id", "transaction id", "reference", "contract note number", "trade id", "id"),
}


def _num(v):
    if v is None:
        return None
    s = re.sub(r"[^0-9.\-]", "", str(v))
    try:
        return float(s) if s not in ("", "-", ".") else None
    except ValueError:
        return None


def _date(v) -> str | None:
    s = (v or "").strip()
    cands = [s, s.split("T")[0], s.split(" ")[0]]
    for c in cands:
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y"):
            try:
                return datetime.strptime(c, fmt).date().isoformat()
            except ValueError:
                continue
    return None


def parse_csv(text: str) -> dict:
    """Parses a transaction CSV. Returns rows, errors and the column mapping; writes nothing."""
    rdr = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    headers = [h for h in (rdr.fieldnames or []) if h]
    low = {h.strip().lower(): h for h in headers}
    mapping = {}
    for key, names in ALIASES.items():
        for n in names:
            if n in low:
                mapping[key] = low[n]
                break
    missing = [k for k in ("date", "symbol", "side", "quantity", "price") if k not in mapping]
    out = {"mapping": mapping, "unmapped_columns": [h for h in headers if h not in mapping.values()],
           "missing_required": missing, "rows": [], "errors": [], "report_type": "transactions", "hint": None}
    if missing:
        if "us investments (usd)" in low or "wallets total (nzd)" in low:
            # Sharesies "holdings summary" report: daily totals per market only, no per-stock rows. It cannot tell
            # which shares are held, so nothing is inferred from it.
            out["report_type"] = "sharesies_holdings_summary"
            out["hint"] = ("This is the Sharesies holdings SUMMARY report (daily totals per market, no individual "
                           "stocks). Please export the TRANSACTION report instead, or add holdings manually.")
        return out
    for i, r in enumerate(rdr, start=2):
        side_raw = (r.get(mapping["side"]) or "").strip().upper()
        side = "BUY" if "BUY" in side_raw else "SELL" if "SELL" in side_raw else None
        sym = re.sub(r"[^A-Z.]", "", (r.get(mapping["symbol"]) or "").upper())
        row = {"line": i, "trade_date": _date(r.get(mapping["date"])), "symbol": sym, "side": side,
               "quantity": _num(r.get(mapping["quantity"])), "price": _num(r.get(mapping["price"])),
               "fee": _num(r.get(mapping.get("fee", ""), None)) or 0.0,
               "fx_rate_nzd_per_usd": _num(r.get(mapping.get("fx_rate", ""), None)),
               "fx_fee_nzd": _num(r.get(mapping.get("fx_fee", ""), None)) or 0.0,
               "currency": (r.get(mapping.get("currency", ""), "") or "USD").strip().upper() or "USD",
               "market": (r.get(mapping.get("market", ""), "") or "").strip().upper(),
               "order_id": (r.get(mapping.get("order_id", ""), "") or "").strip()}
        problems = [k for k in ("trade_date", "symbol", "side", "quantity", "price") if not row[k]]
        if row["quantity"] is not None and row["quantity"] <= 0:
            problems.append("quantity<=0")
        if row["market"] in NASDAQ_CODES:
            row["market"] = "NASDAQ"
        elif row["market"]:
            problems.append(f"not NASDAQ (market {row['market']}): ignored")
        if problems:
            out["errors"].append({"line": i, "problems": problems})
            continue
        if not row["order_id"]:
            raw = "|".join(str(row[k]) for k in ("trade_date", "symbol", "side", "quantity", "price", "fee"))
            row["order_id"] = "h:" + hashlib.sha256(raw.encode()).hexdigest()[:24]
        out["rows"].append(row)
    return out


def import_csv(conn, text: str, dry_run: bool = True) -> dict:
    """Preview (dry_run) or import. An import is one batch in `portfolio_imports` (history, rollback);
    re-uploading the full Sharesies history only adds trades whose Trade ID is new."""
    p = parse_csv(text)
    added = dupes = 0
    import_id = None
    known = {r[0] for r in conn.execute("SELECT external_id FROM portfolio_transactions WHERE external_id IS NOT NULL")}
    new_rows = sum(1 for r in p["rows"] if "csv:" + r["order_id"] not in known)
    if not dry_run and not p["missing_required"] and p["rows"]:
        cur = conn.execute(
            "INSERT INTO portfolio_imports(created_at,file_sha256,report_type,rows_parsed,rows_added,duplicates,skipped) "
            "VALUES(?,?,?,?,?,?,?)", (iso(utcnow()), hashlib.sha256(text.encode()).hexdigest(), p["report_type"],
                                      len(p["rows"]), new_rows, len(p["rows"]) - new_rows, len(p["errors"])))
        import_id = cur.lastrowid
        for r in p["rows"]:
            cur = conn.execute(
                "INSERT OR IGNORE INTO portfolio_transactions(trade_date,symbol,side,quantity,price,currency,fee,"
                "fx_rate_nzd_per_usd,fx_fee_nzd,source,external_id,note,created_at,market,import_id) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (r["trade_date"], r["symbol"], r["side"], r["quantity"], r["price"], r["currency"], r["fee"],
                 r["fx_rate_nzd_per_usd"], r["fx_fee_nzd"], "csv", "csv:" + r["order_id"], "", iso(utcnow()),
                 r["market"] or None, import_id))
            added += cur.rowcount
            dupes += 1 - cur.rowcount
        kv_set(conn, "portfolio.confirmed_at", iso(utcnow()))     # a (re-)upload also confirms the holdings
    return {**{k: p[k] for k in ("mapping", "unmapped_columns", "missing_required", "errors", "report_type", "hint")},
            "parsed": len(p["rows"]), "added": added, "duplicates_skipped": dupes, "dry_run": dry_run,
            "import_id": import_id,
            "new_in_file": new_rows,
            "preview": p["rows"][:20]}


def imports(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM portfolio_imports ORDER BY id DESC LIMIT 50")]


def rollback_import(conn, import_id: int) -> int:
    """Removes exactly the transactions added by one import batch (safe undo). Returns the number removed."""
    row = conn.execute("SELECT rolled_back_at FROM portfolio_imports WHERE id=?", (import_id,)).fetchone()
    if row is None or row[0]:
        return -1
    n = conn.execute("DELETE FROM portfolio_transactions WHERE import_id=?", (import_id,)).rowcount
    conn.execute("UPDATE portfolio_imports SET rolled_back_at=? WHERE id=?", (iso(utcnow()), import_id))
    return n


def add_transaction(conn, t: dict) -> int:
    cur = conn.execute(
        "INSERT INTO portfolio_transactions(trade_date,symbol,side,quantity,price,currency,fee,fx_rate_nzd_per_usd,"
        "fx_fee_nzd,source,note,created_at,market) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (t["trade_date"], t["symbol"], t["side"], t["quantity"], t["price"], t.get("currency", "USD"), t.get("fee", 0.0),
         t.get("fx_rate_nzd_per_usd"), t.get("fx_fee_nzd", 0.0), "manual", t.get("note", ""), iso(utcnow()),
         t.get("market")))
    kv_set(conn, "portfolio.confirmed_at", iso(utcnow()))
    return cur.lastrowid


def _last_prices(conn, symbols: list[str]) -> dict:
    out = {}
    for s in symbols:
        r = conn.execute("SELECT close, ts, timeframe FROM bars WHERE symbol=? ORDER BY ts DESC LIMIT 1", (s,)).fetchone()
        if r:
            out[s] = {"price": r[0], "as_of": r[1], "timeframe": r[2]}
    return out


def positions(conn, now: datetime | None = None, include_closed: bool = False) -> dict:
    """Average-cost positions with realised/unrealised P/L, fees and FX costs. Never infers missing holdings."""
    now = now or utcnow()
    tx = conn.execute("SELECT * FROM portfolio_transactions ORDER BY trade_date, id").fetchall()
    pos: dict = {}
    problems = []
    for t in tx:
        p = pos.setdefault(t["symbol"], {"symbol": t["symbol"], "shares": 0.0, "cost": 0.0, "realised": 0.0,
                                         "fees": 0.0, "fx_fees_nzd": 0.0, "invested_nzd": 0.0, "nzd_known": True,
                                         "first_buy": None, "last_trade": None, "transactions": 0,
                                         "market": None})
        q, px, fee = t["quantity"], t["price"], t["fee"] or 0.0
        p["fees"] += fee; p["fx_fees_nzd"] += t["fx_fee_nzd"] or 0.0; p["transactions"] += 1
        p["last_trade"] = t["trade_date"]
        p["market"] = t["market"] or p["market"]
        if t["side"] == "BUY":
            p["shares"] += q; p["cost"] += q * px + fee
            p["first_buy"] = p["first_buy"] or t["trade_date"]
            if t["fx_rate_nzd_per_usd"]:
                p["invested_nzd"] += (q * px + fee) * t["fx_rate_nzd_per_usd"] + (t["fx_fee_nzd"] or 0.0)
            else:
                p["nzd_known"] = False
        else:
            if p["shares"] + EPS < q:
                problems.append(f"{t['symbol']}: sell of {q} on {t['trade_date']} exceeds the {p['shares']:.6g} shares recorded")
                q = p["shares"]
            avg = p["cost"] / p["shares"] if p["shares"] > EPS else 0.0
            p["realised"] += q * px - fee - q * avg
            p["cost"] -= q * avg; p["shares"] -= q
            if p["shares"] < EPS:
                p["shares"], p["cost"] = 0.0, 0.0
    held = [s for s, p in pos.items() if p["shares"] > EPS]
    prices = _last_prices(conn, held)
    rows = []
    tot = {"market_value": 0.0, "cost": 0.0, "unrealised": 0.0, "realised": 0.0, "fees": 0.0, "fx_fees_nzd": 0.0}
    for s, p in sorted(pos.items()):
        if p["market"] not in (None, "NASDAQ"):
            continue                    # owner decision 2026-11-29: non-NASDAQ holdings are ignored entirely
        lp = prices.get(s)
        mv = p["shares"] * lp["price"] if (lp and p["shares"] > EPS) else None
        unreal = (mv - p["cost"]) if mv is not None else None
        r = {"symbol": s, "shares": round(p["shares"], 9), "avg_cost": (p["cost"] / p["shares"]) if p["shares"] > EPS else None,
             "cost_basis": p["cost"], "last_price": lp["price"] if lp else None, "price_as_of": lp["as_of"] if lp else None,
             "market_value": mv, "unrealised": unreal,
             "unrealised_pct": (unreal / p["cost"]) if (unreal is not None and p["cost"] > 0) else None,
             "realised": p["realised"], "fees": p["fees"], "fx_fees_nzd": p["fx_fees_nzd"],
             "invested_nzd": p["invested_nzd"] if p["nzd_known"] else None,
             "total_return": (p["realised"] + (unreal or 0.0)) if (unreal is not None or p["shares"] <= EPS) else None,
             "held": p["shares"] > EPS, "first_buy": p["first_buy"], "last_trade": p["last_trade"],
             "transactions": p["transactions"], "currency": "USD", "market": p["market"],
             # NASDAQ (or unknown market, e.g. manual entry) can be covered; other US markets are not scanned.
             "scanner_coverage": p["market"] in (None, "NASDAQ")}
        rows.append(r)
        tot["realised"] += p["realised"]; tot["fees"] += p["fees"]; tot["fx_fees_nzd"] += p["fx_fees_nzd"]
        if r["held"]:
            tot["cost"] += p["cost"]
            if mv is not None:
                tot["market_value"] += mv; tot["unrealised"] += unreal
    confirmed = kv_get(conn, "portfolio.confirmed_at")
    age = (now - parse_iso(confirmed)).days if confirmed else None
    stale = confirmed is None or age > STALE_DAYS
    if not include_closed:
        rows = [r for r in rows if r["held"]]     # sold-out positions are hidden (history kept for cost basis/dedupe)
    return {"positions": rows, "held_symbols": [r["symbol"] for r in rows if r["held"]], "totals": tot,
            "problems": problems, "confirmed_at": confirmed, "age_days": age, "stale": stale,
            "note": ("Average-cost method, trade currency USD. Current NZD value needs a live USD/NZD rate, which is not "
                     "available from the data feed, so it is not shown. SELL/HOLD ideas use holdings only while they "
                     f"are no older than {STALE_DAYS} days (import or confirm to refresh).")}


def confirm(conn) -> str:
    at = iso(utcnow())
    kv_set(conn, "portfolio.confirmed_at", at)
    return at
