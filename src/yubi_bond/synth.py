"""Seeded synthetic term sheets and demand books for benchmarks and tests.
Same seed -> same output on every machine (random.Random is version-stable for these calls)."""
from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal

from .bond import Bond
from .dates import BDC, add_months
from .daycount import DayCount

SETTLE = date(2026, 12, 7)
_DCS = [DayCount.ACT_360, DayCount.ACT_365F, DayCount.THIRTY_360_US,
        DayCount.THIRTY_E_360, DayCount.ACT_ACT_ISDA, DayCount.ACT_ACT_ICMA]


def random_bond(rng: random.Random, i: int, settle: date = SETTLE) -> Bond:
    freq = rng.choice([0, 1, 2, 2, 4, 12])
    dcs = [d for d in _DCS if freq or d is not DayCount.ACT_ACT_ICMA]
    issue = settle - timedelta(days=rng.randint(0, 3000))
    maturity = add_months(settle, rng.randint(2, 360), eom=False) + timedelta(days=rng.randint(0, 27))
    coupon = Decimal(0) if freq == 0 else Decimal(rng.randint(0, 48)) / Decimal(400)
    return Bond(
        isin=f"SYN{i:07d}", issue=issue, maturity=maturity, coupon=coupon, freq=freq,
        daycount=rng.choice(dcs), bdc=rng.choice(list(BDC)), eom=rng.random() < 0.3,
    )


def random_universe(n: int, seed: int = 7):
    rng = random.Random(seed)
    return [random_bond(rng, i) for i in range(n)]


def demand_book(n: int = 40, true_e: float = -1.8, seed: int = 11):
    """Prices around 100, quantities from Q = 5e8 * (P/100)^e with log-normal noise."""
    rng = random.Random(seed)
    ps, qs = [], []
    for _ in range(n):
        p = rng.uniform(90.0, 110.0)
        q = 5e8 * (p / 100.0) ** true_e * rng.lognormvariate(0, 0.08)
        ps.append(p); qs.append(q)
    return ps, qs
