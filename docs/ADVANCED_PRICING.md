# Stochastic volatility, exercise PDE, and credit valuation

The C++ implementations are in `core/advanced_pricing.hpp`. The three methods
below extend the existing analytical workbench. Parameters are risk-neutral model
inputs supplied by the researcher; no market calibration or trade-convention
resolution is implied.

## `heston`: European stochastic-volatility options

The variance process is

`dv = kappa * (theta - v) dt + vol_of_vol * sqrt(v) dW`,

with initial `initial_variance`; stock/variance innovations have correlation
`rho`. Both variance inputs are **variances**, not percentage volatilities.
Other inputs are the existing spot/strike/rate/dividend/maturity/option fields.
Rates and dividend yields are flat and continuously compounded.

The implementation uses the stable little-trap characteristic-function form and
a single Lewis Fourier integral shifted by half an imaginary unit. The square
root uses its nonnegative-real branch; cancellation-free `b-d`, complex `log1p`
and `expm1` limits preserve numerical behavior for small vol-of-vol. The
`vol_of_vol=0` branch computes the deterministic integrated variance exactly and
calls the Black-Scholes limit. Expiry and absorbing zero variance also have exact
branches. Puts use put-call parity from the same call integral.

Composite Simpson quadrature is evaluated on three grids: `(U,N)`, `(U,2N)`, and
`(2U,4N)`. Defaults are `integration_limit=150`, `integration_steps=4096`, and
absolute price `tolerance=1e-6`. The output separates grid-refinement error,
tail-extension difference, no-arbitrage price bounds, raw price and any tiny
roundoff clipping. `converged` is true only if the empirical price error is within
tolerance and price bounds hold to that tolerance. Nonconvergence remains a
failed numerical acceptance result, even when a finite price is available.

The estimate is an empirical diagnostic, not a rigorous quadrature error bound.
Oscillatory tails, extreme moneyness, short maturity or difficult parameters can
need greater integration settings. Log-forward moneyness and model parameters
are bounded to the implementation's declared numerical range. Feller's condition
is reported separately: failure means the CIR variance can reach zero, not that
the model is automatically invalid. This method does not calibrate Heston or
claim stochastic-volatility Greeks, American exercise or an arbitrage-free
calibrated surface.

### Published benchmark

[Alan L. Lewis's author-site reference prices](https://financepress.com/2019/02/15/heston-model-reference-prices/)
use `S=100, r=.01, q=.02, T=1, initial_variance=.04` and variance drift
`1 - 4v`. This maps to this API's `kappa=4, theta=.25, vol_of_vol=1, rho=-.5`.
Published calls at strikes 80, 100 and 120 are respectively
26.774758743998854, 16.070154917028834 and 9.024913483457836. The numerical tests
match those values to seven decimal places and independently check parity.

## `finite_difference`: vanilla European/American PDE

Inputs are spot, strike, flat rate/dividend, constant volatility, maturity and
option type, plus `american=true`. The engine discretizes log spot on a symmetric
grid centered at the input spot, so the requested valuation point is a grid node.
The strike and conservative tail range determine domain width.

Backward Euler time stepping gives a fully implicit scheme. Central drift is used
only when both off-diagonal generator coefficients are nonnegative; otherwise a
monotone upwind drift is selected and reported. The time step must preserve the
implicit discount stability condition. European steps use a tridiagonal Thomas
solve. American steps solve the linear complementarity problem with projected
SOR, enforcing the exercise obstacle during every sweep rather than projecting
an unconstrained European solution only after solving.

Defaults are `space_steps=200`, `time_steps=400`, `domain_stddevs=6`, absolute
price `tolerance=.02`, `solver_tolerance=1e-8`, `omega=1.2`, and
`max_iterations=10000`. Space steps must be even. A per-request cell budget bounds
work; larger requested grids may require adjusting both dimensions within that
budget.

The complementarity condition checks both the price-payoff gap and PDE residual.
The explicitly returned `complementarity_acceptance_tolerance` is ten times the
iteration change tolerance. Every time step in every numerical check must solve
successfully. Independent coarse, doubled-mesh and expanded-domain valuations
then determine `mesh_price_difference` and `domain_price_difference`.
`converged` requires all solver and price acceptance tests. A finite price with
`solver_converged=false` or `converged=false` is not an accepted valuation.

Outputs include numerical delta/gamma, the observed discrete exercise boundary,
the stock-domain limits and optional `include_grid=true` stock/value arrays.
The European analytic value is a comparator, not an acceptance substitute for
American prices. At zero volatility, deterministic exercise values are evaluated
at endpoints and admissible stationary exercise times, giving an exact limiting
price rather than introducing artificial numerical diffusion.

Mesh/domain differences remain empirical diagnostics. Backward Euler is
first-order in time. This is a one-dimensional constant-volatility vanilla PDE;
discrete cash dividends, stochastic-volatility PDEs, exotics and real trade date
conventions are outside its scope.

## `credit_survival`: hazard, recovery, and CDS legs

Required `hazard_times` and `hazard_rates` define piecewise-constant nonnegative
hazards on successive intervals. `Q(0)=1`; survival is the exponential of the
negative integrated hazard. Supply either a flat continuous `rate` or positive
log-linear `curve_times`/`discount_factors`. Queries and cashflows cannot exceed
curve coverage unless the corresponding explicit extrapolation flag is enabled.

The default bond is a zero-coupon principal of `notional=100` at `maturity=5`.
Explicit `cashflow_times`/`cashflows` select another nonnegative schedule. Coupons
and principal pay only on survival; recovery is `notional * recovery_rate` paid
at default. Defaulted coupons are not separately recovered. Scheduled surviving
cashflow PV and recovery PV are returned separately.

An optional explicit `cds_payment_times`/`cds_accruals` schedule produces the
protection leg, risky annuity and par spread. Default-premium accrual is included
by default and can be disabled explicitly. Hazard and discount knots partition
each interval. On every partition, both discounted default probability and the
linearly accrued premium have exact exponential integrals, with stable small-rate
limits. These integrals are not midpoint approximations. Protection-buyer PV is
protection minus premium; when `cds_spread` is omitted, the par spread gives zero
PV by construction.

Hazards are supplied risk-neutral intensities, not empirical issuer default
forecasts or calibrated CDS probabilities. Explicit year fractions do not add
step-in dates, accrual rebates, front-end protection, payment lags or settlement
rules. This simplified cashflow engine is **not an ISDA-standard CDS pricer**.

## Verification and references

Eleven focused tests cover the published Heston values, deterministic and
near-zero-vol-of-vol limits, put-call parity, Feller/nonconvergence reporting,
European PDE price/Greeks against Black-Scholes, American exercise against a
2,000-step CRR comparator, full-grid exercise inequalities, deliberately failed
PSOR/mesh checks, exact flat/piecewise hazard identities, and an independent
CDS default-accrual calculation. Tests validate numerical behavior, not actual
trade completeness or independent model approval.

References consulted on 2026-12-05:

- [Albrecher et al., The Little Heston Trap](https://www.ma.imperial.ac.uk/~ajacquie/IC_Num_Methods/IC_Num_Methods_Docs/Literature/HestonTrap.pdf): stable characteristic-function formulation.
- [QuantLib Heston reference tests](https://codebrowser.dev/quantlib/quantlib/test-suite/hestonmodel.cpp.html): model parameterization and deterministic-limit validation practice.
- [Feng, Linetsky, Morales and Nocedal, complementarity problems in American option pricing](https://users.iems.northwestern.edu/~nocedal/PDFfiles/ameropt.pdf): obstacle/complementarity formulation and projected-SOR methods.
- [OpenGamma Strata CDS pricer conventions](https://strata.opengamma.io/apidocs/com/opengamma/strata/pricer/credit/IsdaCdsProductPricer.html): premium accrual, protection and risky-annuity distinctions.
- [ISDA CDS Standard Model documentation](https://www.cdsmodel.com/cdsmodel/documentation.html): the separate conventions and interoperability requirements of a standard market CDS pricer.

These are original implementations; no external pricing-library source is
embedded in the C++ modules.
