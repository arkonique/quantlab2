# Fixing-aware OIS, term and basis curves

The C++ methods `overnight_coupon`, `multicurve_swap`, `multicurve_bootstrap` and `multicurve_quote_risk` implement an explicit scheduled single-currency framework. It supports available historical overnight/term fixings, future projection, lookback/observation-shift/lockout mappings, actual payment lags, OIS discount calibration, ordered term/basis projection calibration, and quote-bump refits. Contracts are registered in `data/methods/multicurve.json`.

These are defined numerical contracts for the supported dated USD workflows, not a universal ISDA implementation. Dates, holiday coverage, legal terms, publication/revision knowledge and source identity are validated by the dated/data adapters. The C++ core does not infer them from an instrument label.

## Two time axes and rates

Curve, accrual and payment times are years from the declared **model valuation date**, normally ACT/365 Fixed in the dated adapter. Accrual fractions are separately supplied; SOFR ACT/360 weights must not be replaced by curve-time differences. Quote `available_time` and fixing `fixing_available_time` are offsets from the declared **knowledge cutoff** and must be nonpositive. A separately declared historical model date does not turn data retrieved later into original historical knowledge.

All rates/spreads are annualized decimal fractions. One basis point is `0.0001`. Cashflows, notional and PV use the same currency units. Known fixings remain unchanged under all curve/quote sensitivities.

A curve object is:

```json
{"times":[0.1,0.5,1.0],"discount_factors":[0.996,0.98,0.96],"extrapolate":false}
```

Times strictly increase above zero; positive discount factors need not decrease because negative rates/forwards are permitted. Discount and projection pseudo-discount curves use log-linear discounts with `P(0)=1`. Extrapolation is off by default. If explicitly enabled, the terminal instantaneous forward is extended. There are at most 500 pillars and a 200-year numerical query horizon.

## Explicit overnight coupon

`overnight_coupon` takes `coupon`, optional `projection_curve`, and optional `notional=1000000`, `gearing=1`, `spread=0`. A completely realized coupon does not require a projection curve. An unknown future rate does.

Base coupon fields are `start_time`, `end_time`, `payment_time`, positive `accrual`, and optional `id`. Payment cannot precede the accrual end. Explicit observations have:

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

Value intervals must cover the coupon contiguously. Observation intervals identify the full rate's value period; they can extend beyond a clipped nonbusiness accrual end. `rate_accrual` is the rate-period day-count fraction, while `applied_accrual` is the compounding weight. These need not be equal. This is necessary for weekend/holiday weights, lookback without observation shift, partial boundaries and lockouts.

An observation can also contain `fixing` and required `fixing_available_time`. Its state is resolved as follows:

1. An explicitly supplied fixing is used only if its availability is at or before the knowledge cutoff.
2. If `fixing_required=true` and no eligible fixing is supplied, valuation fails.
3. A missing historical observation (`observation_start_time<0` on the model-time axis) cannot be forecast, even if the caller incorrectly marks it not required.
4. Only unknown future observations can be projected from the specified curve.

There is no last-known-rate fill, silently inferred publication timestamp, automatic use of today's revised historical series, or backward extrapolation from a current forward curve. The dated adapter remains responsible for the correct same-day publication policy and eligible revision.

For an unknown future observation:

```text
rate_i = [P(observation_start_i)/P(observation_end_i)-1] / rate_accrual_i
factor = product_i [1 + rate_i * applied_accrual_i]
```

Every factor must be positive; negative rates are supported within that condition. Compounding uses `log1p`/`expm1` for numerical stability. Repeating an observation interval represents an explicitly scheduled lockout rate; applying one Friday rate over a multi-calendar-day weight does not compound that rate independently for every calendar day.

### Two explicit observation-shift amount conventions

Let `alpha=coupon.accrual` and `A=sum(applied_accrual_i)`. The coupon field `observation_shift_weighting` selects:

| Value | Amount before notional |
|---|---|
| `observation_period` | `gearing*(factor-1) + spread*alpha` |
| `interest_period` | `gearing*(factor-1)*alpha/A + spread*alpha` |

The second convention annualizes over the observed weighting period and applies that rate over the actual interest period. When `A` differs from `alpha`, this choice is mandatory; the method does not silently equate them. When they agree, the two amount conventions agree and `observation_period` is the default. Spreads are simple outside compounding in both cases; no spread compounding, rounding rule, negative-rate floor or contractual fallback is inferred.

The numerical distinction matters when observation shift changes the number of days. QuantLib's observation-shift coupon can annualize over shifted observation accrual before multiplying by the actual coupon accrual, corresponding to `interest_period` in this contract. A raw shifted product is therefore not universally interchangeable with a QuantLib coupon amount. See the [overnight coupon pricer implementation](https://github.com/lballabio/QuantLib/blob/master/ql/cashflows/overnightindexedcouponpricer.cpp) for that reference convention.

### Exact future telescopic representation

A future plain coupon may instead specify `forecast_mode="telescopic_future"` and omit `observations`. Its start must be nonnegative. The dated adapter must establish that it has no known historical component, lookback, shift, lockout or other observation mapping that invalidates the identity:

```text
factor = P(start_time)/P(end_time)
```

This is an exact compression of compatible future daily projected factors, not a rate approximation. It makes long dated OIS curves practical without repeating tens of thousands of daily rows in every instrument. Mixed realized coupons and all altered observation mappings retain explicit observations. Payment lag still discounts the final coupon at its actual payment date; compounding telescoping never licenses replacing that date with the accrual end.

The output reports amount, effective annualized rate, compound factor/return, weighting sum, rescaling factor, known/projected counts, forecast mode and resolved observation details. For a telescopic coupon the projected count is one aggregate factor, not a claimed count of observed daily rates.

## Fixing-aware multi-curve swaps

`multicurve_swap` accepts `discount_curve`, `projection_curves`, `notional`, `legs`, `include_todays_cashflows=false`, `include_observations=false`, and optional `risk_bump`.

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

Projection map values are explicit curve objects or the literal string `discount` to alias the supplied discount curve. There is no implicit fallback for an unrecognized index. Instruments have 2–10 signed paying/receiving legs, each with 1–1,000 nonoverlapping chronological coupons, and a constant positive notional. Up to 100,000 explicit overnight observations are allowed per instrument.

- A `fixed` leg has explicit `rate` and base coupon fields.
- An `overnight` leg has explicit `index`, optional `gearing`/`spread`, and the coupon contract above.
- A `term` leg has explicit `index`, optional `gearing`/`spread`, and coupons with `rate_start_time`, `rate_end_time`, `rate_accrual`, `fixing_time`, explicit `fixing_required`, and optional known fixing/availability. This separates the index's full rate period from a stub's interest period. Unknown past fixings fail closed.

Each amount is discounted at `payment_time`. Negative payment times are excluded; payments exactly at zero are excluded unless `include_todays_cashflows=true`. A settled excluded coupon does not require missing historical rates merely to value later payments. Active realized/future mixtures do. PV is the signed remaining full-cashflow value, not a clean price with an inferred accrued-interest subtraction.

Results include total PV, leg PVs, coupon amounts, discount factors, fixing states and each leg's par rate/spread holding other terms fixed. `risk_bump` optionally reports **separate** discount/projection zero-curve sensitivities `(PV(down)-PV(up))/2` for the stated continuous-rate bump. These partial sensitivities hold other supplied curves fixed; they differ from recalibrated market-quote risk.

## OIS discount and ordered projection/basis calibration

`multicurve_bootstrap` accepts:

```text
discount_quotes: [quote, ...]
discount_projection_indices: [explicit SOFR alias, ...]
projection_groups: [{index: name, quotes:[quote,...]}, ...]
repricing_tolerance: 1e-9
max_iterations: 200
extrapolate: false
```

The discount curve calibrates first. Explicit aliases project that same curve for the overnight index. Each ordered projection group can use the discount curve, its own new curve and earlier fitted projection groups. Basis instruments therefore calibrate a new index against already calibrated indices. Mutually circular unknown curve groups are not silently guessed.

Every quote has a unique group-local `id`, positive `pillar_time`, decimal `quote`, and nonpositive `available_time`. Pillars are sorted and must be distinct within a curve. Supported quote forms are:

| `kind` | Additional fields and equation |
|---|---|
| `zero` | `end_time=pillar_time`; quote is the continuous zero rate `-log(P(T))/T`. A provider-DF-implied anchor must be labeled as derived from that DF rather than called an observed deposit. |
| `deposit` | `start_time`, `end_time=pillar_time`, `accrual`; quote is `(P(start)/P(end)-1)/accrual`. |
| `swap` | `instrument` using the full signed leg contract, and `quote_leg`. A fixed quoted leg replaces its `rate`; a term/overnight quoted leg replaces its simple outside `spread`. The model par quote is the value that makes full instrument PV zero. This represents OIS, fixed-term swaps and inter-index basis swaps without hard-coded payment schedules. |

An OIS quote's calibration pillar can be its last payment time, which may follow its last accrual end. The full projection and discount equations participate in solving it. No `1-D(T)` shortcut is used when payment lag, separate projection or altered observation weights make that shortcut invalid.

Each new log-discount pillar is solved on a valid positive-DF branch using bracketed scalar root solving. The declared log-DF bracket is `[-30,30]`. The method rejects unbracketable inputs, missing curve dependencies, missing fixings and quotes that do not identify their new pillar. It then reprices **every original quote against the completed framework**, so later curve changes cannot hide earlier residuals. `accepted` and `converged` require all scalar solves and a maximum final decimal-rate residual at or below `repricing_tolerance` (`1e-12`–`1e-5`). Iteration exhaustion never becomes an accepted fit.

Limits are 200 quotes per group, 16 projection groups and 500 total quotes. This is an ordered exact-bootstrap contract with one distinct quote per pillar, not an overdetermined noisy-quote least-squares optimizer. Neither smooth instantaneous forwards nor absence of counterparty, collateral, funding or cross-currency effects is implied.

## Full-refit market quote PV01

`multicurve_quote_risk` takes `calibration` (the same contract), `instrument`, and `bump=0.0001`. It supports at most 100 total calibration quotes per request. Base calibration must be accepted. For every quote it applies `quote-bump` and `quote+bump`, rebuilds the complete framework, and independently requires each scenario's repricing gate.

Discount-quote scenarios rebuild discount and all projection curves. Projection-quote scenarios also rebuild downstream basis-dependent groups. The full framework is rebuilt in every scenario to avoid stale dependencies. Supplied historical fixings remain unchanged. Zero-anchor bumps are explicitly continuous-rate scenarios rather than fictional deposit changes.

Buckets report original curve/quote identity, pillar, base quote, base/up/down PV, signed up/down changes, central `pv01_central=(PV(down)-PV(up))/2`, and the two scenario repricing errors. The result also reports the sum of bucket PV01 and a simultaneous parallel-quote refit sensitivity. They agree only to the expected finite-difference/curvature accuracy, not by imposed identity. Every bumped fit must succeed; no partly failed risk vector is presented as accepted.

## Reference and validation boundary

The overnight factor and calendar-day weighting follow the [New York Fed's reference-rate methodology](https://www.newyorkfed.org/markets/reference-rates/additional-information-about-reference-rates). SOFR observation dates are distinct from publication/revision availability. The dated adapter must use a declared SOFR-specific calendar and supported coverage; `US_FEDERAL` employee holidays are not silently treated as an overnight fixing calendar. Different legal calendars and observation conventions require explicit configuration and independent checks.

Run `python -m unittest discover -s tests -p test_multicurve_native.py -v` for direct mathematical fixtures. They check known weekend products, explicit lookback/shift/lockout weights, both amount-scaling conventions, partial nonbusiness coupon ends, exact future telescoping, negative rates, missing/late fixings, known term fixings and payment lag, time-zero cashflow policy, discount/3M/6M basis curve recovery from independently calculated flat-curve quotes, and full quote-refit risk/identifiability controls.

Independent QuantLib tests additionally compare coupon conventions and full multi-curve calibration/refit risk. Such fixtures are labeled synthetic; genuine provider quote/cashflow/fixing evidence is a separate acceptance layer. No synthetic basis quote or unknown historical fixing is represented as a free observed market source.
