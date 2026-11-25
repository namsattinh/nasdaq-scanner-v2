"""NASDAQ universe: parse the public Nasdaq Trader symbol directory, classify common
stock, upsert symbols, archive delisted metadata (bars and alerts are retained).

Source: https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt
Columns: Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares
"""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass

from .db import iso, transaction, utcnow

DIRECTORY_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"

_NONCOMMON = [
    ("warrant", re.compile(r"\bwarrants?\b", re.I)),
    ("right", re.compile(r"\brights?\b", re.I)),
    ("unit", re.compile(r"\bunits?\b", re.I)),
    ("preferred", re.compile(r"\bpreferred\b|\bpfd\b|\bdepositary shares? each representing\b", re.I)),
    ("debt", re.compile(r"\bnotes?\b|\bdebentures?\b|\bbonds?\b|\d+(\.\d+)?%", re.I)),
    ("fund", re.compile(r"\bfund\b|\btrust units?\b|\bbeneficial interest\b|\bETN\b|\bexchange[- ]traded\b", re.I)),
    ("partnership", re.compile(r"\blimited partnership\b|\bpartnership units?\b", re.I)),
]
_ADR = re.compile(r"american depositary|\bADS\b|\bADR\b", re.I)
_COMMON = re.compile(r"common stock|common shares|ordinary shares|class [a-z] (common|ordinary)", re.I)
_SYMBOL_OK = re.compile(r"^[A-Z]{1,5}$")


@dataclass
class ListedSymbol:
    symbol: str
    name: str
    market_category: str
    is_test: bool
    financial_status: str
    round_lot: int | None
    is_etf: bool
    is_nextshares: bool


def parse_directory(text: str) -> list[ListedSymbol]:
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines or not lines[0].startswith("Symbol|"):
        raise ValueError("unexpected directory header")
    header = lines[0].split("|")
    idx = {h: i for i, h in enumerate(header)}
    required = ["Symbol", "Security Name", "Market Category", "Test Issue", "Financial Status", "ETF"]
    missing = [r for r in required if r not in idx]
    if missing:
        raise ValueError(f"directory missing columns: {missing}")
    footer_seen = False
    out = []
    for line in lines[1:]:
        if line.startswith("File Creation Time"):
            footer_seen = True
            continue
        parts = line.split("|")
        if len(parts) < len(header):
            continue
        g = lambda k: parts[idx[k]].strip() if k in idx else ""
        rl = g("Round Lot Size")
        out.append(ListedSymbol(
            symbol=g("Symbol"), name=g("Security Name"), market_category=g("Market Category"),
            is_test=g("Test Issue") == "Y", financial_status=g("Financial Status"),
            round_lot=int(rl) if rl.isdigit() else None, is_etf=g("ETF") == "Y",
            is_nextshares=g("NextShares") == "Y",
        ))
    if not footer_seen:
        raise ValueError("directory footer missing (possibly truncated download)")
    return out


def classify(s: ListedSymbol, include_adr: bool = False) -> tuple[bool, str, str]:
    """Return (is_common, classification, reason)."""
    if s.is_test:
        return False, "test", "Test Issue=Y"
    if s.is_etf:
        return False, "etf", "ETF=Y"
    if s.is_nextshares:
        return False, "fund", "NextShares=Y"
    if not _SYMBOL_OK.match(s.symbol):
        return False, "other", f"symbol format {s.symbol!r}"
    for label, rx in _NONCOMMON:
        if rx.search(s.name):
            return False, label, f"name matches {label}"
    if len(s.symbol) == 5 and s.symbol[-1] in "WRU":
        return False, {"W": "warrant", "R": "right", "U": "unit"}[s.symbol[-1]], "5th-letter suffix"
    if _ADR.search(s.name):
        return (include_adr, "adr", "American depositary shares" + ("" if include_adr else " (excluded by INCLUDE_ADR=false)"))
    if _COMMON.search(s.name):
        return True, "common", "name indicates common/ordinary shares"
    return False, "unknown", "no common-stock marker in name (conservative exclusion)"


def refresh_universe(conn: sqlite3.Connection, listed: list[ListedSymbol], include_adr: bool = False,
                     min_ratio: float = 0.5) -> dict:
    """Upsert listed symbols, archive+deactivate symbols no longer listed.

    Guard: abort if the new directory has fewer than ``min_ratio`` of currently
    active symbols (protects against truncated/garbled downloads).
    """
    now = iso(utcnow())
    active_before = conn.execute("SELECT COUNT(*) FROM symbols WHERE active=1").fetchone()[0]
    if active_before and len(listed) < active_before * min_ratio:
        raise RuntimeError(f"directory has {len(listed)} rows vs {active_before} active; refusing refresh")
    seen = set()
    stats = {"listed": len(listed), "common": 0, "new": 0, "delisted": 0, "reactivated": 0}
    with transaction(conn):
        for s in listed:
            if s.symbol in seen:
                continue
            seen.add(s.symbol)
            is_common, cls, reason = classify(s, include_adr)
            stats["common"] += is_common
            row = conn.execute("SELECT active FROM symbols WHERE symbol=?", (s.symbol,)).fetchone()
            if row is None:
                stats["new"] += 1
            elif row[0] == 0:
                stats["reactivated"] += 1
            conn.execute(
                """INSERT INTO symbols(symbol,name,market_category,is_test,is_etf,financial_status,round_lot,
                       is_common,classification,classification_reason,active,first_seen,last_seen,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,1,?,?,?)
                   ON CONFLICT(symbol) DO UPDATE SET name=excluded.name, market_category=excluded.market_category,
                       is_test=excluded.is_test, is_etf=excluded.is_etf, financial_status=excluded.financial_status,
                       round_lot=excluded.round_lot, is_common=excluded.is_common,
                       classification=excluded.classification, classification_reason=excluded.classification_reason,
                       active=1, last_seen=excluded.last_seen, updated_at=excluded.updated_at""",
                (s.symbol, s.name, s.market_category, int(s.is_test), int(s.is_etf), s.financial_status,
                 s.round_lot, int(is_common), cls, reason, now, now, now),
            )
        gone = [dict(r) for r in conn.execute("SELECT * FROM symbols WHERE active=1")
                if r["symbol"] not in seen]
        for r in gone:
            # Archive metadata BEFORE removing active membership; bars/alerts are retained.
            conn.execute("INSERT INTO symbol_archive(symbol,archived_at,reason,metadata_json) VALUES(?,?,?,?)",
                         (r["symbol"], now, "not in directory", json.dumps(r, sort_keys=True)))
            conn.execute("UPDATE symbols SET active=0, updated_at=? WHERE symbol=?", (now, r["symbol"]))
            conn.execute("DELETE FROM intraday_state WHERE symbol=?", (r["symbol"],))
        stats["delisted"] = len(gone)
    return stats


def fetch_directory(client=None) -> str:
    import httpx
    c = client or httpx.Client(timeout=60, headers={"User-Agent": "nasdaq-scanner-v2"})
    r = c.get(DIRECTORY_URL)
    r.raise_for_status()
    return r.text
