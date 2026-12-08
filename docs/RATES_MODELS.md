# Rates, fixed income, and volatility methods

The original methods in `core/rates_models.hpp` remain supported. Release 0.5
adds dated coupon and multicurve engines in `core/overnight_models.hpp` and
`core/multicurve_models.hpp`, with date/source preparation in Python. Numerical
valuation, bootstrap and quote-refit risk execute C++20. Values are conditional
model valuations; missing trade conventions, market quotes and fixings remain
explicit requirements.
Decimal rates are fractions; one basis point is `0.0001`.

## Dated multicurve rates in 0.5

| Method | Delivered contract |
|---|---|
| `overnight_coupon` | Known/future daily observations, ACT/360 rate/application weights, explicit observation- or interest-period weighting and simple spread outside compounding |
| `multicurve_swap` | Dated fixed/term/overnight legs, separate discount/projection curves, fixing cutoffs, actual payment dates and separate zero-curve sensitivities |
| `multicurve_bootstrap` | Deposit, zero and scheduled OIS/term/basis quotes; discount curve first, then ordered projection groups, with full quote repricing gates |
| `multicurve_quote_risk` | Quote-by-quote and parallel bumps with complete dependent-curve refits; known fixings remain unchanged |

The date builder supplies explicit calendars, accrual/payment schedules, stubs,
lookback, observation shift, lockout and payment-lag anchor choices. Curve time
uses an explicit valuation date; fixing/quote availability uses a separate
knowledge instant. Missing or late required observations reject valuation.
Future plain coupons alone can use exact telescopic forecast compression;
payment lag still discounts at the actual payment date. Additional legal
conventions, cross-currency instruments and XVA are outside this defined USD scope.

Free Eris SOFR model curves/cashflows and official NYFed fixings/index are bound
through the CLI, SDK, authenticated API and **Rates & conventions** dashboard,
with archived source/convention/executable replay. Own typed term-fixing imports
must declare index, tenor, source and availability semantics. Custom REST setup
supports masked credentials for authorized providers. A receipt timestamp does
not establish original historical publication, and a rolled frozen EOD curve is
labelled as such.

Read [full numerical contracts](MULTICURVE_RATES.md),
[setup and workflows](RATES_WORKFLOW.md), [validation](RATES_VALIDATION.md), and
the [multicurve pipeline](../examples/multicurve_pipeline.json). The sections
below describe the narrower original contracts, which do not gain implicit
dated behavior.

## Yield-curve bootstrap: `rates_curve`

Inputs:

- `deposits`: objects with `maturity`, `rate`, and optional `accrual` (defaults to
  maturity for a spot-start deposit).
- `swaps`: objects with `maturity`, `rate`, `payment_times`, and `accruals`.
- Optional `query_times` and `extrapolate=false`.

Quotes are sorted by increasing unique maturity. Deposits impose
`D(T) = 1 / (1 + rate * accrual)`. Each swap imposes
`rate * sum(accrual_i * D(t_i)) + D(T) = 1`. The terminal log-discount factor is
solved by bracketed bisection. Coupon dates between the previous pillar and the
new maturity participate in the solve through log-linear discount interpolation;
they are not silently assigned flat or previously extrapolated discounts.

Outputs include pillar discounts, query discounts, continuous zero rates,
piecewise continuous forward rates, quote repricing residuals, and a convergence
flag. The anchor is `D(0)=1`. Increasing discounts are permitted because negative
interest rates are valid inputs; negative-forward segment count is diagnostic.
Extrapolation is rejected by default. When enabled, the final instantaneous
forward rate is extended rather than extrapolating the final zero rate.

This is a spot-start, single-curve deposit/par-swap bootstrap. It does not
calibrate OIS daily compounding, basis quotes, futures convexity, collateral
conventions or date calendars. An explicit schedule is a requirement, not a
promise that supplied year fractions equal an exchange convention. Use
`multicurve_bootstrap` for the new explicit OIS/projection/basis workflow.

## Bond cashflows and risk: `bond`

Required inputs are equal-length `cashflow_times`/`cashflows`, plus `curve_times`
and `discount_factors`. Cashflow times are years **from settlement**, strictly
increasing; cashflows are nonnegative, including principal as an explicit final
payment. Optional `accrued` uses the same currency/notional units as cashflows.
The dirty price is discounted cashflow PV; clean price subtracts the supplied
accrued amount. No coupon schedule or accrued-interest calculation is inferred.

Yield to maturity solves the supplied clean `market_price` plus accrued, or the
curve dirty price when no market price is supplied. Yield is nominal compounded
at integer `yield_frequency` (default 2). Bracketed inversion respects the domain
`yield > -yield_frequency`. Reported modified/Macaulay duration, convexity and
yield DV01 use this frequency-compounded yield, rather than mixing a curve
sensitivity with an IRR duration.

`curve_dv01` is `(PV(curve - 1bp) - PV(curve + 1bp))/2`: a central sensitivity in
currency per basis point. `key_rate_dv01` applies the same continuous-zero-rate
bump to one curve pillar at a time; interpolation determines exposure between
pillars. `yield_dv01` is the first-order analytic IRR sensitivity. These risk
measures differ by construction. Curve convexity is a central parallel-zero bump
normalized by model dirty price and squared rate change. Credit/default recovery,
embedded options, inflation indexation and settlement conventions are outside
this explicit-cashflow model.

## Fixed/floating swap: `swap`

Provide increasing `payment_times`, explicit `accruals`, `fixed_rate`, discount
curve pillars and optional `notional` (default 1,000,000), `spread`, `payer=true`,
and `start_time=0`. A separate `projection_times`/`projection_discounts` pair
selects two-curve valuation; otherwise the discount curve also projects forwards.

Projected floating coupon amounts per unit notional are
`P(previous)/P(payment)-1 + spread*accrual`, discounted with the discount curve.
The fixed annuity is the sum of discounted accruals. The resulting par rate
includes the specified floating spread. Payer PV means receiving floating and
paying fixed. Receiver PV has the opposite sign. The output includes leg PVs,
annuity, projected simple forwards, par rate and central joint curve PV01.

This supports future payment periods, not already-fixed coupons. Projection
curves are user-supplied pseudo-discount curves; accepting a separate curve is
not equivalent to calibrating a collateral-consistent multi-curve framework.
Historic fixings, payment lag, overnight compounding and counterparty/funding
adjustments are not inferred. Joint curve PV01 is not separate discount/projection
risk attribution. `multicurve_swap` and `multicurve_quote_risk` provide those
separate dated valuation and quote-refit contracts.

## Forward options: `option_models`

`model` selects `black76` or `bachelier`; other inputs are `forward`, `strike`,
`volatility`, `maturity`, `discount_factor=1`, `option='call'|'put'`, and `shift=0`.
The multiplier is an explicitly supplied discount factor; an annuity or contract
notional should be applied separately by the caller as appropriate.

Black76 uses lognormal relative volatility; shifted forward and strike must be
positive. Bachelier uses absolute normal volatility, in forward units per square
root of year, and supports negative forwards/strikes directly. Bachelier rejects
a nonzero shift so a redundant convention cannot be silently ignored.

The methods return analytic forward delta/gamma, vega per unit volatility, and
theta per year **holding the discount factor fixed**. This theta excludes any
discount roll-down. At expiry or zero volatility, exact intrinsic value is
returned and singular limiting Greeks are null. Put-call parity is expressed in
unshifted forward-minus-strike units. No smile dynamics, Bermudan exercise or
market calibration is inferred.

## SABR smile: `sabr`

Inputs are `forward`, increasing `strikes`, `maturity`, `alpha`, `beta`, `rho`,
`nu`, optional `shift` and `discount_factor`. The implementation uses the Hagan
2002 shifted-lognormal asymptotic implied-volatility approximation with stable
near-ATM and small-z limits. Parameters require positive alpha/shifted values,
beta in `[0,1]`, rho strictly between -1 and 1, and nonnegative nu/maturity.

Outputs are Black implied volatilities, ATM volatility, corresponding call prices,
and finite-grid vertical-spread/butterfly diagnostics. A large
`nu*sqrt(maturity)` sets an approximation-validity warning. Invalid or nonpositive
implied volatility is rejected. Finite-grid checks cannot certify absence of
continuous-strike or calendar arbitrage. The model is an approximation at one
expiry, not an arbitrage-free surface or calibration engine. Extreme strikes,
large vol-of-vol and long maturities require stronger models and validation.

## Validation evidence

The original nine focused tests cover these legacy C++ implementations:

- Reconstruct a flat curve from independently calculated deposit and par-swap
  quotes, including coupon dates lying between calibrated pillars.
- Permit negative rates and check the explicit extrapolation boundary.
- Check zero-coupon yield, duration and convexity against closed-form identities.
- Recover coupon-bond yield from an independently computed clean market price;
  compare duration against finite differences and key-rate sums against parallel
  curve risk.
- Check zero PV at par, payer/receiver antisymmetry and a separate projection
  curve against an independent coupon PV calculation.
- Check Black76 and Bachelier price identities and finite-difference Greeks,
  including negative-rate normal pricing.
- Check SABR's constant-lognormal limit, its analytical ATM limit, near-ATM
  continuity and invalid parameter rejection.

These establish targeted numerical behavior, not independently approved trade
valuations or production market conventions. Heston pricing and calibration are
implemented separately; see [advanced pricing](ADVANCED_PRICING.md) and
[calibration](CALIBRATION.md).

The 0.5 dated-rates extension adds 3,051 independent QuantLib/reference checks,
including 50-year OIS, realized fixings, both shifted weighting variants,
OIS/term/basis bootstraps and complete quote-refit sensitivities. Term/basis
reference inputs are synthetic. The actual free SOFR run checks 24 instruments,
510 cashflows, all 25 calibration/risk inputs and official index rounding, with
2,110 public-data checks and 35 exact replays. Release totals are 555 tests and
46,212 independent checks; details and scope are in
[RATES_VALIDATION.md](RATES_VALIDATION.md).

## References consulted

The implementation is original code. The following public model references were
checked on 2026-12-05 for conventions and analytical definitions:

- [OpenGamma Strata Black formula reference](https://strata.opengamma.io/apidocs/com/opengamma/strata/pricer/impl/option/BlackFormulaRepository.html): forward-price and numeraire separation.
- [OpenGamma Strata normal formula reference](https://strata.opengamma.io/apidocs/com/opengamma/strata/pricer/impl/option/NormalFormulaRepository.html): normal forward option pricing and Greek conventions.
- [QuantLib cashflow analytics declarations](https://github.com/lballabio/QuantLib/blob/master/ql/cashflows/cashflows.hpp): nominal-yield duration and convexity definitions.
- [Hagan, Kumar, Lesniewski and Woodward, Managing Smile Risk](https://www.researchgate.net/publication/235622441_Managing_Smile_Risk), 2002: SABR asymptotic model family.
- [SABR formula and derivation reference](https://repository.tudelft.nl/file/File_1457ec8a-aa0a-4fc5-ab39-f9f1f4500041): Hagan's lognormal approximation and normal/lognormal distinction.

The user-supplied Hull and Shreve books remain supplementary local references.
