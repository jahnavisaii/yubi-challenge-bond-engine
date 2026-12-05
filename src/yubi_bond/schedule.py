"""Coupon schedule generation. Dates are rolled backwards from maturity, each one
computed from the maturity anchor (never from the previous date) so that
31-Aug -> 28-Feb -> 31-Aug does not drift to the 28th."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Tuple

from .dates import BDC, BusinessCalendar, add_months


@dataclass(frozen=True)
class Period:
    start: date      # accrual start (unadjusted)
    end: date        # accrual end   (unadjusted)
    ref_start: date  # regular-period start, differs from start only for a stub
    ref_end: date
    pay: date        # payment date after business-day adjustment


def build_schedule(issue: date, maturity: date, freq: int, eom: bool,
                   cal: BusinessCalendar, bdc: BDC) -> Tuple[Period, ...]:
    if freq == 0:  # zero coupon: one period issue -> maturity
        return (Period(issue, maturity, issue, maturity, cal.adjust(maturity, bdc)),)
    step = 12 // freq
    ends = []
    k = 0
    while True:
        d = add_months(maturity, -step * k, eom)
        if d <= issue:
            notional_prev = d
            break
        ends.append(d)
        k += 1
    ends.reverse()
    periods = []
    for i, e in enumerate(ends):
        if i == 0:
            start, ref_start = issue, notional_prev   # short first stub if notional_prev < issue
        else:
            start = ref_start = ends[i - 1]
        periods.append(Period(start, e, ref_start, e, cal.adjust(e, bdc)))
    return tuple(periods)
