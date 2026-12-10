# Fixing-Aware OIS, Term, and Basis Curves

The native C++20 engine (`quantlab-core.exe`) implements four scheduled single-currency rate methods—`overnight_coupon`, `multicurve_swap`, `multicurve_bootstrap`, and `multicurve_quote_risk`—registered in `data/methods/multicurve.json`. Together they cover realized historical overnight and term fixings, forward projection, lookback/observation-shift/lockout mappings, actual payment lags, OIS discount calibration, ordered term and basis projection calibration, and full quote-bump refits.

These contracts define the numerical core for QuantLab2's supported single-currency dated workflows (USD, CAD, EUR, GBP, JPY, CHF, AUD, and NZD), not a universal ISDA rules engine. Calendars, holiday coverage, contractual terms, publication/revision eligibility, and source identity are validated by the Python dated-schedule and data adapters; the C++20 core never infers legal or market conventions from an instrument label.

## Time Axes, Rates, and Curve Objects

Curve, accrual, and payment times are measured in years from the declared **model valuation date** (normally ACT/365 Fixed in the dated adapter). Coupon and rate accrual fractions are supplied separately so that, for example, SOFR ACT/360 weights are never silently replaced by curve-time differences. Quote `available_time` and fixing `fixing_available_time` are measured relative to the declared **knowledge cutoff** and must be nonpositive; setting a historical model valuation date never turns data fetched later into contemporaneous historical knowledge.

All rates and spreads are expressed as annualized decimal fractions (one basis point equals `0.0001`), and cashflows, notionals, and present values share the trade's currency units. Known historical fixings remain frozen under every curve and quote sensitivity calculation.

Curve objects follow a minimal explicit schema:

```json
{"times":[0.1,0.5,1.0],"discount_factors":[0.996,0.98,0.96],"extrapolate":false}
```

Pillar `times` must strictly increase above zero, whereas positive `discount_factors` need not decrease monotonically because negative rates and forwards are permitted. Both discount and projection pseudo-discount curves interpolate log-linearly in discount factors anchored at `P(0)=1`. Extrapolation is disabled by default; when explicitly enabled, the terminal instantaneous forward rate is extended flat. Curves accept at most 500 pillars and a 200-year numerical query horizon.

## Explicit Overnight Coupon (`overnight_coupon`)

`overnight_coupon` takes a `coupon` object, an optional `projection_curve`, and optional `notional=1000000`, `gearing=1`, and `spread=0`. A fully realized coupon needs no projection curve, whereas any coupon containing an unknown future observation requires one.

Base coupon fields are `start_time`, `end_time`, `payment_time`, a positive `accrual`, and an optional `id`, with `payment_time` required to be on or after `end_time`. Each explicit observation entry specifies its value interval, rate observation interval, accrual weights, and fixing requirement:

```json
{
  "value_start_time":0.1,
  "value_end_time":0.1082191780821918,
  "observation_start_time":0.1,
  "observation_end_time":0.1109589041095890,
  "rate_accrual":0.0111111111111111,
  "applied_accrual":0.0083333333333333,
  "fixing_required":false
}
```

Value intervals must partition the coupon contiguously. Observation intervals span the underlying rate's full value period and may therefore extend past a clipped non-business accrual end. Separating `rate_accrual` (the rate-period day-count fraction) from `applied_accrual` (the compounding weight) supports weekend and holiday weights, lookbacks without observation shift, partial boundaries, and lockouts.

Observations may also supply `fixing` together with a required `fixing_available_time`. Resolution follows four strict rules:

1. An explicitly supplied fixing is accepted only when its availability time is at or before the knowledge cutoff.
2. If `fixing_required=true` and no eligible fixing is present, valuation fails.
3. Missing historical observations (`observation_start_time < 0` on the model-time axis) can never be projected, even if a caller erroneously marks `fixing_required=false`.
4. Only unknown future observations are projected from the supplied projection curve.

The engine never performs last-known-rate fill, infers publication timestamps, substitutes a later revised historical series automatically, or extrapolates backward from a forward curve. Same-day publication policy and revision eligibility remain the responsibility of the dated adapter.

For each unknown future observation, compounding follows:

```text
rate_i = [P(observation_start_i)/P(observation_end_i)-1] / rate_accrual_i
factor = product_i [1 + rate_i * applied_accrual_i]
```

Negative rates are supported provided every step factor remains strictly positive, and compounding uses `log1p`/`expm1` for numerical stability. Repeating an observation interval models an explicit lockout rate; applying a Friday rate with a multi-calendar-day `applied_accrual` applies a single weighted step rather than compounding the rate across individual calendar days.

### Observation-Shift Amount Conventions

Writing `alpha = coupon.accrual` and `A = sum(applied_accrual_i)`, the `observation_shift_weighting` field selects how the compounded factor maps to the coupon amount before notional scaling:

| Value | Amount before notional |
|---|---|
| `observation_period` | `gearing*(factor-1) + spread*alpha` |
| `interest_period` | `gearing*(factor-1)*alpha/A + spread*alpha` |

The `interest_period` convention annualizes the compounded return over the shifted observation weighting sum `A` and applies that effective rate over the contractual interest accrual `alpha`. Whenever `A` differs from `alpha`, `observation_shift_weighting` must be specified explicitly; when they coincide, both conventions yield the same result and `observation_period` is the default. Spreads are applied as simple additive terms outside compounding in both conventions, with no inferred spread compounding, rounding rule, negative-rate floor, or contractual fallback.

This distinction is numerically material whenever an observation shift changes the day count. QuantLib's observation-shift coupon pricer annualizes over the shifted observation accrual before scaling by the coupon accrual—matching `interest_period` here—so a raw shifted compounding product is not universally interchangeable with a QuantLib coupon amount. See QuantLib's [overnight coupon pricer implementation](https://github.com/lballabio/QuantLib/blob/master/ql/cashflows/overnightindexedcouponpricer.cpp) for reference.

### Exact Future Telescopic Compression

Strictly future plain overnight coupons (`start_time >= 0`) may omit `observations` and specify `forecast_mode="telescopic_future"`, provided the dated adapter has verified that no realized fixing, lookback, observation shift, lockout, or boundary clipping breaks the telescopic identity:

```text
factor = P(start_time)/P(end_time)
```

This is an exact algebraic compression of compatible daily projected factors rather than an approximation, keeping long-dated OIS curve calibration practical without enumerating tens of thousands of daily rows per instrument. Mixed realized coupons and any altered observation mappings always retain explicit daily observations, and payment lags continue to discount each cashflow at its actual `payment_time`.

Outputs include coupon amount, effective annualized rate, compound factor and return, weighting sum, rescaling factor, known and projected counts, forecast mode, and resolved observation details. On a telescopic coupon, the projected count reports one aggregate factor rather than claiming a daily observation count.

## Fixing-Aware Multi-Curve Swaps (`multicurve_swap`)

`multicurve_swap` accepts `discount_curve`, `projection_curves`, `notional`, `legs`, optional `include_todays_cashflows=false`, `include_observations=false`, and an optional `risk_bump`:

```json
{
  "discount_curve":{"times":[1,2],"discount_factors":[0.96,0.92]},
  "projection_curves":{"USD-SOFR":"discount"},
  "notional":1000000,
  "legs":[
    {"kind":"fixed","direction":"pay","rate":0.04,
     "coupons":[{"start_time":0.1,"end_time":1.1,"payment_time":1.11,"accrual":1}]},
    {"kind":"overnight","direction":"receive","index":"USD-SOFR",
     "coupons":[{"start_time":0.1,"end_time":1.1,"payment_time":1.11,"accrual":1,
       "forecast_mode":"telescopic_future"}]}
  ]
}
```

Entries in `projection_curves` are either explicit curve objects or the literal string `"discount"` to alias the supplied discount curve; unrecognized index names fail with no implicit fallback. An instrument may contain 2 to 10 signed paying/receiving legs, each with 1 to 1,000 nonoverlapping chronological coupons, a constant positive notional, and up to 100,000 explicit overnight observations in total:

- **`fixed` legs** carry an explicit `rate` and standard base coupon fields.
- **`overnight` legs** declare an explicit `index`, optional `gearing` and `spread`, and the overnight coupon schema described above.
- **`term` legs** declare an explicit `index`, optional `gearing` and `spread`, and coupons specifying `rate_start_time`, `rate_end_time`, `rate_accrual`, `fixing_time`, `fixing_required`, and optional known fixing and availability fields. Separating the index's full rate period from the coupon's accrual period handles stub periods cleanly, and unknown past fixings fail closed.

Every cashflow is discounted at its `payment_time`. Cashflows with negative payment times are excluded, and payments at `t = 0` are excluded unless `include_todays_cashflows=true`. Settled excluded coupons do not demand missing historical rates simply to value remaining cashflows, whereas active partially realized coupons do. Reported PV is the signed present value of all remaining cashflows rather than a clean price with an inferred accrued-interest offset.

Results report total PV, per-leg PVs, coupon amounts, discount factors, fixing states, and each leg's par rate or spread holding all other terms constant. Supplying `risk_bump` computes **separate** discount and projection continuous zero-curve sensitivities `(PV(down) - PV(up)) / 2`, holding every other supplied curve fixed—distinct from full recalibrated market-quote sensitivities.

## OIS Discount and Ordered Projection/Basis Calibration (`multicurve_bootstrap`)

`multicurve_bootstrap` solves an ordered multi-curve system using the following contract:

```text
discount_quotes: [quote, ...]
discount_projection_indices: [explicit SOFR alias, ...]
projection_groups: [{index: name, quotes:[quote,...]}, ...]
repricing_tolerance: 1e-9
max_iterations: 200
extrapolate: false
```

The discount curve calibrates first, and any indices listed in `discount_projection_indices` alias that discount curve directly. Each subsequent projection group can reference the discount curve, the curve currently being solved, and any earlier fitted projection groups. Basis swaps therefore calibrate a new index cleanly against previously calibrated curves without guessing circular multi-curve dependencies.

Each quote carries a unique group-local `id`, strictly positive `pillar_time`, decimal `quote`, and nonpositive `available_time`. Pillars are sorted and must be distinct within each curve group. Three quote kinds are supported:

| `kind` | Additional fields and pricing equation |
|---|---|
| `zero` | `end_time=pillar_time`; quote is the continuous zero rate `-log(P(T))/T`. Provider-DF-implied anchors must be labelled as derived rather than presented as observed deposits. |
| `deposit` | `start_time`, `end_time=pillar_time`, `accrual`; quote satisfies `(P(start)/P(end) - 1) / accrual`. |
| `swap` | Full signed `instrument` contract plus `quote_leg`. Replacing `rate` on a fixed quoted leg or the simple outside `spread` on a term/overnight quoted leg, the model par quote drives total instrument PV to zero—covering OIS, fixed-term swaps, and inter-index basis swaps without hard-coded payment schedules. |

An OIS quote's calibration pillar may be its final payment date even when that follows the final accrual end, with the full projection and discount equations participating in the solve rather than applying a `1 - D(T)` shortcut that fails under payment lags, separate projection curves, or non-trivial observation weights.

Each log-discount pillar is solved on the positive-DF branch via bracketed scalar root-finding within the log-DF bracket `[-30, 30]`. Unbracketable quotes, missing curve dependencies, missing fixings, and quotes that fail to identify their pillar are rejected. Once all groups finish, the engine **reprices every original quote against the complete multi-curve framework** so downstream solves cannot mask earlier residuals. Both `accepted` and `converged` require every scalar solve to succeed and the maximum final decimal-rate residual to stay at or below `repricing_tolerance` (`1e-12` to `1e-5`); exhausting iterations never yields an accepted fit.

Hard limits are 200 quotes per group, 16 projection groups, and 500 quotes in total. This is an exact ordered bootstrap with one distinct quote per pillar—not a regularized least-squares fitter for noisy overdetermined quotes—and implies neither smooth instantaneous forwards nor coverage of counterparty, collateral, funding, or cross-currency effects.

## Full-Refit Market Quote PV01 (`multicurve_quote_risk`)

`multicurve_quote_risk` accepts a `calibration` contract, a target `instrument`, and `bump=0.0001` (supporting up to 100 total calibration quotes per request). After verifying that the base calibration is accepted, the engine bumps each quote individually to `quote - bump` and `quote + bump`, rebuilds the entire multi-curve framework in every scenario, and enforces the full repricing gate on each bumped calibration.

Bumping a discount quote rebuilds the discount curve and every projection group; bumping a projection quote rebuilds downstream basis-dependent groups as well, preventing stale curve dependencies. Supplied historical fixings remain fixed throughout, and bumps on derived continuous-zero anchors are reported explicitly as continuous-rate scenarios rather than synthetic deposit shocks.

Each risk bucket reports the curve and quote identity, pillar, base quote, base/up/down PVs, signed changes, central `pv01_central = (PV(down) - PV(up)) / 2`, and both scenario repricing errors. The output also compares the sum of bucket PV01s against a simultaneous parallel-quote refit sensitivity (which agree up to curvature and finite-difference accuracy rather than by forced identity). Every bumped scenario must succeed; partial failure rejects the entire risk run.

## Reference Basis and Validation Scope

Overnight compounding and calendar-day weighting follow the [New York Fed's reference-rate methodology](https://www.newyorkfed.org/markets/reference-rates/additional-information-about-reference-rates). Observation dates remain separate from publication and revision availability, and dated adapters enforce benchmark-specific calendars (for example, `US_SOFR` rather than `US_FEDERAL` employee holidays).

Direct native mathematical tests can be executed with:

```powershell
python -m unittest discover -s tests -p test_multicurve_native.py -v
```

These tests verify weekend weighting, lookback/shift/lockout mappings, both observation-shift scaling conventions, partial non-business coupon ends, exact telescopic compression, negative rates, missing/late fixing rejection, known term fixings and payment lags, time-zero cashflow inclusion policy, exact discount/3M/6M basis recovery from independently constructed flat-curve quotes, and full quote-refit identifiability controls. Separate QuantLib suites compare coupon conventions and full multi-curve calibration/refit risk on explicitly synthetic fixtures; live public market checks are tracked separately and never fabricate unobserved basis quotes or historical fixings.
