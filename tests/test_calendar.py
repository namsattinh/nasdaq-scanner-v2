from datetime import date, datetime, timezone

from scanner.market_calendar import MarketCalendar, early_closes, holidays

UTC = timezone.utc
cal = MarketCalendar()


def test_known_holidays_2025_2026():
    h25 = holidays(2025)
    for d in [date(2025, 1, 1), date(2025, 1, 9), date(2025, 1, 20), date(2025, 2, 17), date(2025, 4, 18),
              date(2025, 5, 26), date(2025, 6, 19), date(2025, 7, 4), date(2025, 9, 1), date(2025, 11, 27),
              date(2025, 12, 25)]:
        assert d in h25, d
    h26 = holidays(2026)
    for d in [date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 4, 3), date(2026, 5, 25),
              date(2026, 6, 19), date(2026, 7, 3), date(2026, 9, 7), date(2026, 11, 26), date(2026, 12, 25)]:
        assert d in h26, d


def test_new_year_saturday_not_observed_friday():
    # 2022-01-01 was a Saturday: NYSE stayed open on Fri 2021-12-31.
    assert cal.is_trading_day(date(2021, 12, 31))
    assert date(2021, 12, 31) not in holidays(2021)


def test_early_closes():
    assert date(2025, 7, 3) in early_closes(2025)
    assert date(2025, 11, 28) in early_closes(2025)
    assert date(2025, 12, 24) in early_closes(2025)
    assert date(2026, 7, 3) not in early_closes(2026)  # holiday (July 4 is Saturday)
    s = cal.session(date(2025, 11, 28))
    assert s.early_close and s.close_et.hour == 13


def test_dst_transitions_utc_open():
    # Before DST (EST, UTC-5) and after (EDT, UTC-4) in March 2025 (DST began Mar 9).
    assert cal.session(date(2025, 3, 7)).open_utc == datetime(2025, 3, 7, 14, 30, tzinfo=UTC)
    assert cal.session(date(2025, 3, 10)).open_utc == datetime(2025, 3, 10, 13, 30, tzinfo=UTC)
    # November fall-back (Nov 2 2025)
    assert cal.session(date(2025, 10, 31)).close_utc == datetime(2025, 10, 31, 20, 0, tzinfo=UTC)
    assert cal.session(date(2025, 11, 3)).close_utc == datetime(2025, 11, 3, 21, 0, tzinfo=UTC)


def test_weekend_and_navigation():
    assert cal.session(date(2025, 11, 29)) is None
    assert cal.previous_trading_day(date(2025, 12, 1)) == date(2025, 11, 28)
    assert cal.next_trading_day(date(2025, 12, 24)) == date(2025, 12, 26)
    assert len(cal.previous_sessions(date(2025, 12, 1), 20)) == 20


def test_last_completed_session_respects_delay():
    # 2025-11-26 (Wed) close 21:00Z. completed_end 20:59Z -> previous day.
    assert cal.last_completed_session(datetime(2025, 11, 26, 20, 59, tzinfo=UTC)) == date(2025, 11, 25)
    assert cal.last_completed_session(datetime(2025, 11, 26, 21, 0, tzinfo=UTC)) == date(2025, 11, 26)
    # Thanksgiving Thu -> still Wed
    assert cal.last_completed_session(datetime(2025, 11, 27, 23, 0, tzinfo=UTC)) == date(2025, 11, 26)


def test_overrides_take_precedence():
    c = MarketCalendar({date(2025, 11, 25): None})
    assert not c.is_trading_day(date(2025, 11, 25))
