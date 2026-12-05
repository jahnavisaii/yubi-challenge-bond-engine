"""Day-count conventions. Everything returns exact integers / Fractions so the
same schedule can feed both the Decimal reference path and the float fast path
without any rounding having happened yet."""
from __future__ import annotations

from datetime import date
from enum import Enum
from fractions import Fraction
from typing import Optional


class DayCount(str, Enum):
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    THIRTY_360_US = "30/360US"      # a.k.a. 30/360 Bond Basis
    THIRTY_E_360 = "30E/360"        # Eurobond basis
    ACT_ACT_ISDA = "ACT/ACT ISDA"
    ACT_ACT_ICMA = "ACT/ACT ICMA"


def _is_leap(y: int) -> bool:
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def _days_30_360_us(d1: date, d2: date) -> int:
    dd1, dd2 = d1.day, d2.day
    if dd1 == 31:
        dd1 = 30
    if dd2 == 31 and dd1 == 30:
        dd2 = 30
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (dd2 - dd1)


def _days_30e_360(d1: date, d2: date) -> int:
    dd1, dd2 = min(d1.day, 30), min(d2.day, 30)
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (dd2 - dd1)


def day_count_days(conv: DayCount, d1: date, d2: date) -> int:
    """Numerator 'days' under the convention (30/360 days for the 30/360 family,
    actual days otherwise). Used for the fraction of the current coupon period left."""
    if conv is DayCount.THIRTY_360_US:
        return _days_30_360_us(d1, d2)
    if conv is DayCount.THIRTY_E_360:
        return _days_30e_360(d1, d2)
    return (d2 - d1).days


def year_fraction(conv: DayCount, d1: date, d2: date,
                  ref_start: Optional[date] = None, ref_end: Optional[date] = None,
                  freq: Optional[int] = None) -> Fraction:
    if d2 < d1:
        raise ValueError(f"d2 {d2} before d1 {d1}")
    if conv is DayCount.ACT_360:
        return Fraction((d2 - d1).days, 360)
    if conv is DayCount.ACT_365F:
        return Fraction((d2 - d1).days, 365)
    if conv is DayCount.THIRTY_360_US:
        return Fraction(_days_30_360_us(d1, d2), 360)
    if conv is DayCount.THIRTY_E_360:
        return Fraction(_days_30e_360(d1, d2), 360)
    if conv is DayCount.ACT_ACT_ISDA:
        if d1 == d2:
            return Fraction(0)
        y1, y2 = d1.year, d2.year
        basis = lambda y: 366 if _is_leap(y) else 365
        if y1 == y2:
            return Fraction((d2 - d1).days, basis(y1))
        return (Fraction((date(y1 + 1, 1, 1) - d1).days, basis(y1))
                + (y2 - y1 - 1)
                + Fraction((d2 - date(y2, 1, 1)).days, basis(y2)))
    if conv is DayCount.ACT_ACT_ICMA:
        if ref_start is None or ref_end is None or not freq:
            raise ValueError("ACT/ACT ICMA needs a reference period and a frequency")
        return Fraction((d2 - d1).days, freq * (ref_end - ref_start).days)
    raise ValueError(conv)
