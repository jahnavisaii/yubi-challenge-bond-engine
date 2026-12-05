import random, unittest
from datetime import date
from decimal import Decimal
from tests._helpers import *
from yubi_bond import price_from_yield, yield_from_price, MaturedBondError, TermSheetError
from yubi_bond.bond import prepare
from yubi_bond.pricing import (NoYieldError, dirty_decimal, yield_decimal, accrued_decimal,
                               dirty_float, round_price)
from yubi_bond.synth import random_universe, SETTLE


class KnownValueTests(unittest.TestCase):
    def test_textbook_two_year_semiannual(self):
        # independent hand formula: 5% semi, 2y, yield 6% -> 2.5/1.03 + ... + 102.5/1.03^4
        b = simple_bond()
        expected = sum(2.5 / 1.03**k for k in range(1, 5)) + 100 / 1.03**4
        r = price_from_yield(b, date(2026, 6, 15), 0.06)
        self.assertAlmostEqual(r.clean, expected, places=10)
        self.assertEqual(r.accrued, 0.0)

    def test_par_invariant_exact_in_decimal(self):
        # yield == coupon on a coupon date => clean price is exactly 100
        for dc in (DayCount.THIRTY_360_US, DayCount.ACT_ACT_ICMA):
            for freq in (1, 2, 4, 12):
                b = simple_bond("0.0725", freq, dc, date(2020, 6, 15), date(2030, 6, 15))
                d = dirty_decimal(b, date(2026, 6, 15), Decimal("0.0725"))
                self.assertLess(abs(d - 100), Decimal("1e-30"), (dc, freq))

    def test_zero_yield_price_is_sum_of_cashflows(self):
        b = simple_bond("0.06", 2, issue=date(2026, 6, 15), maturity=date(2028, 6, 15))
        r = price_from_yield(b, date(2026, 6, 15), 0.0)
        self.assertAlmostEqual(r.dirty, 3 * 4 + 100, places=10)

    def test_accrued_on_coupon_date_is_zero_and_mid_period_half(self):
        b = simple_bond("0.06", 2)
        self.assertEqual(price_from_yield(b, date(2026, 12, 15), 0.05).accrued, 0.0)
        # 30/360: 15 Jun -> 15 Sep = 90 days = half of a 180-day period => 1.5
        self.assertAlmostEqual(price_from_yield(b, date(2026, 9, 15), 0.05).accrued, 1.5, places=12)

    def test_zero_coupon_closed_form(self):
        b = Bond("Z", date(2026, 1, 1), date(2029, 1, 1), Decimal(0), 0, DayCount.ACT_365F, yield_freq=2)
        s = date(2026, 1, 1)
        t = (date(2029, 1, 1) - s).days / 365
        self.assertAlmostEqual(price_from_yield(b, s, 0.08).clean, 100 / 1.04 ** (2 * t), places=10)

    def test_last_period_uses_simple_interest(self):
        b = simple_bond("0.06", 2, issue=date(2026, 6, 15), maturity=date(2027, 6, 15))
        s = date(2027, 2, 15)   # 30/360: 120 of 180 days left in last period
        w = 120 / 180
        expected_dirty = 103 / (1 + w * 0.05 / 2)
        self.assertAlmostEqual(price_from_yield(b, s, 0.05).dirty, expected_dirty, places=12)


class EdgeCaseTests(unittest.TestCase):
    def test_settle_on_or_after_maturity_rejected(self):
        b = simple_bond()
        for s in (b.maturity, date(2029, 1, 1)):
            with self.assertRaises(MaturedBondError):
                price_from_yield(b, s, 0.05)

    def test_settle_before_issue_rejected(self):
        with self.assertRaises(TermSheetError):
            price_from_yield(simple_bond(), date(2026, 1, 1), 0.05)

    def test_negative_yield_ok_but_below_floor_rejected(self):
        b = simple_bond()
        self.assertGreater(price_from_yield(b, date(2026, 6, 15), -0.01).clean, 110)
        with self.assertRaises(ValueError):
            price_from_yield(b, date(2026, 6, 15), -2.5)    # 1 + y/f <= 0

    def test_unreachable_price_raises_not_returns_garbage(self):
        b = simple_bond()
        for bad in (1e-9, 1e60):   # both outside the supported yield bracket
            with self.assertRaises(NoYieldError):
                yield_from_price(b, date(2026, 6, 15), bad)

    def test_long_monthly_bond_solver_does_not_overflow(self):
        # regression: first solver bracket (-f*0.999999) overflowed floats for long high-frequency bonds
        b = Bond("LM", date(2026, 1, 1), date(2056, 1, 1), Decimal("0.07"), 12, DayCount.THIRTY_360_US)
        clean = price_from_yield(b, date(2026, 1, 1), 0.07).clean
        self.assertAlmostEqual(yield_from_price(b, date(2026, 1, 1), clean), 0.07, places=10)

    def test_term_sheet_validation(self):
        base = dict(isin="X", issue=date(2026, 1, 1), maturity=date(2028, 1, 1),
                    coupon=Decimal("0.05"), freq=2, daycount=DayCount.ACT_360)
        for patch in ({"freq": 3}, {"maturity": date(2025, 1, 1)}, {"coupon": Decimal("-0.01")},
                      {"freq": 0}, {"redemption": Decimal(0)}):
            with self.assertRaises(TermSheetError, msg=str(patch)):
                Bond(**{**base, **patch})
        with self.assertRaises(TermSheetError):
            Bond.from_dict({"isin": "X"})                       # missing fields
        with self.assertRaises(TermSheetError):
            Bond.from_dict({"isin": "X", "issue": "2026-02-30", "maturity": "2028-01-01",
                            "coupon": "0.05", "freq": 2, "daycount": "ACT/360"})   # impossible date

    def test_feb29_maturity_prices(self):
        b = Bond("L", date(2024, 2, 29), date(2028, 2, 29), Decimal("0.05"), 2, DayCount.ACT_ACT_ISDA, eom=True)
        r = price_from_yield(b, date(2026, 11, 3), 0.05)
        self.assertTrue(0 < r.accrued < 5)

    def test_price_independent_of_isin(self):
        # guard against hardcoding: renaming a bond must not change a single bit
        from dataclasses import replace
        b = simple_bond()
        a = price_from_yield(b, date(2026, 9, 1), 0.043)
        c = price_from_yield(replace(b, isin="SOMETHING-ELSE"), date(2026, 9, 1), 0.043)
        self.assertEqual(a, c)


class PropertyTests(unittest.TestCase):
    """Seeded random universe covering every day count, frequency, BDC, stubs, zeros."""
    N = 1500

    @classmethod
    def setUpClass(cls):
        cls.bonds = random_universe(cls.N, seed=2026)
        cls.rng = random.Random(99)

    def test_price_strictly_decreasing_in_yield(self):
        for b in self.bonds[:500]:
            p = prepare(b, SETTLE)
            ys = [-0.02, 0.0, 0.03, 0.07, 0.15, 0.40]
            ds = [dirty_float(p, y) for y in ys]
            self.assertTrue(all(x > y for x, y in zip(ds, ds[1:])), b.isin)

    def test_roundtrip_yield_price_yield(self):
        worst = 0.0
        for b in self.bonds:
            y = self.rng.uniform(-0.01, 0.30)
            clean = price_from_yield(b, SETTLE, y).clean
            y2 = yield_from_price(b, SETTLE, clean)
            worst = max(worst, abs(y2 - y))
        self.assertLess(worst, 1e-9)

    def test_float_matches_decimal_reference(self):
        worst = 0.0
        for b in self.bonds[:600]:
            y = self.rng.uniform(-0.01, 0.25)
            fl = price_from_yield(b, SETTLE, y).dirty
            dc = float(dirty_decimal(b, SETTLE, Decimal(repr(y))))
            worst = max(worst, abs(fl - dc) / dc)
        self.assertLess(worst, 1e-12)

    def test_yield_solver_matches_decimal_bisection(self):
        for b in self.bonds[:25]:
            clean = price_from_yield(b, SETTLE, 0.065).clean
            yd = yield_decimal(b, SETTLE, Decimal(repr(clean)))
            self.assertAlmostEqual(float(yd), yield_from_price(b, SETTLE, clean), places=9)

    def test_risk_numbers_match_finite_differences(self):
        h = 1e-5
        for b in self.bonds[:400]:
            y = 0.06
            r = price_from_yield(b, SETTLE, y)
            up, dn = (price_from_yield(b, SETTLE, y + s * h).dirty for s in (1, -1))
            fd1 = -(up - dn) / (2 * h) / r.dirty
            fd2 = (up - 2 * r.dirty + dn) / h**2 / r.dirty
            self.assertAlmostEqual(r.mod_duration, fd1, delta=1e-6 * max(1, r.mod_duration), msg=b.isin)
            self.assertAlmostEqual(r.convexity, fd2, delta=2e-3 * max(1, r.convexity), msg=b.isin)

    def test_basic_sanity_invariants(self):
        for b in self.bonds:
            r = price_from_yield(b, SETTLE, 0.07)
            self.assertGreater(r.dirty, 0)
            self.assertGreaterEqual(r.accrued, 0)
            self.assertAlmostEqual(r.clean, r.dirty - r.accrued, places=12)
            self.assertGreater(r.convexity, 0)
            self.assertGreater(r.mod_duration, 0)
            self.assertLessEqual(r.mac_duration, (b.maturity - SETTLE).days / 365.0 + 0.6)
            p = prepare(b, SETTLE)
            self.assertLessEqual(r.accrued, p.cf_f[0] + 1e-9)    # can't accrue more than the next coupon

    def test_rounding_helper_is_half_up(self):
        self.assertEqual(round_price(Decimal("99.1234565"), 6), Decimal("99.123457"))
        self.assertEqual(round_price(Decimal("99.1234564"), 6), Decimal("99.123456"))


if __name__ == "__main__":
    unittest.main()
