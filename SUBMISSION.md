**Submission Header:** Problem 1 – High-Precision Bond Pricing Engine
**Candidate Name:** [YOUR FULL NAME]
**Institution & Roll Identifier:** [VIT-AP University | YOUR ROLL NUMBER]
**GitHub Repository Link:** [YOUR REPO URL]
**Target Commit Hash:** [OUTPUT OF `git rev-parse HEAD`]

## 1. Problem Definition
Given a term sheet and a settlement date, produce a price (or yield) that is exactly reproducible, for thousands of bonds per second. The hard part is the conventions: day counts, month-end rolling, stubs, business-day adjustment, the "street" yield rule. I read "price elasticity of demand" as a book-building question: how does order quantity respond to price, and which price clears a target issue size?

## 2. Solution Approach with use case
Use case: a desk reprices its bond universe whenever yields move.
1. Load validated term sheets (immutable `Bond`; bad input raises `TermSheetError`).
2. The first pricing of a (bond, settlement) pair builds the schedule and cash flows once and caches them.
3. Each tick re-runs only the yield-dependent part: clean/dirty/accrued, duration, convexity, DV01.
4. Price → yield uses a solver; curve pricing and z-spread support relative value.
5. For a new issue, fit demand from the order book and read off the clearing price.

Trade-offs: (a) a float fast path checked against a 40-digit Decimal oracle, because Decimal everywhere was about 12× slower (186 µs vs 16 µs per bond); (b) exact `Fraction` accruals, converted to float only at the end; (c) standard library only: free reproducibility, but no NumPy vectorisation.

## 3. User Interface Design
Command line only (`make run`, `make test`); I skipped a UI to spend the time on correctness.

## 4. System Architecture & Technical Approach
With `f` periods per year, `n` remaining flows and `w = days(settle, next coupon) / days(regular period)`:

P = Σ CF_i · (1 + y/f)^−(w + i − 1); clean = P − accrued; accrued = c · 100 · yearfrac(period start, settle).

The last coupon period uses simple interest, P = CF / (1 + w·y/f). Risk is analytic: modified duration = −P′/P, convexity = P″/P, DV01 = −P′·1e−4.
Schedules roll back from maturity, every date computed from the maturity anchor, so 31-Aug → 28-Feb → 31-Aug does not drift.
Yield solver: Newton inside a maintained bracket, bisection whenever Newton leaves it (price is strictly decreasing in yield). Curve: log-linear discount factors, flat-zero extrapolation. Demand: Q = A·P^e fitted by OLS on logs, with a t-based 95% interval.

## 5. Invariants, Concurrency & Edge Conditions
Invariants tested: yield = coupon on a coupon date gives clean exactly 100 (Decimal, 1e−30); price strictly decreasing in yield; float/Decimal parity; analytic duration and convexity match finite differences; accrued never negative or above the next coupon; results bit-identical across ordering, repeats and 1-vs-2 worker processes; renaming an ISIN changes nothing.
Edge cases: settle on a coupon date, at or after maturity, before issue; negative yields; unreachable prices; short first stubs; Feb-29 and EOM schedules; Saturday month-end; holidays; an all-holiday calendar; 30-year monthly bond; invalid term sheets. 47 tests, including 1,500 seeded random bonds across every day count and frequency.

## 6. Empirical Benchmarks & Performance Metrics
Environment: 1 vCPU Linux container, Python 3.12.3, single process. Data: seeded synthetic universe of 5,000 bonds (random conventions, stubs, zeros), 20 yield ticks. Ranges over three runs:
- Warm repricing with all risk: **≈ 69–77k bonds/s**
- Cold start (schedule + cash flows + price): ≈ 2.5–3k bonds/s
- Single-call latency: p50 ≈ 8–10 µs, p99 ≈ 72–79 µs
- Price → yield: ≈ 15k solves/s
- Float vs Decimal, 3,000 random bonds: max abs diff 8.1e−12 per 100
- Elasticity: fitted −1.83 (true −1.8), CI [−2.29, −1.37]; over 200 seeded books the 95% interval covered the truth 190 times.

## 7. Trade-Off Analysis & Scalability Limits
Caching trades memory for speed (131k-entry cap). The constant-elasticity model ignores endogeneity. Not supported: callable, floating or amortising bonds, ex-coupon periods.
At 10× scale the cold path breaks first (≈ 350 µs per bond, mostly `Fraction` and date arithmetic) and the cache would thrash. Remedy: build schedules in a nightly batch, store columnar cash-flow arrays, price with a vectorised or Rust kernel, shard by ISIN.

## 8. AI Assistance Audit Log
Tools: Claude (Anthropic) wrote the first draft of code, tests and docs; I [EDIT: describe what you reviewed and changed].
Flaw 1, solver overflow: the AI set the lower yield bracket to −f·0.999999. My property test raised `OverflowError` on a 30-year monthly bond, since (1e−6)^−360 overflows a float. Fix: −99% floor, `OverflowError` mapped to `ValueError`, regression test added.
Flaw 2, wrong test expectations: the AI asserted that an EOM schedule had two dates (it has three) and that a 1e9 price was unreachable. Hand-checking showed the tests were wrong, not the engine, so I fixed the tests.
