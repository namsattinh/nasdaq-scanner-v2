import json

import pytest

from scanner.universe import classify, parse_directory, refresh_universe
from tests.conftest import listed

DIR = """Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares
AAPL|Apple Inc. - Common Stock|Q|N|N|100|N|N
QQQ|Invesco QQQ Trust, Series 1|G|N|N|100|Y|N
ABCDW|ABC Acquisition Corp - Warrant|S|N|N|100|N|N
ABCDU|ABC Acquisition Corp - Unit|S|N|N|100|N|N
ABCDR|ABC Acquisition Corp - Rights|S|N|N|100|N|N
ZZZT|Test Company - Common Stock|Q|Y|N|100|N|N
SPAC|Some Acquisition Corp - Class A Ordinary Shares|S|N|N|100|N|N
BABA|Foo Holdings - American Depositary Shares|Q|N|N|100|N|N
PFDX|Bank Corp - 7.00% Series A Preferred Stock|G|N|N|100|N|N
NOTE|Corp - 5.50% Senior Notes due 2030|G|N|N|100|N|N
WEIRD|Something Without Marker|G|N|N|100|N|N
File Creation Time: 1125202508:01|||||||
"""


def test_parse_and_classify():
    rows = {s.symbol: s for s in parse_directory(DIR)}
    assert classify(rows["AAPL"])[0] is True
    assert classify(rows["SPAC"])[0] is True
    assert classify(rows["QQQ"])[1] == "etf"
    assert classify(rows["ABCDW"])[1] == "warrant"
    assert classify(rows["ABCDU"])[1] == "unit"
    assert classify(rows["ABCDR"])[1] == "right"
    assert classify(rows["ZZZT"])[1] == "test"
    assert classify(rows["BABA"]) [0] is False
    assert classify(rows["BABA"], include_adr=True)[0] is True
    assert classify(rows["PFDX"])[0] is False
    assert classify(rows["NOTE"])[0] is False
    assert classify(rows["WEIRD"])[1] == "unknown"


def test_truncated_directory_rejected():
    with pytest.raises(ValueError):
        parse_directory(DIR.split("File Creation")[0])
    with pytest.raises(ValueError):
        parse_directory("garbage")


def test_delisting_archives_and_retains_history(conn):
    refresh_universe(conn, [listed("AAA"), listed("BBB"), listed("CCC")])
    conn.execute("INSERT INTO alerts(created_at,symbol,kind,session_date,bar_ts,feed,details_json,dedupe_key) "
                 "VALUES('x','CCC','k','d','t','sip','{}','k|CCC|t')")
    conn.execute("INSERT INTO bars VALUES('CCC','1Day','2025-01-02T05:00:00Z','2025-01-02',1,1,1,1,1,NULL,NULL,'sip','x')")
    stats = refresh_universe(conn, [listed("AAA"), listed("BBB")])
    assert stats["delisted"] == 1
    row = conn.execute("SELECT active FROM symbols WHERE symbol='CCC'").fetchone()
    assert row[0] == 0
    arch = conn.execute("SELECT metadata_json FROM symbol_archive WHERE symbol='CCC'").fetchone()
    assert json.loads(arch[0])["symbol"] == "CCC"
    assert conn.execute("SELECT COUNT(*) FROM bars WHERE symbol='CCC'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM alerts WHERE symbol='CCC'").fetchone()[0] == 1
    stats = refresh_universe(conn, [listed("AAA"), listed("BBB"), listed("CCC")])
    assert stats["reactivated"] == 1


def test_refresh_guard_against_truncated_list(conn):
    refresh_universe(conn, [listed(f"S{i:03d}"[:5]) for i in range(10)])
    with pytest.raises(RuntimeError):
        refresh_universe(conn, [listed("S000")])
    assert conn.execute("SELECT COUNT(*) FROM symbols WHERE active=1").fetchone()[0] == 10
