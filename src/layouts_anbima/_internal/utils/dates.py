"""Brazilian business-day helpers backed by the ANBIMA holiday calendar.

Wraps purecalendars' :class:`~purecalendars.br.anbima.DatesBRAnbima` so the whole project
shares one calendar instance and a small, intention-revealing function surface
instead of each caller building its own. Every call is **local** — no network, no
cache warm-up.

Every tier pins ``purecalendars >=3.0.1``, whose ``purecalendars.br.anbima.DatesBRAnbima``
is the OFFLINE implementation. The page-scraping ``*Web`` classes left purecalendars in
3.0.0 for the separate ``opendata-calendars`` package. It was measured against ANBIMA's
published table across 2001-2099, the full span ANBIMA publishes.

Pass dates as :class:`datetime.date` (or :class:`datetime.datetime`); helpers that
return a calendar day return a :class:`datetime.date`.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from purecalendars.br.anbima import DatesBRAnbima


if TYPE_CHECKING:
    from typing import TypeVar

    _F = TypeVar("_F")

    def type_checker(fn: _F) -> _F:
        """Type-only stub — see src/utils/CLAUDE.md."""
else:
    try:
        from layouts_anbima._internal.utils.typing import type_checker
    except ModuleNotFoundError:
        from layouts_anbima._internal.utils.typing import type_checker


_CLS_CALENDAR = DatesBRAnbima()


@type_checker
def is_working_day(dt_date: date | datetime) -> bool:
    """Return whether ``dt_date`` is a Brazilian (ANBIMA) business day.

    Parameters
    ----------
    dt_date : datetime.date | datetime.datetime
        The date to test.

    Returns
    -------
    bool
        ``True`` when ``dt_date`` is neither a weekend nor an ANBIMA holiday.
    """
    return _CLS_CALENDAR.is_working_day(dt_date)


@type_checker
def is_holiday(dt_date: date | datetime) -> bool:
    """Return whether ``dt_date`` is an ANBIMA national holiday.

    Parameters
    ----------
    dt_date : datetime.date | datetime.datetime
        The date to test.

    Returns
    -------
    bool
        ``True`` when ``dt_date`` falls on an ANBIMA holiday.
    """
    return _CLS_CALENDAR.is_holiday(dt_date)


@type_checker
def add_working_days(dt_date: date | datetime, *, int_days: int) -> date:
    """Return the business day ``int_days`` ANBIMA working days from ``dt_date``.

    Parameters
    ----------
    dt_date : datetime.date | datetime.datetime
        The starting date.
    int_days : int
        Number of working days to add (may be negative to go backwards).

    Returns
    -------
    datetime.date
        The resulting business day.
    """
    return _CLS_CALENDAR.add_working_days(dt_date, int_days)


@type_checker
def delta_working_days(dt_start: date | datetime, *, dt_end: date | datetime) -> int:
    """Return the count of ANBIMA working days between two dates.

    Parameters
    ----------
    dt_start : datetime.date | datetime.datetime
        Start date, exclusive: the count covers ``(dt_start, dt_end]``.
    dt_end : datetime.date | datetime.datetime
        End date.

    Returns
    -------
    int
        The number of working days between ``dt_start`` and ``dt_end``.
    """
    return _CLS_CALENDAR.delta_working_days(dt_start, dt_end)


@type_checker
def nearest_working_day(dt_date: date | datetime, *, bool_next: bool = True) -> date:
    """Return the nearest ANBIMA working day to ``dt_date``.

    Parameters
    ----------
    dt_date : datetime.date | datetime.datetime
        The reference date.
    bool_next : bool, optional
        When ``True`` (default) roll forward to the next working day; when
        ``False`` roll back to the previous one.

    Returns
    -------
    datetime.date
        ``dt_date`` if it is already a working day, else the nearest one in the
        requested direction.
    """
    return _CLS_CALENDAR.nearest_working_day(dt_date, bool_next)


@type_checker
def holidays() -> list[tuple[str, date]]:
    """Return the ANBIMA national holidays as ``(name, date)`` tuples.

    Returns
    -------
    list of tuple of (str, datetime.date)
        Each holiday's name and date. Read from the package's bundled table — no
        network call, so this is safe in a test suite and behind a corporate proxy.
    """
    return _CLS_CALENDAR.holidays()
