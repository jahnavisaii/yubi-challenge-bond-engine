"""Yield <-> price. Two back-ends over the same Prepared data:
  * float fast path  - used in the hot loop and for the solver
  * Decimal reference - 40 digits, used as the audit/parity oracle
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext

from .bond import Bond, Prepared, prepare, to_decimal


class NoYieldError(ValueError):
    pass


# Solver bracket. A floor of -99% keeps (1 + y/f)^-n finite (no float overflow) for
# any bond up to ~150y; yields outside this range are not economically meaningful.
_Y_MIN, _Y_MAX = -0.99, 10.0


@dataclass(frozen=True)
class PriceResult:
    clean: float
    dirty: float
    accrued: float
    mac_duration: float   # years
    mod_duration: float   # years
    convexity: float      # years^2
    dv01: float           # price change per 1bp (per 100 nominal)


# ---------------------------------------------------------------- float path
def _check_base(p: Prepared, y: float) -> float:
    b = 1.0 + y / p.f
    if b <= 0.0:
        raise ValueError(f"yield {y} too low for compounding frequency {p.f}")
    return b


def dirty_float(p: Prepared, y: float) -> float:
    b = _check_base(p, y)
    if p.simple:
        return p.cf_f[0] / (1.0 + p.w_f * y / p.f)
    v = 1.0 / b
    disc = b ** (-p.w_f)
    total = 0.0
    for c in p.cf_f:
        total += c * disc
        disc *= v
    return total


def _derivs(p: Prepared, y: float):
    """P, dP/dy, d2P/dy2, and sum(t_i * PV_i) with t_i in years (for Macaulay)."""
    f = p.f
    if p.simple:
        c = p.cf_f[0]
        a = p.w_f / f
        u = 1.0 + a * y
        P = c / u
        return P, -c * a / u**2, 2.0 * c * a * a / u**3, P * a
    b = _check_base(p, y)
    v = 1.0 / b
    disc = b ** (-p.w_f)
    t = p.w_f
    P = d1 = d2 = mac = 0.0
    for c in p.cf_f:
        term = c * disc
        P += term
        d1 -= t / f * term * v
        d2 += t * (t + 1.0) / (f * f) * term * v * v
        mac += t / f * term
        disc *= v
        t += 1.0
    return P, d1, d2, mac


def price_from_yield(bond: Bond, settle: date, y: float) -> PriceResult:
    p = prepare(bond, settle)
    try:
        P, d1, d2, mac = _derivs(p, y)
    except OverflowError as e:
        raise ValueError(f"{bond.isin}: yield {y} is outside the supported range") from e
    return PriceResult(
        clean=P - p.acc_f, dirty=P, accrued=p.acc_f,
        mac_duration=mac / P, mod_duration=-d1 / P, convexity=d2 / P,
        dv01=-d1 * 1e-4,
    )


def yield_from_price(bond: Bond, settle: date, clean: float,
                     tol: float = 1e-13, max_iter: int = 200) -> float:
    """Safeguarded Newton: keeps a bracket, falls back to bisection whenever
    Newton leaves it. Price is strictly decreasing in yield so the bracket is valid."""
    p = prepare(bond, settle)
    target = clean + p.acc_f
    lo, hi = _Y_MIN, _Y_MAX
    if not (dirty_float(p, hi) <= target <= dirty_float(p, lo)):
        raise NoYieldError(f"{bond.isin}: price {clean} has no yield in ({lo:.3f}, {hi})")
    y = min(max(float(bond.coupon), lo + 1e-6), hi)
    for _ in range(max_iter):
        P, d1, _, _ = _derivs(p, y)
        err = P - target
        if abs(err) < tol * max(1.0, target):
            return y
        if err > 0:
            lo = y        # price too high -> yield too low
        else:
            hi = y
        y_new = y - err / d1 if d1 != 0 else (lo + hi) / 2
        if not (lo < y_new < hi):
            y_new = (lo + hi) / 2
        y = y_new
    return y


# ----------------------------------------------------------- Decimal reference
def dirty_decimal(bond: Bond, settle: date, y: Decimal) -> Decimal:
    p = prepare(bond, settle)
    cf_d = [to_decimal(c) for c in p.cf]
    w_d = to_decimal(p.w)
    with localcontext() as ctx:
        ctx.prec = 40
        f = Decimal(p.f)
        if p.simple:
            return cf_d[0] / (Decimal(1) + w_d * y / f)
        b = Decimal(1) + y / f
        if b <= 0:
            raise ValueError("yield too low")
        disc = b ** (-w_d)
        v = Decimal(1) / b
        total = Decimal(0)
        for c in cf_d:
            total += c * disc
            disc *= v
        return total


def accrued_decimal(bond: Bond, settle: date) -> Decimal:
    return to_decimal(prepare(bond, settle).accrued)


def yield_decimal(bond: Bond, settle: date, clean: Decimal) -> Decimal:
    """Pure bisection in 40-digit Decimal: slow but has no cleverness to get wrong."""
    p = prepare(bond, settle)
    with localcontext() as ctx:
        ctx.prec = 40
        target = clean + to_decimal(p.accrued)
        lo, hi = Decimal(str(_Y_MIN)), Decimal(10)
        for _ in range(140):
            mid = (lo + hi) / 2
            if dirty_decimal(bond, settle, mid) > target:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2


def round_price(x: Decimal, places: int = 6, mode=ROUND_HALF_UP) -> Decimal:
    return x.quantize(Decimal(1).scaleb(-places), rounding=mode)
