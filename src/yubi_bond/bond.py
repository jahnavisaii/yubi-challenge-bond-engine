"""Term sheet (Bond) and the per-(bond, settlement) precomputed cash-flow set."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction
from functools import lru_cache
from typing import Tuple

from .dates import BDC, BusinessCalendar
from .daycount import DayCount, day_count_days, year_fraction
from .schedule import Period, build_schedule

VALID_FREQ = (0, 1, 2, 4, 12)


class TermSheetError(ValueError):
    pass


class MaturedBondError(ValueError):
    pass


@dataclass(frozen=True)
class Bond:
    isin: str
    issue: date
    maturity: date
    coupon: Decimal                 # annual rate as a fraction, 7.25% -> Decimal("0.0725")
    freq: int                       # coupons per year, 0 = zero coupon
    daycount: DayCount
    bdc: BDC = BDC.MODIFIED_FOLLOWING
    calendar: BusinessCalendar = BusinessCalendar()
    redemption: Decimal = Decimal(100)   # per 100 nominal
    eom: bool = False
    yield_freq: int = 0             # compounding of the quoted yield; 0 -> freq (2 for zeros)

    def __post_init__(self):
        if self.freq not in VALID_FREQ:
            raise TermSheetError(f"{self.isin}: freq must be one of {VALID_FREQ}")
        if self.maturity <= self.issue:
            raise TermSheetError(f"{self.isin}: maturity must be after issue")
        if self.coupon < 0:
            raise TermSheetError(f"{self.isin}: negative coupon")
        if self.redemption <= 0:
            raise TermSheetError(f"{self.isin}: redemption must be positive")
        if self.freq == 0 and self.coupon != 0:
            raise TermSheetError(f"{self.isin}: zero-coupon bond with non-zero coupon")
        if self.freq == 0 and self.daycount is DayCount.ACT_ACT_ICMA:
            raise TermSheetError(f"{self.isin}: ACT/ACT ICMA needs coupon periods")
        if self.yield_freq not in VALID_FREQ[1:] + (0,):
            raise TermSheetError(f"{self.isin}: bad yield_freq")

    @property
    def y_freq(self) -> int:
        return self.yield_freq or self.freq or 2

    @staticmethod
    def from_dict(d: dict) -> "Bond":
        try:
            cal = BusinessCalendar(d.get("calendar", "WEEKENDS"),
                                   frozenset(date.fromisoformat(h) for h in d.get("holidays", [])))
            return Bond(
                isin=d["isin"],
                issue=date.fromisoformat(d["issue"]),
                maturity=date.fromisoformat(d["maturity"]),
                coupon=Decimal(str(d["coupon"])),
                freq=int(d["freq"]),
                daycount=DayCount(d["daycount"]),
                bdc=BDC(d.get("bdc", "MODIFIED_FOLLOWING")),
                calendar=cal,
                redemption=Decimal(str(d.get("redemption", 100))),
                eom=bool(d.get("eom", False)),
                yield_freq=int(d.get("yield_freq", 0)),
            )
        except (KeyError, ValueError) as e:
            raise TermSheetError(f"bad term sheet {d.get('isin', '?')}: {e}") from e


def load_bonds(path: str):
    with open(path) as fh:
        return [Bond.from_dict(x) for x in json.load(fh)]


@lru_cache(maxsize=None)
def schedule_for(bond: Bond) -> Tuple[Period, ...]:
    return build_schedule(bond.issue, bond.maturity, bond.freq, bond.eom,
                          bond.calendar, bond.bdc)


def to_decimal(fr: Fraction) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 40
        return Decimal(fr.numerator) / Decimal(fr.denominator)


@dataclass(frozen=True)
class Prepared:
    """Everything about (bond, settle) that does not depend on the yield.
    Both numeric back-ends read from this, so they cannot disagree on dates."""
    settle: date
    f: int                          # yield compounding frequency
    zero: bool
    simple: bool                    # last coupon period -> simple-interest yield convention
    w: Fraction                     # first exponent (fraction of period left; f*t for zeros)
    cf: Tuple[Fraction, ...]        # cash flows per 100 nominal, in order
    pay_dates: Tuple[date, ...]
    accrued: Fraction
    # float view, built once for the hot path (Decimal views are built on demand: audit path only)
    w_f: float = 0.0
    cf_f: Tuple[float, ...] = ()
    acc_f: float = 0.0


@lru_cache(maxsize=131072)
def prepare(bond: Bond, settle: date) -> Prepared:
    if settle >= bond.maturity:
        raise MaturedBondError(f"{bond.isin}: settlement {settle} is on/after maturity {bond.maturity}")
    if settle < bond.issue:
        raise TermSheetError(f"{bond.isin}: settlement {settle} before issue {bond.issue} (when-issued not supported)")
    sched = schedule_for(bond)
    coupon = Fraction(bond.coupon)
    red = Fraction(bond.redemption)

    if bond.freq == 0:
        t = year_fraction(bond.daycount, settle, bond.maturity)
        f = bond.y_freq
        w, cfs, acc, simple = f * t, (red,), Fraction(0), False
        pays = (sched[0].pay,)
    else:
        i0 = next(i for i, p in enumerate(sched) if p.end > settle)
        rem = sched[i0:]
        cfs_l = []
        for p in rem:
            yf = year_fraction(bond.daycount, p.start, p.end, p.ref_start, p.ref_end, bond.freq)
            cfs_l.append(coupon * 100 * yf)
        cfs_l[-1] += red
        cfs = tuple(cfs_l)
        cur = rem[0]
        w = Fraction(day_count_days(bond.daycount, settle, cur.end),
                     day_count_days(bond.daycount, cur.ref_start, cur.ref_end))
        yf_acc = year_fraction(bond.daycount, cur.start, settle, cur.ref_start, cur.ref_end, bond.freq)
        acc = coupon * 100 * yf_acc
        f = bond.y_freq
        simple = len(rem) == 1
        pays = tuple(p.pay for p in rem)
    return Prepared(settle, f, bond.freq == 0, simple, w, cfs, pays, acc,
                    float(w), tuple(float(c) for c in cfs), float(acc))
