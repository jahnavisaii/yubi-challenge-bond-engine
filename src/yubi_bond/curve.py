"""Market-data side: a zero curve (continuous compounding, ACT/365F time) with
log-linear discount-factor interpolation, curve pricing and z-spread solving."""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass
from datetime import date
from typing import Sequence, Tuple

from .bond import Bond, prepare


@dataclass(frozen=True)
class ZeroCurve:
    tenors: Tuple[float, ...]   # years, strictly increasing, > 0
    zeros: Tuple[float, ...]    # continuously compounded zero rates

    def __post_init__(self):
        if len(self.tenors) != len(self.zeros) or not self.tenors:
            raise ValueError("curve needs matching, non-empty tenors and zeros")
        if any(b <= a for a, b in zip(self.tenors, self.tenors[1:])) or self.tenors[0] <= 0:
            raise ValueError("tenors must be positive and strictly increasing")

    @staticmethod
    def from_points(points: Sequence[Tuple[float, float]]) -> "ZeroCurve":
        pts = sorted(points)
        return ZeroCurve(tuple(p[0] for p in pts), tuple(p[1] for p in pts))

    def discount(self, t: float) -> float:
        if t <= 0:
            return 1.0
        ts = (0.0,) + self.tenors
        lnd = (0.0,) + tuple(-z * x for z, x in zip(self.zeros, self.tenors))
        if t >= ts[-1]:                       # flat-zero extrapolation
            return math.exp(-self.zeros[-1] * t)
        i = bisect.bisect_right(ts, t) - 1
        w = (t - ts[i]) / (ts[i + 1] - ts[i])
        return math.exp(lnd[i] + w * (lnd[i + 1] - lnd[i]))


def dirty_from_curve(bond: Bond, settle: date, curve: ZeroCurve, z_spread: float = 0.0) -> float:
    p = prepare(bond, settle)
    total = 0.0
    for c, pay in zip(p.cf_f, p.pay_dates):
        t = (pay - settle).days / 365.0
        total += c * curve.discount(t) * math.exp(-z_spread * max(t, 0.0))
    return total


def price_from_curve(bond: Bond, settle: date, curve: ZeroCurve, z_spread: float = 0.0) -> float:
    """Clean price per 100."""
    return dirty_from_curve(bond, settle, curve, z_spread) - prepare(bond, settle).acc_f


def solve_z_spread(bond: Bond, settle: date, curve: ZeroCurve, clean: float,
                   tol: float = 1e-13) -> float:
    target = clean + prepare(bond, settle).acc_f
    lo, hi = -0.5, 5.0
    if not (dirty_from_curve(bond, settle, curve, hi) <= target <= dirty_from_curve(bond, settle, curve, lo)):
        raise ValueError(f"{bond.isin}: price {clean} not reachable with a z-spread in ({lo}, {hi})")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if dirty_from_curve(bond, settle, curve, mid) > target:
            lo = mid
        else:
            hi = mid
        if hi - lo < tol:
            break
    return 0.5 * (lo + hi)
