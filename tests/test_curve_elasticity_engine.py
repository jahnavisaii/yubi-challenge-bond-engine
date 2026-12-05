import math, random, unittest
from datetime import date
from tests._helpers import *
from yubi_bond import (ZeroCurve, price_from_curve, solve_z_spread, fit_log_log, clearing_price,
                       price_from_yield)
from yubi_bond.bond import prepare
from yubi_bond.curve import dirty_from_curve
from yubi_bond.elasticity import demand_at
from yubi_bond.engine import price_batch
from yubi_bond.synth import random_universe, demand_book, SETTLE


class CurveTests(unittest.TestCase):
    def test_flat_curve_discount_and_pillars(self):
        c = ZeroCurve((1, 2, 5), (0.05, 0.05, 0.05))
        for t in (0.3, 1, 1.7, 5, 9):
            self.assertAlmostEqual(c.discount(t), math.exp(-0.05 * t), places=14)
        self.assertEqual(c.discount(0), 1.0)
        self.assertEqual(c.discount(-1), 1.0)

    def test_pillars_reproduced_and_monotone_discount(self):
        c = ZeroCurve.from_points([(5, 0.07), (1, 0.05), (2, 0.06)])   # unsorted input
        for t, z in zip(c.tenors, c.zeros):
            self.assertAlmostEqual(c.discount(t), math.exp(-z * t), places=14)
        ts = [i / 10 for i in range(0, 120)]
        dfs = [c.discount(t) for t in ts]
        self.assertTrue(all(a >= b for a, b in zip(dfs, dfs[1:])))

    def test_bad_curves_rejected(self):
        for args in (((), ()), ((1, 1), (0.1, 0.1)), ((0, 1), (0.1, 0.1)), ((1, 2), (0.1,))):
            with self.assertRaises(ValueError):
                ZeroCurve(*args)

    def test_zero_spread_matches_hand_sum_on_flat_curve(self):
        b = simple_bond(bdc=BDC.NONE)
        s = date(2026, 6, 15)
        c = ZeroCurve((1, 10), (0.04, 0.04))
        expected = sum(cf * math.exp(-0.04 * (pay - s).days / 365)
                       for cf, pay in zip(prepare(b, s).cf_f, prepare(b, s).pay_dates))
        self.assertAlmostEqual(dirty_from_curve(b, s, c), expected, places=12)

    def test_z_spread_roundtrip_and_sign(self):
        c = ZeroCurve((0.5, 2, 5, 10), (0.060, 0.065, 0.070, 0.072))
        for b in random_universe(60, seed=5):
            base = price_from_curve(b, SETTLE, c)
            for z in (-0.01, 0.0, 0.015, 0.06):
                px = price_from_curve(b, SETTLE, c, z)
                self.assertAlmostEqual(solve_z_spread(b, SETTLE, c, px), z, places=9)
            self.assertLess(price_from_curve(b, SETTLE, c, 0.02), base)    # wider spread -> lower price


class ElasticityTests(unittest.TestCase):
    def test_noise_free_recovery_is_exact(self):
        ps = [95, 98, 100, 103, 106]
        qs = [7e8 * (p / 100) ** -2.5 for p in ps]
        f = fit_log_log(ps, qs)
        self.assertAlmostEqual(f.elasticity, -2.5, places=10)
        self.assertAlmostEqual(f.r2, 1.0, places=10)

    def test_noisy_ci_covers_truth_and_clearing_roundtrip(self):
        covered = 0
        for seed in range(40):
            f = fit_log_log(*demand_book(40, -1.8, seed))
            covered += f.ci_low <= -1.8 <= f.ci_high
        self.assertGreaterEqual(covered, 34)      # ~95% nominal; 40 trials, loose lower bound
        f = fit_log_log(*demand_book())
        p = clearing_price(f, 4e8)
        self.assertAlmostEqual(demand_at(f, p), 4e8, delta=1e-4)

    def test_error_paths(self):
        with self.assertRaises(ValueError): fit_log_log([100, 101, 102], [1, 2, 3])          # n < 4
        with self.assertRaises(ValueError): fit_log_log([100] * 5, [1, 2, 3, 4, 5])          # no price variation
        with self.assertRaises(ValueError): fit_log_log([100, 101, 102, -1], [1, 2, 3, 4])   # non-positive
        up = fit_log_log([90, 95, 100, 105], [1, 2, 3, 4])                                   # upward demand
        with self.assertRaises(ValueError): clearing_price(up, 2.0)


class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bonds = random_universe(1500, seed=3)
        rng = random.Random(1)
        cls.jobs = [(b, SETTLE, rng.uniform(0.02, 0.15)) for b in cls.bonds]

    def test_order_independent_bit_for_bit(self):
        ref = {id_: r for id_, r in zip(range(len(self.jobs)), price_batch(self.jobs))}
        order = list(range(len(self.jobs))); random.Random(5).shuffle(order)
        shuffled = price_batch([self.jobs[i] for i in order])
        for pos, i in enumerate(order):
            self.assertEqual(shuffled[pos], ref[i])

    def test_parallel_equals_serial_bit_for_bit(self):
        self.assertEqual(price_batch(self.jobs), price_batch(self.jobs, workers=2, chunk=400))

    def test_repeat_runs_identical(self):
        self.assertEqual(price_batch(self.jobs), price_batch(self.jobs))


if __name__ == "__main__":
    unittest.main()
