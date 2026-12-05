"""Batch pricing. Pure functions over immutable inputs: no shared mutable state,
so results are independent of order and of worker count (tested bit-for-bit)."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from datetime import date
from typing import List, Sequence, Tuple

from .bond import Bond
from .pricing import PriceResult, price_from_yield

Job = Tuple[Bond, date, float]


def _chunk(jobs: Sequence[Job]) -> List[PriceResult]:
    return [price_from_yield(b, s, y) for b, s, y in jobs]


def price_batch(jobs: Sequence[Job], workers: int = 1, chunk: int = 5000) -> List[PriceResult]:
    if workers <= 1 or len(jobs) <= chunk:
        return _chunk(jobs)
    parts = [jobs[i:i + chunk] for i in range(0, len(jobs), chunk)]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        out: List[PriceResult] = []
        for r in ex.map(_chunk, parts):   # map preserves order
            out.extend(r)
    return out
