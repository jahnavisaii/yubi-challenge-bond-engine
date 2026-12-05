import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from datetime import date
from decimal import Decimal
from yubi_bond import Bond, DayCount, BDC

def simple_bond(coupon="0.05", freq=2, dc=DayCount.THIRTY_360_US, issue=date(2026, 6, 15),
                maturity=date(2028, 6, 15), **kw):
    return Bond("T", issue, maturity, Decimal(coupon), freq, dc, **kw)
