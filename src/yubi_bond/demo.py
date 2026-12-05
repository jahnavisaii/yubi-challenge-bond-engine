"""`make run` entry point: end-to-end demo + benchmark on bundled sample data (~1 min)."""
from __future__ import annotations

import json
import os
import platform
import statistics
import sys
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

from .bond import load_bonds, prepare
from .curve import ZeroCurve, price_from_curve, solve_z_spread
from .elasticity import clearing_price, fit_log_log
from .engine import price_batch
from .pricing import dirty_decimal, price_from_yield, yield_from_price
from .synth import SETTLE, demand_book, random_universe

ROOT = Path(__file__).resolve().parents[2]


def hr(title: str) -> None:
    print(f"\n=== {title} " + "=" * max(0, 70 - len(title)))


def part1_sample_bonds():
    hr("1. Sample term sheets priced from yield (settle %s)" % SETTLE)
    raw = {d["isin"]: d for d in json.load(open(ROOT / "sample_data" / "bonds.json"))}
    print(f"{'ISIN':26s}{'yield%':>8s}{'clean':>11s}{'accrued':>9s}{'ModDur':>8s}{'Cvx':>9s}{'DV01':>8s}{'y(back)%':>10s}")
    for b in load_bonds(str(ROOT / "sample_data" / "bonds.json")):
        y = raw[b.isin]["yield"]
        r = price_from_yield(b, SETTLE, y)
        yb = yield_from_price(b, SETTLE, r.clean)
        print(f"{b.isin:26s}{y*100:8.3f}{r.clean:11.5f}{r.accrued:9.4f}{r.mod_duration:8.3f}"
              f"{r.convexity:9.3f}{r.dv01:8.5f}{yb*100:10.5f}")


def part2_curve():
    hr("2. Curve pricing and z-spread")
    curve = ZeroCurve.from_points([(0.25, 0.0610), (1, 0.0640), (3, 0.0690), (5, 0.0715), (10, 0.0735)])
    for b in load_bonds(str(ROOT / "sample_data" / "bonds.json"))[:3]:
        px = price_from_curve(b, SETTLE, curve)
        mkt = px - 0.75   # pretend the market quotes 75c cheaper than the curve
        z = solve_z_spread(b, SETTLE, curve, mkt)
        print(f"{b.isin:26s} curve clean {px:9.4f} | market {mkt:9.4f} -> z-spread {z*1e4:7.2f} bp")


def part3_elasticity():
    hr("3. Price elasticity of demand (book-building)")
    ps, qs = demand_book(n=40, true_e=-1.8, seed=11)
    f = fit_log_log(ps, qs)
    print(f"fit on {f.n} orders: e = {f.elasticity:.3f}  (95% CI {f.ci_low:.3f} .. {f.ci_high:.3f}), R2 = {f.r2:.3f}   [true e = -1.8]")
    target = 4.5e8
    p = clearing_price(f, target)
    bond = load_bonds(str(ROOT / "sample_data" / "bonds.json"))[0]
    y = yield_from_price(bond, SETTLE, p)
    print(f"price that clears a {target/1e6:.0f}m allotment: {p:.4f}  -> implied yield on {bond.isin}: {y*100:.4f}%")


def part4_parity():
    hr("4. Float fast path vs 40-digit Decimal reference")
    import random
    rng = random.Random(1234)
    bonds = random_universe(3000, seed=42)
    worst_abs = worst_rel = 0.0
    for b in bonds:
        y = rng.uniform(-0.01, 0.25)
        fl = price_from_yield(b, SETTLE, y).dirty
        dc = float(dirty_decimal(b, SETTLE, Decimal(repr(y))))
        worst_abs = max(worst_abs, abs(fl - dc)); worst_rel = max(worst_rel, abs(fl - dc) / dc)
    print(f"{len(bonds)} random bonds (all day counts / freqs / stubs / zeros): "
          f"max |diff| = {worst_abs:.2e} per 100, max rel diff = {worst_rel:.2e}")


def part5_benchmark():
    hr("5. Throughput and latency")
    n_bonds, ticks = 5000, 20
    bonds = random_universe(n_bonds, seed=7)
    import random
    rng = random.Random(5)
    ys = [[rng.uniform(0.03, 0.14) for _ in range(n_bonds)] for _ in range(ticks)]
    prepare.cache_clear()
    from .bond import schedule_for
    schedule_for.cache_clear()

    t0 = time.perf_counter()
    price_batch([(b, SETTLE, ys[0][i]) for i, b in enumerate(bonds)])
    cold = time.perf_counter() - t0
    print(f"cold tick (schedule + cash-flow build + price) : {n_bonds/cold:10,.0f} bonds/s   ({cold*1e3:7.1f} ms for {n_bonds})")

    t0 = time.perf_counter()
    total = 0
    for k in range(1, ticks):
        total += len(price_batch([(b, SETTLE, ys[k][i]) for i, b in enumerate(bonds)]))
    warm = time.perf_counter() - t0
    print(f"warm ticks (cached cash flows, price + risk)  : {total/warm:10,.0f} bonds/s   ({total} prices in {warm:.2f}s)")

    # single-call latency, warm
    lat = []
    for i in range(20000):
        b = bonds[i % n_bonds]
        t = time.perf_counter_ns()
        price_from_yield(b, SETTLE, ys[1][i % n_bonds])
        lat.append(time.perf_counter_ns() - t)
    lat.sort()
    pct = lambda q: lat[int(q * (len(lat) - 1))] / 1e3
    print(f"single price+risk latency (us): p50={pct(.5):.1f}  p95={pct(.95):.1f}  p99={pct(.99):.1f}  max={lat[-1]/1e3:.1f}")

    # yield solve
    t0 = time.perf_counter()
    cnt = 0
    for i in range(0, n_bonds, 2):
        px = price_from_yield(bonds[i], SETTLE, ys[2][i]).clean
        yield_from_price(bonds[i], SETTLE, px); cnt += 1
    sv = time.perf_counter() - t0
    print(f"price -> yield solves (incl. forward price)     : {cnt/sv:10,.0f} solves/s")

    workers = os.cpu_count() or 1
    if workers > 1:
        jobs = [(b, SETTLE, ys[3][i]) for i, b in enumerate(bonds)] * 8
        t0 = time.perf_counter(); price_batch(jobs); s1 = time.perf_counter() - t0
        t0 = time.perf_counter(); price_batch(jobs, workers=workers); sp = time.perf_counter() - t0
        print(f"{len(jobs)} prices: 1 worker {s1:.2f}s vs {workers} workers {sp:.2f}s  (speedup {s1/sp:.2f}x)")
    else:
        print("only 1 CPU visible: skipping multi-process comparison")


def main():
    print(f"python {platform.python_version()} | {platform.system()} {platform.machine()} | cpus={os.cpu_count()}")
    t0 = time.perf_counter()
    part1_sample_bonds(); part2_curve(); part3_elasticity(); part4_parity(); part5_benchmark()
    print(f"\nTotal demo wall time: {time.perf_counter()-t0:.1f}s")


if __name__ == "__main__":
    main()
