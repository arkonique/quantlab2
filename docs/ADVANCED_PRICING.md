# Stochastic volatility, exercise PDE, and credit valuation

The three pricing models described here live in `core/advanced_pricing.hpp` and execute inside the native C++20 compute engine (`quantlab-core.exe`). They extend the baseline analytical workbench with stochastic-volatility integration, finite-difference early-exercise valuation, and piecewise-hazard credit cashflows. All parameters are caller-supplied risk-neutral model inputs; none of these methods performs implicit market calibration or trade-convention resolution.

## `heston`: European stochastic-volatility options

`heston` prices European calls and puts under the Heston variance diffusion:

```text
dv = kappa * (theta - v) dt + vol_of_vol * sqrt(v) dW
```

The process starts from `initial_variance`, with correlation `rho` between spot and variance innovations. Both `initial_variance` and `theta` are **variances**, not percentage volatilities. Remaining inputs follow the standard vanilla contract (`spot`, `strike`, `rate`, `dividend`, `maturity`, `option`), with flat, continuously compounded interest rates and dividend yields.

Numerically, the pricer evaluates the stable "little Heston trap" characteristic function inside a single Lewis Fourier integral shifted by half an imaginary unit. The complex square root stays on its nonnegative-real branch, and cancellation-free `b - d` together with complex `log1p` and `expm1` limits preserve accuracy as `vol_of_vol` approaches zero. Exact analytical branches handle `vol_of_vol = 0` (via exact deterministic integrated variance fed to the Black–Scholes limit), zero maturity, and absorbing zero variance. Put prices are derived from the call integral via put-call parity.

Integration uses composite Simpson quadrature across three grids—`(U, N)`, `(U, 2N)`, and `(2U, 4N)`—with defaults `integration_limit = 150`, `integration_steps = 4096`, and absolute price `tolerance = 1e-6`. The output separates grid-refinement error, tail-extension difference, no-arbitrage price bounds, the raw integral price, and any tiny roundoff clipping. The top-level `converged` flag is `true` only when the empirical price error is within `tolerance` and no-arbitrage bounds hold to that same tolerance; a finite price with `converged = false` is still a failed numerical acceptance check.

Keep in mind that these grid and tail differences are empirical diagnostics rather than rigorous quadrature error bounds. Oscillatory integrands, extreme moneyness, very short maturities, or steep parameter combinations can require larger `integration_limit` or `integration_steps` settings, while log-forward moneyness and model parameters are bounded to the engine's declared numerical range. Feller's condition is reported separately as a diagnostic: violating it means the CIR variance process can touch zero, not that the valuation is automatically invalid. This method does not calibrate Heston parameters, compute stochastic-volatility Greeks, handle American exercise, or certify an arbitrage-free volatility surface.

### Published benchmark

[Alan L. Lewis's author-site reference prices](https://financepress.com/2019/02/15/heston-model-reference-prices/) specify `S = 100`, `r = 0.01`, `q = 0.02`, `T = 1`, `initial_variance = 0.04`, and variance drift `1 - 4v`, which maps directly to `kappa = 4`, `theta = 0.25`, `vol_of_vol = 1`, and `rho = -0.5` in this API. The published call prices at strikes 80, 100, and 120 are `26.774758743998854`, `16.070154917028834`, and `9.024913483457836`, respectively. Automated numerical tests match all three reference values to seven decimal places and verify put-call parity independently.

## `finite_difference`: vanilla European and American PDE

`finite_difference` values vanilla European or American options (`american = true`) given spot, strike, flat continuous rate and dividend yield, constant volatility, maturity, and option type. The solver discretizes log-spot on a symmetric mesh centered on the input spot so the valuation point always lands directly on a grid node, sizing the domain width from the strike location and a conservative tail margin.

Time stepping uses fully implicit backward Euler. Central spatial drift is chosen only when both off-diagonal generator coefficients remain nonnegative; otherwise the engine switches automatically to monotone upwind drift and records the scheme used. Step sizes are checked against the implicit discounting stability condition. European time steps solve a tridiagonal system via the Thomas algorithm, whereas American time steps solve the linear complementarity problem via projected SOR (PSOR), enforcing the early-exercise obstacle during every relaxation sweep instead of projecting an unconstrained European solution after the fact.

Default controls are `space_steps = 200` (must be even), `time_steps = 400`, `domain_stddevs = 6`, absolute price `tolerance = 0.02`, `solver_tolerance = 1e-8`, `omega = 1.2`, and `max_iterations = 10000`. A per-request cell budget bounds total compute work, so requesting finer grids may require balancing space and time dimensions within that cap.

Complementarity acceptance checks both the price-to-payoff gap and the PDE residual against `complementarity_acceptance_tolerance`, which is explicitly returned as ten times the iteration-change tolerance. Every time step across every diagnostic solve must converge cleanly; independent coarse, doubled-mesh, and expanded-domain runs then produce `mesh_price_difference` and `domain_price_difference`. Setting `converged = true` requires all solver and price-tolerance gates to pass, so any finite value accompanied by `solver_converged = false` or `converged = false` must be treated as unaccepted.

Returned fields include numerical delta and gamma, the discrete exercise boundary, stock-domain bounds, and optional full stock/value arrays when `include_grid = true`. The analytical European value is included purely as a comparator and never substitutes for American convergence acceptance. When volatility is zero, the engine evaluates deterministic exercise payoffs directly at endpoints and admissible stationary exercise times, yielding an exact limiting price without artificial numerical diffusion.

Because mesh and domain differences are empirical diagnostics and backward Euler is first-order accurate in time, convergence settings should match the required precision. This solver covers one-dimensional constant-volatility vanilla payoffs only; discrete cash dividends, stochastic-volatility PDEs, exotic features, and legal trade-date conventions lie outside its scope.

## `credit_survival`: hazard curves, recovery, and CDS legs

`credit_survival` models default timing from required `hazard_times` and `hazard_rates` arrays defining piecewise-constant nonnegative hazard intensities on successive intervals, with `Q(0) = 1` and survival equal to the exponential of the negative integrated hazard. Discounting accepts either a flat continuously compounded `rate` or positive log-linear `curve_times` and `discount_factors`. Queries and cashflows beyond curve coverage are rejected unless the matching explicit extrapolation flag is enabled.

By default, the cashflow engine values a zero-coupon risky bond with `notional = 100` at `maturity = 5`, or callers can pass an explicit nonnegative `cashflow_times` and `cashflows` schedule. Coupons and principal pay only upon survival, while default pays `notional * recovery_rate` at the default time without separate recovery on defaulted coupons; surviving cashflow PV and recovery PV are reported separately.

Supplying optional `cds_payment_times` and `cds_accruals` schedules also computes the protection leg, risky annuity, and par spread. Default-premium accrual is enabled by default and can be switched off explicitly. The engine partitions each accrual interval across all hazard and discount knots and evaluates both discounted default probability and linearly accrued default premium through exact exponential integrals (with stable small-rate limits) rather than midpoint approximations. Protection-buyer PV equals protection leg minus premium leg; omitting `cds_spread` prices at the par spread so PV is zero by construction.

All hazard inputs are caller-supplied risk-neutral intensities rather than empirical default-probability forecasts or calibrated market CDS spreads. Explicit year fractions do not encode step-in dates, accrual rebates, front-end protection, payment lags, or settlement mechanics—this is a clean analytical cashflow engine, **not an ISDA-standard CDS pricer**.

## Verification and references

Eleven focused automated tests verify the published Heston benchmark prices, deterministic and near-zero `vol_of_vol` limits, put-call parity, Feller and nonconvergence reporting, European PDE prices and Greeks against Black–Scholes, American exercise against a 2,000-step CRR comparator, full-grid early-exercise inequalities, deliberately failed PSOR and mesh-acceptance checks, exact flat and piecewise hazard identities, and an independent CDS default-accrual calculation. These checks validate numerical implementation behavior rather than live trade completeness or independent model approval.

References consulted on 2026-12-05:

- [Albrecher et al., The Little Heston Trap](https://www.ma.imperial.ac.uk/~ajacquie/IC_Num_Methods/IC_Num_Methods_Docs/Literature/HestonTrap.pdf): stable characteristic-function formulation.
- [QuantLib Heston reference tests](https://codebrowser.dev/quantlib/quantlib/test-suite/hestonmodel.cpp.html): model parameterization and deterministic-limit validation practice.
- [Feng, Linetsky, Morales and Nocedal, complementarity problems in American option pricing](https://users.iems.northwestern.edu/~nocedal/PDFfiles/ameropt.pdf): obstacle/complementarity formulation and projected-SOR methods.
- [OpenGamma Strata CDS pricer conventions](https://strata.opengamma.io/apidocs/com/opengamma/strata/pricer/credit/IsdaCdsProductPricer.html): premium accrual, protection, and risky-annuity distinctions.
- [ISDA CDS Standard Model documentation](https://www.cdsmodel.com/cdsmodel/documentation.html): conventions and interoperability requirements of a market-standard CDS pricer.

All three methods are original C++20 implementations in `quantlab-core.exe`; no external pricing-library source code is embedded in these modules.
