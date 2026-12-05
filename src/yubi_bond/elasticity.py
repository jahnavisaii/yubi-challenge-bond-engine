"""Price elasticity of demand from a book of (price, quantity) observations.
Constant-elasticity model  Q = A * P^e  <=>  ln Q = a + e ln P, fitted by OLS.
Use: book-building - what price clears a target issue size?"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class ElasticityFit:
    elasticity: float
    intercept: float
    stderr: float
    ci_low: float
    ci_high: float
    r2: float
    n: int


def _t_crit_975(df: int) -> float:
    # Cornish-Fisher expansion of the Student-t quantile around the normal one.
    z = 1.959964
    return (z + (z**3 + z) / (4 * df)
            + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * df**2))


def fit_log_log(prices: Sequence[float], quantities: Sequence[float]) -> ElasticityFit:
    if len(prices) != len(quantities) or len(prices) < 4:
        raise ValueError("need at least 4 matching observations")
    if any(p <= 0 for p in prices) or any(q <= 0 for q in quantities):
        raise ValueError("prices and quantities must be positive for a log-log fit")
    x = [math.log(p) for p in prices]
    y = [math.log(q) for q in quantities]
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    if sxx < 1e-18:
        raise ValueError("prices have no variation; elasticity is not identifiable")
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    e = sxy / sxx
    a0 = my - e * mx
    sse = sum((b - (a0 + e * a)) ** 2 for a, b in zip(x, y))
    sst = sum((b - my) ** 2 for b in y)
    se = math.sqrt(sse / (n - 2) / sxx)
    t = _t_crit_975(n - 2)
    r2 = 1.0 - sse / sst if sst > 0 else 1.0
    return ElasticityFit(e, a0, se, e - t * se, e + t * se, r2, n)


def demand_at(fit: ElasticityFit, price: float) -> float:
    return math.exp(fit.intercept) * price ** fit.elasticity


def clearing_price(fit: ElasticityFit, target_qty: float) -> float:
    """Price at which expected demand equals target_qty. Needs downward-sloping demand."""
    if fit.elasticity >= 0:
        raise ValueError("fitted demand is not downward sloping; no clearing price")
    if target_qty <= 0:
        raise ValueError("target quantity must be positive")
    return (target_qty / math.exp(fit.intercept)) ** (1.0 / fit.elasticity)
