# Dated instruments and allocation constraints

`quantlab.instruments` generates date-aware schedules, day-count fractions, and calendar adjustments for the native C++20 cashflow models in `quantlab-core.exe`. For constrained asset allocation, `constrained_portfolio` solves general constrained mean-variance quadratic programs directly in `quantlab-core.exe`, while `cvar_optimize`—one of only two registered methods alongside `convex_calibrate` that execute outside `quantlab-core.exe`—runs scenario Conditional Value-at-Risk linear programs through the pinned native C++ HiGHS solver bundled with SciPy (`scipy-highs`). Both optimizers are numerical research tools; internal and independent numerical cross-checks do not constitute external model audit or production certification.

## Dates, day counts, and schedule generation

Dates are plain ISO `YYYY-MM-DD` strings carrying no implicit timezone or intraday clock. Five day-count conventions are supported: `ACT/360`, `ACT/365F`, `ACT/ACT ISDA`, `30/360 US` (the US February-end convention), and `30E/360` (European). The shorthand `ACT/ACT` aliases `ACT/ACT ISDA`—not bond-coupon ISMA/ICMA accrual—and `30/360` aliases `30/360 US`; stored instrument specifications should always record the full convention name. Reversed date intervals return the negation of the forward year fraction.

`adjust(date, convention, calendar)` supports `following`, `modified_following`, `preceding`, `modified_preceding`, and `unadjusted`. `advance_business_days` shifts forward or backward by an integer business-day lag, leaving the supplied date untouched when the lag is zero.

`schedule` builds explicit coupon and cashflow legs from start and end dates, tenor frequency in months, generation direction, holiday calendar, business-day adjustment, civil month-end flag, payment lag, accrual day count, settlement date, and discount-time day count. Month stepping stays anchored to the initial start or maturity date so a February clamp never drifts subsequent dates, and `end_of_month = True` preserves the final **calendar** day of the anchor month prior to business-day adjustment. Short front or back stubs are preserved cleanly. Accrual year fractions are measured over unadjusted legal accrual dates, payment dates apply business-day adjustment plus `payment_lag`, and payment times are measured from the explicit settlement date; schedules whose adjusted dates collapse or invert are rejected.

```python
from quantlab.instruments import schedule

cashflow_schedule = schedule(
    "2026-02-15", "2027-01-31", 6,
    calendar="NYSE", business_day="modified_following",
    direction="backward", end_of_month=True,
    day_count="ACT/360", settlement="2026-02-17",
    time_day_count="ACT/365F", payment_lag=0,
)
# Inspect periods and the security's legal terms before mapping payment_times
# and accruals to the native bond/swap model.
```

Nothing is inferred from a ticker symbol: coupon day counts, exchange calendars, ex-dividend windows, fixing lags, historical fixings, settlement cycles, OIS compounding rules, and accrued-interest conventions must be supplied explicitly. Attaching a dated schedule does not by itself convert the generic `bond` or `swap` contract into a legally complete market-standard instrument.

## Calendar coverage and sources

| Calendar | Coverage | Scope |
|---|---|---|
| `WEEKENDS` | 1900–2100 | Saturday and Sunday closures only; no exchange or bank holidays |
| `NYSE` | 2026–2028 | Published regular-core US cash-equity closures and listed early closes |
| `US_FEDERAL` | 2026–2028 | OPM federal employee holiday observances; not a securities settlement calendar |
| Custom object | Declared `start`–`end` | Caller-supplied holiday dates plus standard Saturday/Sunday weekends |

Bundled calendar tables are attributed as of 2026-12-05 to [official NYSE hours and calendars](https://www.nyse.com/trade/hours-calendars), the [NYSE 2026 calendar PDF](https://www.nyse.com/publicdocs/nyse/ICE_NYSE_2026_Yearly_Trading_Calendar.pdf), and [OPM federal holidays](https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/), and can be superseded at any time by unscheduled emergency closures or revised notices. Any date lookup outside declared coverage fails closed instead of extrapolating rules backward or forward (for instance, historical Juneteenth observances are never guessed), and QuantLab2 does not ship a universal global holiday or historical special-closure database.

`NYSE` and `US_FEDERAL` are intentionally distinct: Good Friday closes NYSE equities but is not an OPM federal holiday, Columbus Day is the reverse, and Friday `2027-12-31` is a federal observance of New Year's Day on which NYSE remains open. Neither table represents a US Treasury, SIFMA, or DTCC settlement calendar—select or supply the exact calendar dictated by the security's governing documentation.

Within the 2026–2028 window, `nyse_session(date)` maps regular-core 09:30–16:00 Eastern hours (and 13:00 early closes on `2026-11-27`, `2026-12-24`, `2027-11-26`, `2028-07-03`, and `2028-11-24`) into UTC using bounded modern US DST transitions; it does not cover NYSE Arca extended hours, overnight trading, or options sessions. Custom calendars use the JSON schema below and support full-day closures with Saturday/Sunday weekends only (no alternate weekends or early closes):

```json
{
  "name": "My settlement calendar",
  "start": "2026-01-01",
  "end": "2028-12-31",
  "holidays": ["2026-07-06"],
  "source": "Reference to the applicable published terms",
  "as_of": "2026-12-05"
}
```

## Native constrained mean-variance allocation: `constrained_portfolio`

Executing natively in `quantlab-core.exe`, `constrained_portfolio` minimizes the transaction-cost-penalized mean-variance objective:

```text
0.5 * risk_aversion * w' covariance w
  - expected_returns' w
  + sum(transaction_cost_bps_i / 10000 * abs(w_i - prior_i))
```

subject to box bounds, net exposure `sum(w) = budget`, optional linear exposure bands `linear_lower <= linear_matrix * w <= linear_upper` (with `null` leaving a side unbounded), optional minimum expected return, optional gross leverage `sum(abs(w)) <= gross_limit`, and optional full L1 turnover `sum(abs(w - prior)) <= turnover_limit`. Negative lower bounds permit short positions; net budget and gross leverage are independent constraints; turnover measures full two-sided L1 change (not divided by two); and transaction costs accept either a scalar or a per-asset vector. Supplying transaction costs or a turnover limit requires a `prior` weight vector summing to the declared net `budget`.

The optimizer implements an original convex ADMM splitting across a box/linear projection block, an L1 gross-leverage ball, and a weighted soft-threshold/turnover block, solving each primal weight update via positive-definite Cholesky factorization and rescaling dual variables across adaptive penalty updates. Because this is an original research solver rather than an externally audited commercial optimizer, it is cross-checked independently against SciPy SLSQP and analytical constrained optima.

Outputs expose convergence status, raw feasibility, primal and dual ADMM residuals, stationarity residual, per-constraint violations, realized gross exposure, L1 turnover, and transaction cost. Acceptance requires both stopping criteria and unscaled final feasibility/stationarity checks to pass. Simple box-versus-budget contradictions fail prior to iteration, whereas infeasible general linear bands may terminate without convergence because ADMM does not construct a Farkas infeasibility certificate—never treat a nonconverged weight vector as an accepted allocation.

`covariance` must be symmetric positive semidefinite with at least one positive asset variance, and covariance, expected returns, and cost inputs must share one common investment horizon and capital base. Short borrow fees, cash interest, nonlinear market impact, integer lot sizes, and financing haircuts are not inferred.

## Scenario CVaR allocation with pinned native HiGHS: `cvar_optimize`

`cvar_optimize` requires the optional pinned solver environment (`python -m pip install -r requirements-solver.txt`), validated against NumPy `2.5.4` and SciPy `1.18.1` to invoke the compiled C++ HiGHS linear-programming solver with no approximate fallback. It runs through `quantlab.solvers.run("cvar_optimize", params)` under catalog runtime `scipy-highs` rather than `quantlab-core.exe`.

Each row of `scenarios` holds aligned simple single-horizon asset returns, weighted by optional nonnegative `scenario_probabilities` summing to `1` (expected returns default to the probability-weighted scenario means unless explicitly supplied). The linear program minimizes:

```text
risk_aversion * [eta + sum(p_s * z_s) / (1 - confidence)]
  - expected_returns' w
  + (transaction_cost_bps / 10000) * sum(abs(w - prior))
```

subject to `z_s >= -scenario_s' w - eta` and `z_s >= 0`, using auxiliary epigraph variables to enforce gross leverage and full L1 turnover exactly inside the LP alongside box bounds, net budget, general linear exposure bands, and minimum expected return. `cvar_optimize` currently accepts a scalar `transaction_cost_bps`, which enters the optimization objective rather than shifting the scenario return distribution. Funding costs, integer share lots, and scenario-generation validity remain caller responsibilities.

Reported empirical VaR evaluates the weighted inverse CDF and empirical CVaR integrates the exact worst `1 - confidence` probability tail including fractional boundary atoms; whenever the optimal LP VaR threshold `eta` is nonunique, `eta` may differ from the reported inverse-CDF VaR while achieving the identical optimal CVaR objective.

HiGHS termination status (`optimal`, `infeasible`, `unbounded`, `time_limit`, etc.) is preserved verbatim. Acceptance additionally requires primal feasibility, dual stationarity, dual sign, and complementarity residuals all at most `1e-7`, rejecting runs where dual diagnostics are unavailable. Because the public SciPy wrapper does not expose a Farkas infeasibility ray here, `certificate_available` stays `false` (see the [SciPy HiGHS interface documentation](https://docs.scipy.org/doc/scipy/reference/optimize.linprog-highs.html)). Every run records Python, NumPy, SciPy, and HiGHS versions alongside hashes of the solver adapter and native HiGHS extension; reproducing a CVaR experiment requires archiving that adapter and matching solver runtime rather than `quantlab-core.exe` alone.

## Independent numerical evidence

After building `quantlab-core.exe` and installing the optional validation environment (QuantLib can stay isolated in `.validation-deps` and is not a shipping requirement), run `python scripts/validate_reference.py`. The script performs no network or package installs, writes a timestamped `.quantlab/evidence/<id>/reference-validation.json`, records seeds, tolerances, maximum errors, counterexamples, runtime versions, and binary/script hashes, and exits nonzero on any failure.

Its deterministic reference sweep validates all five day counts, NYSE closures, business-day adjustments, and anchored schedules against QuantLib; vanilla prices/Greeks, Black/Bachelier, SABR, and selected Heston benchmarks against QuantLib pricers; compatible curve, bond, and swap cashflows against QuantLib discount engines; covariance/PCA, HAC regression, and historical risk against NumPy/SciPy; `constrained_portfolio` QPs against SciPy SLSQP; and HiGHS CVaR optima against an independent two-asset evaluation grid—complementing unit tests for analytical optima, signed leverage, hard L1 turnover, cost-induced inaction, infeasibility, and nonconvergence. Passing this finite benchmark suite verifies numerical agreement on tested cases rather than certifying arbitrary payoffs, market conventions, or trading decisions.

QuantLib day-count reference implementations are publicly inspectable in [Actual/Actual](https://github.com/lballabio/QuantLib/blob/master/ql/time/daycounters/actualactual.hpp), [30/360](https://github.com/lballabio/QuantLib/blob/master/ql/time/daycounters/thirty360.hpp), and [date convention documentation](https://quantlib-python-docs.readthedocs.io/en/latest/dates.html).
