# Dated instruments and allocation constraints

`quantlab.instruments` supplies date-aware inputs for the C++ cashflow models.
`constrained_portfolio` supplies general constrained mean-variance allocation in
C++; `cvar_optimize` supplies scenario allocation through the native C++ HiGHS
solver bundled with SciPy. These are numerical research tools. Numerical
cross-checks do not constitute independent external review or production
certification.

## Dates and conventions

Dates are ISO `YYYY-MM-DD`, with no implicit timezone or intraday timestamp.
Supported day counts are ACT/360, ACT/365F, ACT/ACT ISDA, 30/360 US (the USA
February-end convention) and 30E/360 (European). `ACT/ACT` aliases ISDA; it does
not select bond-coupon ISMA/ICMA accrual. `30/360` aliases US. Use the complete
name in stored instrument terms. Reversed intervals return the negative of the
forward interval.

`adjust(date, convention, calendar)` accepts following, modified following,
preceding, modified preceding, and unadjusted, with underscore-separated names
in Python. `advance_business_days` accepts positive or negative business-day
lags; a zero lag leaves the supplied date unchanged.

`schedule` takes explicit start/end, frequency in months, generation direction,
calendar, date adjustment, civil month-end flag, payment lag, accrual day count,
settlement date and time day count. Month generation stays anchored to the
initial start or maturity; a February truncation does not cause subsequent
months to drift. The month-end flag preserves the last **calendar** day of an
anchor month, with business-day adjustment applied subsequently. A short first
or last stub is preserved. Accrual fractions use the unadjusted legal accrual
dates, while payment dates use adjustment plus the specified business-day lag.
The returned payment times are calculated from the explicit settlement date.
Adjusted dates that collapse or reverse are rejected.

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

No coupon day count, exchange, business calendar, ex-dividend window, fixing
lag, historic fixing, settlement convention, OIS compounding or bond accrued
interest is inferred from a ticker. A date-aware schedule does not, by itself,
turn the generic C++ bond or swap model into a market-standard instrument.

## Calendar coverage and sources

| Calendar | Coverage | Meaning |
|---|---|---|
| `WEEKENDS` | 1900–2100 | Saturday/Sunday only; no market holidays |
| `NYSE` | 2026–2028 | Explicit published regular-core cash-equity closures and listed early closes |
| `US_FEDERAL` | 2026–2028 | Federal employee holiday observance; no settlement-market claim |
| Custom object | Declared start/end | User-supplied holidays plus Saturday/Sunday |

The bundled snapshot is attributed as of 2026-12-05 to the
[official NYSE hours and calendars](https://www.nyse.com/trade/hours-calendars),
the [NYSE 2026 calendar PDF](https://www.nyse.com/publicdocs/nyse/ICE_NYSE_2026_Yearly_Trading_Calendar.pdf),
and [OPM federal holidays](https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/).
The snapshot can be superseded by emergency closures or subsequent notices.
Operations outside declared coverage fail rather than extrapolating historical
holiday rules. In particular, no historical Juneteenth observance is inferred.
There is no bundled complete worldwide calendar or historical special-closure
database.

`NYSE` and `US_FEDERAL` are deliberately distinct. Good Friday is a NYSE closure
but not an OPM federal holiday; Columbus Day is the converse. Friday 2027-12-31
is a federal employee observance of the Saturday New Year but an open NYSE
date. Neither calendar is presented as a US Treasury, SIFMA or DTCC settlement
calendar. Choose or provide the calendar specified in the security's terms.

`nyse_session(date)` returns the published regular-core 09:30–16:00 Eastern
session as UTC, or the published 13:00 early close. Its bounded modern US DST
rule applies only within the declared 2026–2028 coverage. It does not describe
NYSE Arca, overnight sessions or options sessions. The explicit early-close
dates are 2026-11-27, 2026-12-24, 2027-11-26, 2028-07-03 and 2028-11-24.

Custom calendars have this form:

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

The custom list is authoritative only as supplied by its user. It supports full
date closures and an ordinary Saturday/Sunday weekend; it does not infer
alternate weekends, intraday sessions, or early closes.

## Native constrained mean-variance allocation

`constrained_portfolio` minimizes

`0.5 * risk_aversion * w' covariance w - expected_returns' w
 + sum(transaction_cost_bps_i / 10000 * abs(w_i - prior_i))`

subject to box bounds, `sum(w) = budget`, optional general exposures
`linear_lower <= linear_matrix * w <= linear_upper`, optional minimum expected
return, optional `sum(abs(w)) <= gross_limit`, and optional
`sum(abs(w - prior)) <= turnover_limit`. Negative lower bounds enable short
positions. A null general-exposure bound means that side is unbounded. The
budget is **net** exposure; gross leverage is a separate constraint. Turnover
is the full L1 change, not the quantity divided by two. Cost inputs may be a
scalar or one value per asset. A prior portfolio must have the specified net
budget and is required for transaction costs or turnover caps.

The implementation uses an original convex ADMM split into a box/linear block,
an L1 leverage ball, and a weighted soft-threshold/turnover block. Each weight
update solves a positive-definite linear system by Cholesky factorization.
Adaptive penalty changes rescale dual variables. This solver is not a mature
externally reviewed optimizer. It is independently cross-checked against
SciPy SLSQP and analytical constrained solutions.

The response exposes convergence, raw feasibility, primal and dual ADMM
residuals, stationarity residual, constraint-specific violations, realized gross
exposure, full L1 turnover and transaction cost. A result is accepted only if
both iteration stopping tests and final unscaled feasibility/stationarity
checks pass. Infeasible general exposures may terminate without convergence;
the method does not provide a Farkas infeasibility certificate. A nonconverged
weight vector is diagnostic output, not an accepted allocation. Simple box/net
contradictions are rejected before iteration.

Covariance must be symmetric positive semidefinite with at least one positive
variance. Covariance, expected returns and costs refer to the same investment
horizon. Positions, net/gross exposure and turnover are fractions of the same
capital base. Borrow fees, cash interest, nonlinear market impact, lot sizes,
integer positions and funding constraints are not inferred.

## Scenario CVaR allocation with native HiGHS

Install the pinned optional solver environment using
`python -m pip install -r requirements-solver.txt`. The currently validated pins
are NumPy 2.5.4 and SciPy 1.18.1. These dependencies supply the C++ HiGHS engine;
there is no handwritten approximate optimization fallback. The method runs
through `quantlab.solvers.run("cvar_optimize", params)` and has catalog runtime
`scipy-highs`, rather than executing `quantlab-core.exe`.

Each row of `scenarios` contains aligned simple asset returns for one common
horizon. Optional `scenario_probabilities` must be nonnegative and sum to one.
The mean vector defaults to the probability-weighted scenario means, or can be
supplied explicitly. The objective is

`risk_aversion * [eta + sum(p_s * z_s) / (1 - confidence)]
 - expected_returns' w + transaction_cost_bps / 10000 * sum(abs(w - prior))`

with `z_s >= -scenario_s' w - eta`, `z_s >= 0`. Absolute-value epigraph variables
enforce gross leverage and L1 turnover in a genuine linear program. Position
bounds, net budget, general linear exposures and minimum expected return use
the same meanings as the native QP. The CVaR adapter currently accepts scalar
transaction-cost bps. Costs affect the objective, not the scenario loss
distribution. Cash/funding, integer lots and scenario statistical validity are
not inferred.

The returned empirical VaR uses the weighted inverse CDF. Empirical CVaR
integrates exactly the worst `1 - confidence` probability mass, including a
fractional boundary atom. The optimized LP threshold may differ from the
reported empirical VaR when the optimum threshold is nonunique; their CVaR
objectives agree.

HiGHS status is preserved, including infeasible, unbounded and time-limit
outcomes. Success additionally requires absolute primal feasibility, dual
stationarity, dual-sign and complementarity residuals at most `1e-7`. Missing
dual diagnostics cannot produce an accepted result. The public SciPy wrapper
does not expose an infeasibility certificate here, so
`certificate_available` remains false. See the
[SciPy HiGHS interface and status definitions](https://docs.scipy.org/doc/scipy/reference/optimize.linprog-highs.html).
Runtime identity includes Python, NumPy, SciPy and native HiGHS versions, the
adapter content hash and the native HiGHS extension hash. Experiments must
archive this adapter and identity; the standard C++ executable alone cannot
reproduce a CVaR run.

## Independent numerical evidence

Run `python scripts/validate_reference.py` after building the core and installing
the optional validation dependencies. QuantLib can be isolated in
`.validation-deps`; it is not a shipping requirement. The validation script
does not install packages or fetch credentials. It writes a new versioned
`.quantlab/evidence/<id>/reference-validation.json` and exits nonzero when a
comparison fails. The evidence records seeds, checks, tolerances, maximum
errors, counterexamples, runtime versions and engine/script/native solver
content hashes.

The deterministic sweep compares all five day counts, NYSE full-day dates,
business-day adjustment and anchored schedules against QuantLib; vanilla
prices/Greeks, Black/Bachelier, SABR and selected Heston cases against its
pricing implementations; compatible explicit curve/bond/swap cashflows against
its discount curves and cashflow functions; covariance/PCA, regression/HAC and
historical risk against NumPy/SciPy; native constrained QPs against SLSQP; and
HiGHS CVaR against an independently evaluated two-asset mesh. It complements
unit tests for known optima, signed leverage, hard L1 turnover, cost-induced
inaction, infeasibility and nonconvergence. This finite suite does not validate
every payoff, calibration, market convention, model assumption or trading
decision.

Day-count reference implementations are also inspectable in QuantLib's
[Actual/Actual source](https://github.com/lballabio/QuantLib/blob/master/ql/time/daycounters/actualactual.hpp),
[30/360 source](https://github.com/lballabio/QuantLib/blob/master/ql/time/daycounters/thirty360.hpp)
and [date convention documentation](https://quantlib-python-docs.readthedocs.io/en/latest/dates.html).
