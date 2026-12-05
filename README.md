# Yubi Challenge - Problem 1: High-Precision Bond Pricing Engine

A deterministic bond pricing engine in pure Python 3.12 (standard library only, so there is
nothing to pin except the interpreter).

## Run it

```bash
make run        # builds nothing, runs the whole demo + benchmark on sample data (~10 s)
# or
docker build -t yubi-bond . && docker run --rm yubi-bond
make test       # 47 unit / edge-case / invariant tests (~5 s)
```

`make run` prints: (1) the 8 sample term sheets in `sample_data/bonds.json` priced from yield
with accrued, duration, convexity, DV01 and a yield round-trip; (2) curve pricing + z-spread;
(3) price-elasticity-of-demand fit and a book-clearing price; (4) float-vs-Decimal parity on 3000
random bonds; (5) throughput and latency numbers.

## How it flows

```
term sheet (JSON) -> Bond (validated, immutable)
        |                      |
        |             schedule.py: coupon dates rolled back from maturity (EOM rule, stubs,
        |                          business-day adjusted pay dates)
        v                      v
   prepare(bond, settle)  <-- daycount.py: exact Fractions for accrual / coupons
        |  cached, yield-independent: cash flows, w, accrued, pay dates
        +--> float fast path ----> price, accrued, Macaulay/modified duration, convexity, DV01
        |                          yield solver (safeguarded Newton + bisection)
        +--> Decimal reference --> 40-digit oracle used by the parity tests
        +--> curve.py -----------> discount from zero curve, z-spread solver
elasticity.py: log-log OLS demand fit -> clearing price -> implied yield (book-building)
engine.py: batch pricing, optional process pool (bit-identical to serial)
```

## Layout

| Path | What |
|---|---|
| `src/yubi_bond/` | engine (dates, daycount, schedule, bond, pricing, curve, elasticity, engine, synth, demo) |
| `tests/` | `unittest` suite: known values, property tests on 1500 random bonds, edge cases |
| `sample_data/bonds.json` | hand-written term sheets (stub, EOM, zero, ICMA, monthly, last period...) |
| `SUBMISSION.md` | the write-up |

## Conventions (so nobody has to guess)

* Prices are per 100 nominal. Yields are decimals (7.25% = 0.0725) with the bond's own compounding.
* Street yield convention: exponent of the first cash flow is `w` = days(settle, next coupon) /
  days(regular period); last coupon period uses simple interest.
* Accrued uses the bond's day count; coupon dates are unadjusted for accrual, adjusted for payment.
* Supported day counts: ACT/360, ACT/365F, 30/360US, 30E/360, ACT/ACT ISDA, ACT/ACT ICMA.
* Not supported (on purpose, documented in SUBMISSION.md): calls/puts, floaters, amortisation,
  when-issued settlement, ex-coupon periods, holiday calendars (caller supplies holiday dates).
