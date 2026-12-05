import unittest
from datetime import date
from fractions import Fraction
from tests._helpers import *
from yubi_bond.daycount import year_fraction, DayCount as D
from yubi_bond.dates import add_months, BusinessCalendar
from yubi_bond.schedule import build_schedule


class DayCountTests(unittest.TestCase):
    def test_isda_known_example(self):
        # ISDA 2006 definitions example: 61/365 + 121/366
        yf = year_fraction(D.ACT_ACT_ISDA, date(2003, 11, 1), date(2004, 5, 1))
        self.assertEqual(yf, Fraction(61, 365) + Fraction(121, 366))
        self.assertAlmostEqual(float(yf), 0.497724, places=6)

    def test_isda_multi_year_spans_whole_years(self):
        yf = year_fraction(D.ACT_ACT_ISDA, date(2023, 7, 1), date(2026, 7, 1))
        # 2023-07-01..2024-01-01 = 184/365 ; 2024 full ; 2025 full ; 2026-01-01..07-01 = 181/365
        self.assertEqual(yf, Fraction(184, 365) + 2 + Fraction(181, 365))

    def test_30_360_variants_differ_where_they_should(self):
        a, b = date(2026, 1, 15), date(2026, 3, 31)
        self.assertEqual(year_fraction(D.THIRTY_360_US, a, b), Fraction(76, 360))
        self.assertEqual(year_fraction(D.THIRTY_E_360, a, b), Fraction(75, 360))
        self.assertEqual(year_fraction(D.THIRTY_360_US, date(2026, 1, 31), date(2026, 3, 1)), Fraction(31, 360))

    def test_act_conventions(self):
        a, b = date(2024, 1, 1), date(2025, 1, 1)   # 366 actual days
        self.assertEqual(year_fraction(D.ACT_360, a, b), Fraction(366, 360))
        self.assertEqual(year_fraction(D.ACT_365F, a, b), Fraction(366, 365))

    def test_icma_regular_period_is_exactly_one_over_freq(self):
        for f, (s, e) in {2: (date(2026, 6, 15), date(2026, 12, 15)), 4: (date(2026, 2, 28), date(2026, 5, 28))}.items():
            self.assertEqual(year_fraction(D.ACT_ACT_ICMA, s, e, s, e, f), Fraction(1, f))

    def test_reversed_dates_rejected(self):
        with self.assertRaises(ValueError):
            year_fraction(D.ACT_360, date(2026, 2, 1), date(2026, 1, 1))


class ScheduleTests(unittest.TestCase):
    def build(self, issue, mat, freq, eom=False, cal=BusinessCalendar(), bdc=BDC.NONE):
        return build_schedule(issue, mat, freq, eom, cal, bdc)

    def test_no_month_end_drift(self):
        s = self.build(date(2024, 1, 1), date(2028, 8, 31), 2)
        self.assertTrue(all(p.end.day in (28, 29, 31) for p in s))
        self.assertEqual([p.end.day for p in s if p.end.month == 8], [31] * 5)  # Aug 2024..2028 all stay 31

    def test_eom_rule(self):
        s = self.build(date(2026, 1, 1), date(2028, 2, 29), 1, eom=True)
        self.assertEqual([p.end for p in s], [date(2026, 2, 28), date(2027, 2, 28), date(2028, 2, 29)])

    def test_short_first_stub(self):
        s = self.build(date(2026, 10, 20), date(2031, 4, 30), 2)
        self.assertEqual(s[0].start, date(2026, 10, 20))
        self.assertEqual(s[0].end, date(2026, 10, 30))
        self.assertEqual(s[0].ref_start, date(2026, 4, 30))   # notional regular start
        self.assertEqual(len(s), 10)

    def test_issue_on_coupon_date_has_no_stub(self):
        s = self.build(date(2026, 6, 15), date(2028, 6, 15), 2)
        self.assertEqual(len(s), 4)
        self.assertEqual(s[0].start, s[0].ref_start)

    def test_periods_are_contiguous(self):
        s = self.build(date(2025, 3, 3), date(2033, 9, 17), 4)
        for a, b in zip(s, s[1:]):
            self.assertEqual(a.end, b.start)
        self.assertEqual(s[-1].end, date(2033, 9, 17))

    def test_business_day_conventions(self):
        cal = BusinessCalendar()
        sat = date(2026, 10, 31)     # Saturday, month end
        self.assertEqual(cal.adjust(sat, BDC.FOLLOWING), date(2026, 11, 2))
        self.assertEqual(cal.adjust(sat, BDC.PRECEDING), date(2026, 10, 30))
        self.assertEqual(cal.adjust(sat, BDC.MODIFIED_FOLLOWING), date(2026, 10, 30))  # would cross month
        self.assertEqual(cal.adjust(sat, BDC.NONE), sat)

    def test_holiday_is_skipped(self):
        cal = BusinessCalendar("X", frozenset({date(2027, 1, 26)}))   # a Tuesday
        self.assertEqual(cal.adjust(date(2027, 1, 26), BDC.FOLLOWING), date(2027, 1, 27))

    def test_all_holiday_calendar_does_not_hang(self):
        class AllHol(BusinessCalendar):
            def is_business_day(self, d): return False
        with self.assertRaises(ValueError):
            AllHol().adjust(date(2026, 1, 1), BDC.FOLLOWING)

    def test_add_months_clamps(self):
        self.assertEqual(add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(add_months(date(2026, 2, 28), 1, eom=True), date(2026, 3, 31))
        self.assertEqual(add_months(date(2026, 2, 28), 1, eom=False), date(2026, 3, 28))
