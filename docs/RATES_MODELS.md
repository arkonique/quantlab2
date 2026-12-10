# Rates, Fixed Income, and Volatility Methods

QuantLab2's fixed-income and rates analytics execute in the native C++20 compute engine (`quantlab-core.exe`), spanning the legacy explicit-time contracts in `core/rates_models.hpp` alongside the dated overnight, multi-curve, and published-curve engines in `core/overnight_models.hpp` and `core/multicurve_models.hpp`. Schedule construction, holiday calendars, and market-data lineage live in Python, while numerical valuation, bootstrapping, curve rolling, and quote-refit risk run in C++20. All outputs are conditional model valuations whose required trade conventions, quotes, and fixings remain explicit inputs. Rates and spreads are expressed as annualized decimal fractions (one basis point equals `0.0001`).

## Dated Multi-Curve and Published-Curve Methods

| Method | Delivered contract |
|---|---|
| `overnight_coupon` | Realized and projected daily overnight observations, currency-specific rate/application weights (ACT/360 or ACT/365F), explicit observation- or interest-period scaling, and simple spreads outside compounding |
| `multicurve_swap` | Dated fixed, term-floating, and overnight legs, separate discount and projection curves, fixing cutoffs, actual payment dates, and separate continuous zero-curve sensitivities |
| `multicurve_bootstrap` | Ordered deposit, zero, and scheduled OIS/term/basis calibration—solving the discount curve first, then ordered projection groups with full quote repricing gates |
| `multicurve_quote_risk` | Per-quote and parallel quote bumps with complete dependent-curve refits while keeping realized fixings frozen |
| `published_rates_curve` | Full-resolution C++20 loading, zero-to-discount conversion, log-linear interpolation, and frozen-date rolling for published clearing or vendor curves |

The dated schedule builder handles explicit business calendars across all eight supported single-currency profiles (USD, CAD, EUR, GBP, JPY, CHF, AUD, and NZD), adjusted accrual boundaries, stubs, lookbacks, observation shifts, lockouts, and payment-lag anchors. Curve time is anchored to a declared model valuation date while fixing and quote availability are enforced against a separate UTC knowledge cutoff, rejecting any missing or late required observation. Only strictly future plain overnight coupons may use exact telescopic compression, and payment lags always discount at the actual payment date. Cross-currency swaps, XVA, and universal ISDA legal certification remain outside single-currency rates scope.

Public curves and official fixings—including Eris USD SOFR bundles, Eurex and Bank of England grids, the personal-use Atlantis CAD model curve, and central-bank overnight series—can be bound through the **Rates** workspace, visual **Research** canvas, CLI, Python SDK, and authenticated HTTP API, with full archived replay of source bytes, convention metadata, and engine inputs. Typed custom fixing imports must declare index, tenor, source identity, and availability semantics, and authorized REST feeds use masked credentials in **Setup**. Receipt timestamps never assert original historical publication times, and rolled frozen EOD curves remain explicitly labelled.

For full schemas and operational details, see [MULTICURVE_RATES.md](MULTICURVE_RATES.md), [CURRENCY_RATES.md](CURRENCY_RATES.md), [PUBLISHED_CURVES.md](PUBLISHED_CURVES.md), [RATES_WORKFLOW.md](RATES_WORKFLOW.md), [RATES_VALIDATION.md](RATES_VALIDATION.md), and the [multicurve pipeline example](../examples/multicurve_pipeline.json). The sections below describe the narrower legacy explicit-time contracts in `core/rates_models.hpp`, which retain their exact original schemas without gaining implicit dated behavior.

## Yield-Curve Bootstrap (`rates_curve`)

`rates_curve` performs a spot-start, single-curve deposit and par-swap bootstrap using explicit year fractions:

- `deposits`: objects containing `maturity`, `rate`, and optional `accrual` (defaulting to `maturity` for a spot-start deposit).
- `swaps`: objects containing `maturity`, `rate`, `payment_times`, and `accruals`.
- Optional `query_times` and `extrapolate=false`.

Quotes are ordered by strictly increasing unique maturity. Deposits enforce `D(T) = 1 / (1 + rate * accrual)`, and each par swap solves `rate * sum(accrual_i * D(t_i)) + D(T) = 1` via bracketed bisection on the terminal log-discount factor. Intermediate coupon dates lying between the previous pillar and the new maturity participate in the root solve through log-linear discount interpolation rather than using flat or extrapolated values.

Outputs return pillar discounts, query discounts, continuous zero rates, piecewise continuous forward rates, quote repricing residuals, and a convergence flag anchored at `D(0)=1`. Because negative rates are valid inputs, increasing discount factors are allowed and a negative-forward segment count is reported diagnostically. Extrapolation is rejected by default; enabling it extends the terminal instantaneous forward rate rather than flattening the terminal zero rate.

This contract does not model daily OIS compounding, basis curves, futures convexity, collateral conventions, or holiday calendars—and supplied year fractions are treated strictly as caller inputs rather than certified exchange conventions. For dated OIS, multi-curve projection, and basis calibration, use `multicurve_bootstrap`.

## Bond Cashflows and Risk (`bond`)

`bond` takes equal-length `cashflow_times` and `cashflows` arrays together with `curve_times` and `discount_factors`. Cashflow times must strictly increase in years **from settlement**, and cashflows must be nonnegative (with principal included explicitly as the final payment). An optional `accrued` amount uses the same currency and notional units as the cashflows: dirty price is the curve-discounted PV, and clean price subtracts `accrued`. Neither coupon schedules nor accrued interest are inferred.

Yield to maturity solves against `market_price + accrued` when `market_price` is supplied, or against the model dirty price otherwise, using nominal compounding at integer `yield_frequency` (default `2`) with bracketed inversion over `yield > -yield_frequency`. Modified duration, Macaulay duration, convexity, and `yield_dv01` are computed consistently from that nominal yield rather than mixing curve sensitivities with IRR duration.

Curve risk metrics are reported separately: `curve_dv01` measures `(PV(curve - 1bp) - PV(curve + 1bp)) / 2` in currency per basis point; `key_rate_dv01` applies the same continuous-zero bump to one curve pillar at a time (interpolating exposure between pillars); `yield_dv01` is the analytic first-order IRR sensitivity; and curve convexity normalizes the central parallel-zero second difference by model dirty price and squared rate shift. Credit recovery, embedded options, inflation indexation, and settlement conventions are outside this explicit-cashflow contract.

## Fixed/Floating Swap (`swap`)

`swap` requires strictly increasing `payment_times`, explicit `accruals`, `fixed_rate`, and discount curve pillars, plus optional `notional` (default `1,000,000`), `spread`, `payer=true`, and `start_time=0`. Supplying `projection_times` and `projection_discounts` enables two-curve valuation; omitting them reuses the discount curve for forward projection.

Each floating coupon per unit notional is projected as `P(previous)/P(payment) - 1 + spread * accrual` and discounted off the discount curve. The fixed annuity equals the sum of discounted accruals, and the reported par rate incorporates the supplied floating spread. Payer PV corresponds to receiving floating and paying fixed (receiver PV reverses the sign). Outputs include leg PVs, annuity, simple projected forwards, par rate, and central joint curve PV01.

Because `swap` covers strictly future payment periods with user-supplied pseudo-discount curves, it does not handle historical fixings, payment lags, daily overnight compounding, counterparty/funding adjustments, or separate discount/projection attribution. Use `multicurve_swap` and `multicurve_quote_risk` for dated fixing-aware valuation and quote-refit sensitivities.

## Forward Options (`option_models`)

`option_models` selects either `black76` or `bachelier`, accepting `forward`, `strike`, `volatility`, `maturity`, `discount_factor=1`, `option='call'|'put'`, and `shift=0`. The discount factor acts as an explicit numeraire multiplier; callers apply swap annuities or contract notionals externally.

Black76 expects relative lognormal volatility and requires strictly positive shifted forward and strike values. Bachelier expects absolute normal volatility (in forward units per square root of year), handles negative forwards and strikes natively, and rejects a nonzero `shift` so redundant inputs cannot be silently ignored.

Analytic forward delta, gamma, vega (per unit volatility), and theta (per year, **holding `discount_factor` fixed**, thus excluding discount roll-down) are returned. At zero maturity or zero volatility, exact intrinsic value is returned and singular Greeks are `null`. Put-call parity holds in unshifted `forward - strike` units. Smile dynamics, Bermudan exercise, and surface calibration are outside this single-option contract.

## SABR Smile (`sabr`)

`sabr` accepts `forward`, strictly increasing `strikes`, `maturity`, `alpha`, `beta`, `rho`, `nu`, and optional `shift` and `discount_factor`. It implements the Hagan (2002) shifted-lognormal asymptotic implied-volatility approximation with numerically stabilized near-ATM and small-`z` limits, enforcing positive `alpha` and shifted values, `beta` in `[0, 1]`, `rho` strictly in `(-1, 1)`, and nonnegative `nu` and `maturity`.

Outputs return Black implied volatilities, ATM volatility, corresponding call prices, and finite-grid vertical-spread and butterfly diagnostics. Large `nu * sqrt(maturity)` triggers an approximation-validity warning, and invalid or nonpositive implied volatilities are rejected. Finite-grid diagnostics do not certify continuous-strike or calendar arbitrage-freedom: `sabr` is a single-expiry asymptotic approximation rather than a global arbitrage-free surface or calibration solver, and extreme strikes, high vol-of-vol, or long maturities require stronger models.

## Validation Evidence

Nine targeted unit suites validate the legacy `core/rates_models.hpp` implementations directly:

- Exact flat-curve recovery from independently computed deposit and par-swap quotes, including intermediate coupon dates between calibrated pillars.
- Negative-rate curve bootstrapping and strict extrapolation boundary enforcement.
- Closed-form identity checks for zero-coupon bond yield, duration, and convexity.
- Coupon-bond yield recovery from independent clean prices, finite-difference duration parity, and key-rate DV01 summation against parallel curve DV01.
- Swap zero-PV at par, payer/receiver antisymmetry, and independent two-curve projection PV checks.
- Black76 and Bachelier pricing identities and finite-difference Greeks, including negative-rate normal options.
- SABR constant-lognormal and analytical ATM limits, near-ATM continuity, and invalid-parameter rejection.

These tests verify numerical contracts rather than approved production valuations. Heston pricing and calibration are documented separately in [ADVANCED_PRICING.md](ADVANCED_PRICING.md) and [CALIBRATION.md](CALIBRATION.md).

As historical validation milestones, the original v0.5 dated-rates delivery added 3,051 independent QuantLib and reference checks (covering 50-year OIS, realized fixings, both observation-shift weighting variants, synthetic OIS/term/basis bootstraps, and full quote-refit risk) alongside a live USD SOFR acceptance run covering 24 Eris instruments, 510 cashflows, 25 calibration/risk inputs, 2,110 public-data checks, and 35 exact replays (within that v0.5 release's 555 tests and 46,212 independent checks; see [RATES_VALIDATION.md](RATES_VALIDATION.md)). Subsequent multi-currency and published-curve validation suites are recorded in [CURRENCY_VALIDATION.md](CURRENCY_VALIDATION.md) and [CURVE_VALIDATION.md](CURVE_VALIDATION.md).

## References Consulted

All implementations are original C++20 code. The following public references were checked on 2026-12-05 for analytical definitions and market conventions:

- [OpenGamma Strata Black formula reference](https://strata.opengamma.io/apidocs/com/opengamma/strata/pricer/impl/option/BlackFormulaRepository.html) — forward-price and numeraire separation.
- [OpenGamma Strata normal formula reference](https://strata.opengamma.io/apidocs/com/opengamma/strata/pricer/impl/option/NormalFormulaRepository.html) — normal forward option pricing and Greek conventions.
- [QuantLib cashflow analytics declarations](https://github.com/lballabio/QuantLib/blob/master/ql/cashflows/cashflows.hpp) — nominal-yield duration and convexity definitions.
- [Hagan, Kumar, Lesniewski, and Woodward, Managing Smile Risk](https://www.researchgate.net/publication/235622441_Managing_Smile_Risk) (2002) — SABR asymptotic model family.
- [SABR formula and derivation reference](https://repository.tudelft.nl/file/File_1457ec8a-aa0a-4fc5-ab39-f9f1f4500041) — Hagan's lognormal approximation and normal/lognormal distinctions.

Local copies of Hull and Shreve remain supplementary desk references.
