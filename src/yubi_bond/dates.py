"""Date helpers: month arithmetic (with end-of-month rule) and business-day rolling."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from typing import FrozenSet


_DIM = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _last_dom(y: int, m: int) -> int:
    # table lookup instead of calendar.monthrange: ~5x cheaper in the schedule hot path
    if m == 2 and (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)):
        return 29
    return _DIM[m - 1]


def is_eom(d: date) -> bool:
    return d.day == _last_dom(d.year, d.month)


def add_months(d: date, n: int, eom: bool = False) -> date:
    """d + n months. Day is clamped to month length; with eom=True a
    month-end date stays a month-end date (Feb 28 -> Mar 31, not Mar 28)."""
    total = d.year * 12 + (d.month - 1) + n
    y, m0 = divmod(total, 12)
    m = m0 + 1
    last = _last_dom(y, m)
    if eom and is_eom(d):
        return date(y, m, last)
    return date(y, m, min(d.day, last))


class BDC(str, Enum):
    NONE = "NONE"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"


@dataclass(frozen=True)
class BusinessCalendar:
    """Sat/Sun weekends plus an explicit holiday set (supplied by the caller;
    nothing is hardcoded so the engine does not pretend to know any market's holidays)."""
    name: str = "WEEKENDS"
    holidays: FrozenSet[date] = frozenset()

    def is_business_day(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def _roll(self, d: date, step: int) -> date:
        for _ in range(366):  # bounded: a calendar that is all holidays must not hang us
            if self.is_business_day(d):
                return d
            d += timedelta(days=step)
        raise ValueError(f"no business day found near {d} in calendar {self.name}")

    def adjust(self, d: date, bdc: BDC) -> date:
        if bdc is BDC.NONE:
            return d
        if bdc is BDC.FOLLOWING:
            return self._roll(d, +1)
        if bdc is BDC.PRECEDING:
            return self._roll(d, -1)
        if bdc is BDC.MODIFIED_FOLLOWING:
            r = self._roll(d, +1)
            return r if r.month == d.month else self._roll(d, -1)
        raise ValueError(bdc)
