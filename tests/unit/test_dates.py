"""Unit tests for the Brazilian business-day helpers.

The purecalendars ANBIMA calendar is replaced with a recording stand-in so the tests
assert delegation without touching the network or the holiday cache. The two
``delta_working_days`` convention tests take no fixture and use the real, offline
calendar. The stand-in returns **correctly-typed** values — the wrappers enforce
their return annotations at runtime (beartype), so a sentinel of the wrong type
would be rejected — and records each call so delegation is asserted on the
forwarded arguments.
"""

from datetime import date

import pytest

from layouts_anbima._internal.utils import dates


class _FakeCalendar:
    """Recording stand-in for ``DatesBRAnbima`` that returns typed values."""

    def __init__(self) -> None:
        """Start with an empty call log."""
        self.list_calls: list[tuple] = []

    def is_working_day(self, date_: date) -> bool:
        """Record the call and return a fixed boolean."""
        self.list_calls.append(("is_working_day", date_))
        return True

    def is_holiday(self, date_: date) -> bool:
        """Record the call and return a fixed boolean."""
        self.list_calls.append(("is_holiday", date_))
        return False

    def add_working_days(self, date_: date, int_days: int) -> date:  # noqa: PLR0917 -- mirrors stpstone DatesBRAnbima
        """Record the call and return a fixed date."""
        self.list_calls.append(("add_working_days", date_, int_days))
        return date(2026, 6, 11)

    def delta_working_days(self, date_start: date, date_end: date) -> int:  # noqa: PLR0917 -- mirrors stpstone DatesBRAnbima
        """Record the call and return a fixed count."""
        self.list_calls.append(("delta_working_days", date_start, date_end))
        return 5

    def nearest_working_day(self, date_: date, bool_next: bool) -> date:  # noqa: PLR0917 -- mirrors stpstone DatesBRAnbima
        """Record the call and return a fixed date."""
        self.list_calls.append(("nearest_working_day", date_, bool_next))
        return date(2026, 6, 8)

    def holidays(self) -> list[tuple[str, date]]:
        """Record the call and return a fixed holiday list."""
        self.list_calls.append(("holidays",))
        return [("Confraternização", date(2026, 1, 1))]


@pytest.fixture
def cls_calendar(monkeypatch: pytest.MonkeyPatch) -> _FakeCalendar:
    """Swap the module singleton for the recording stand-in and expose it."""
    cls_fake = _FakeCalendar()
    monkeypatch.setattr(dates, "_CLS_CALENDAR", cls_fake)
    return cls_fake


def test_is_working_day_returns_the_calendar_result(cls_calendar: _FakeCalendar) -> None:
    """``is_working_day`` returns the shared calendar's answer."""
    assert dates.is_working_day(date(2026, 6, 8)) is True


def test_is_working_day_forwards_the_date(cls_calendar: _FakeCalendar) -> None:
    """``is_working_day`` forwards the date to the shared calendar."""
    dt = date(2026, 6, 8)
    dates.is_working_day(dt)
    assert cls_calendar.list_calls == [("is_working_day", dt)]


def test_add_working_days_returns_the_calendar_result(cls_calendar: _FakeCalendar) -> None:
    """``add_working_days`` returns the shared calendar's date."""
    assert dates.add_working_days(date(2026, 6, 8), int_days=3) == date(2026, 6, 11)


def test_add_working_days_forwards_the_date_and_count(cls_calendar: _FakeCalendar) -> None:
    """``add_working_days`` forwards the date and the day count."""
    dt = date(2026, 6, 8)
    dates.add_working_days(dt, int_days=3)
    assert cls_calendar.list_calls == [("add_working_days", dt, 3)]


def test_delta_working_days_returns_the_calendar_result(cls_calendar: _FakeCalendar) -> None:
    """``delta_working_days`` returns the shared calendar's count."""
    assert dates.delta_working_days(date(2026, 6, 1), dt_end=date(2026, 6, 8)) == 5


def test_delta_working_days_forwards_both_endpoints(cls_calendar: _FakeCalendar) -> None:
    """``delta_working_days`` forwards both endpoints."""
    dt_a, dt_b = date(2026, 6, 1), date(2026, 6, 8)
    dates.delta_working_days(dt_a, dt_end=dt_b)
    assert cls_calendar.list_calls == [("delta_working_days", dt_a, dt_b)]


def test_nearest_working_day_returns_the_calendar_result(cls_calendar: _FakeCalendar) -> None:
    """``nearest_working_day`` returns the shared calendar's date."""
    assert dates.nearest_working_day(date(2026, 6, 7)) == date(2026, 6, 8)


def test_nearest_working_day_defaults_to_next(cls_calendar: _FakeCalendar) -> None:
    """``nearest_working_day`` rolls forward by default."""
    dt = date(2026, 6, 7)
    dates.nearest_working_day(dt)
    assert cls_calendar.list_calls == [("nearest_working_day", dt, True)]


def test_holidays_returns_the_calendar_list(cls_calendar: _FakeCalendar) -> None:
    """``holidays`` returns the calendar's holiday list."""
    assert dates.holidays() == [("Confraternização", date(2026, 1, 1))]


def test_holidays_asks_the_calendar_once(cls_calendar: _FakeCalendar) -> None:
    """``holidays`` makes exactly one call to the shared calendar."""
    dates.holidays()
    assert cls_calendar.list_calls == [("holidays",)]


def test_delta_working_days_includes_the_end_date() -> None:
    """Saturday to Monday is one day: the working-day end (Monday) is counted."""
    assert dates.delta_working_days(date(2026, 11, 14), dt_end=date(2026, 11, 16)) == 1


def test_delta_working_days_excludes_the_start_date() -> None:
    """Friday to Saturday is zero days: the working-day start (Friday) is not counted."""
    assert dates.delta_working_days(date(2026, 11, 13), dt_end=date(2026, 11, 14)) == 0
