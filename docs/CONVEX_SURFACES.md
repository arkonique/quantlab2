# Global convex-call surfaces

`convex_surface` is a C++ evaluator for an explicitly bounded-support, atomic European-option surface. It provides a more flexible price representation than the fixed-shape SSVI family without claiming a smooth probability density. The companion `convex_calibrate` method fits the grid with constrained linear programming; its runtime, fitting gates and archived solver identity are separate from the C++ evaluator's model validation.

## Reusable surface contract

```json
{
  "maturities": [0.25, 1.0],
  "strike_ratios": [0, 0.5, 1, 1.5, 2],
  "normalized_calls": [
    [1, 0.53125, 0.125, 0.03125, 0],
    [1, 0.5625, 0.1875, 0.0625, 0]
  ],
  "time_interpolation": "sqrt_time",
  "extrapolation": "none"
}
```

The strike coordinate is `x=K/F(T)` and a normalized call is `c=C/(discount_factor*F)`. All maturity rows share the same strike grid. Grid knots must start at exactly zero, contain exactly represented one, be strictly increasing, and end at an explicit support endpoint `X>1` (at most `1e6`). There are at most 256 strike knots, 32 positive increasing maturity nodes up to 100 years, and 8,192 stored call values.

Each call row has exact endpoints `c(0)=1` and `c(X)=0`. Its segment slopes must lie in `[-1,0]` and be nondecreasing. Calls must lie between intrinsic value and one. Successive maturity rows must be nondecreasing at every shared strike knot. Unknown fields are rejected. The native validator performs **strict checks on serialized inputs with no hidden feasibility repair**. Any explicit solver-side correction must be recorded by the calibrator and followed by recalculated market-fit gates.

## Why the certificate is global

For strike knots `x_i`, let `s_i=(c_(i+1)-c_i)/(x_(i+1)-x_i)`. Piecewise-linear call prices imply the following atomic probabilities:

```text
p_0 = 1+s_0
p_i = s_i-s_(i-1)           at interior knots
p_X = -s_last
```

The validated slope bounds and convexity make every probability nonnegative. Telescoping gives total probability one and, using the two call endpoints, `sum(x_i*p_i)=1`. Thus the normalized underlying law has mean one and support `[0,X]`, and its call payoff expectation is exactly the interpolated call price for **every** nonnegative strike ratio. Calls are zero beyond `X`. This proves the full vertical-spread/butterfly behavior rather than checking selected strikes.

The shared strike grid also makes calendar control global. Between adjacent maturity nodes, every call is the same nonnegative convex combination of the two node call functions. Since node calls are ordered at every common knot, their difference is nonnegative everywhere under the common linear strike interpolation. The same ordering holds when blending from the intrinsic origin. Positive blends preserve probability, mean, convexity and nonnegative mass.

`certificate` reports these conditions, support, node mass/first-moment diagnostics, and the supported expiry domain. Floating-point sums can differ from one in the final few digits. This is an algebraic interpolation-family certificate under strictly validated numerical nodes, not a floating-point interval-arithmetic proof or a claim about unobserved market prices.

Calendar comparisons are for normalized calls at fixed `K/F(T)`. Caller-supplied forward/discount curves need their own consistency checks. The finite support is an explicit modeling assumption: calls outside it are zero. It is not a claim that the real underlying has a known upper bound.

## Maturity interpolation and extension

For `T_low<T<T_high`, the interpolation weight is

```text
weight = (sqrt(T)-sqrt(T_low))/(sqrt(T_high)-sqrt(T_low)).
```

The origin row is `c(x,0)=max(1-x,0)`, whose entire probability is at `x=1`. Before the first positive node, the same formula blends intrinsic calls with that node. In particular, short-end ATM time value scales as `sqrt(T)`, rather than forcing it to scale linearly in time. This is a static option-price construction, not an assumed diffusion model.

`extrapolation="none"` rejects maturities beyond the last node. `flat_call` explicitly holds the last normalized call distribution fixed thereafter; its mathematical certificate covers all positive maturities, while numerical queries remain capped at 1,000 years. At each time node the evaluator supplies one-sided maturity derivatives. At the last node under `none` the unsupported right derivative is null. At zero maturity, implied volatility and maturity derivatives are null; the right derivative can be singular and is not fabricated.

## Evaluation contract

```json
{
  "surface": {
    "maturities": [0.25,1], "strike_ratios": [0,0.5,1,1.5,2],
    "normalized_calls": [[1,0.53125,0.125,0.03125,0],[1,0.5625,0.1875,0.0625,0]],
    "time_interpolation":"sqrt_time", "extrapolation":"none"
  },
  "queries": [{"maturity":0.5625,"forward":100,"discount_factor":0.98,"strike":100,"option":"call"}]
}
```

Queries share the SSVI query contract: explicit maturity, forward and discount factor, exactly one of positive `strike` or `log_moneyness`, and optional `option="call"` or `"put"`. Forward and discount are never inferred or interpolated. At most 4,096 queries and 32,768 query-by-grid-knot output entries are allowed; batch larger requests.

The output has `surface`, `certificate`, `evaluations`, `warnings`, and a model identifier. Each evaluation reports price, normalized call, implied Black volatility where numerically identifiable, term region, atom probability at the query strike, all nonzero atoms, mass/first-moment diagnostics, and the derivatives described below. The original premium units are `discount_factor*forward*normalized_price`; put prices use parity.

Implied volatility is a presentation/inversion of the option price. It does not turn the atomic marginal distribution into a smooth model. It is zero for an intrinsic-price option, null at zero maturity, and can be null if the numerical upper price bound prevents finite inversion.

## Atomic density and derivative conventions

Every marginal law is atomic. Accordingly:

- `terminal_density` is intentionally **null everywhere**: no ordinary density represents the entire law.
- `continuous_density` is zero. All mass resides in the returned `atoms`, each containing strike ratio, terminal underlying level `F*x_i`, probability and discounted strike-gamma measure mass.
- Ordinary `strike_gamma` is zero between mass points and null at a mass point. The second derivative as a measure has weight `discount_factor*p_i` at `K=F*x_i`. Omitting the delta-function change-of-variable Jacobian would incorrectly divide this mass by the forward.

At a strike knot, the left/right call strike deltas are `D*s_left` and `D*s_right`. Their jump is `D*p_i`. Put strike deltas add `D`. Strict and inclusive digital call probabilities are separately reported as `-s_right` and `-s_left`. These differ by the atom probability, so one should not silently interchange `S>K` and `S>=K`.

Frozen-surface forward deltas hold the normalized call grid and discount fixed as `F` changes at fixed strike. Away from atoms, delta is `D*(c-x*s)`, subtracting `D` for a put. At a knot, a forward decrease uses the strike-ratio segment on the right, and a forward increase uses the segment on the left. Those one-sided values are reported explicitly.

Ordinary forward gamma is zero between positive atom crossings and null at a positive atom. As a measure in the forward coordinate its atom weight is `D*x_i*p_i`; the left/right forward-delta jump verifies that weight. These partial derivatives do not describe recalibration, smile dynamics, hedging transaction costs, or a stochastic volatility process.

Floating-point queries within eight machine epsilons of a grid knot are snapped to that knot. `evaluated_strike` records the effective location; this policy prevents an intended knot query from being misreported as a smooth point because multiplication/division rounded the ratio. Node validation itself does not use a tolerance to accept negative masses.

## Calibration, fixed objectives and numerical feasibility

`convex_calibrate` uses the installed native C++ HiGHS solver through the pinned
SciPy interface. It shares the explicit bid/ask quote schema and holdout roles
with `ssvi_calibrate`. Its adapter, native runtime identity, original quote
snapshot, selector dependencies and generated inputs are archived for replay.
There is no approximate solver fallback.

Only training quotes supply maturity nodes and strike-ratio knots. The grid adds
zero, one and the fixed support endpoint
`X=max(2,2*maximum_training_strike_ratio)`. Held-out prices, strike locations,
expiry forwards and marks do not choose this structure. The fixed LP hierarchy
minimizes maximum training half-spread residual, then total absolute residual
within a disclosed numerical tie bound, then weighted variation of adjacent
curvature masses within the first two objective bounds. Every stage must have
successful solver status and pass primal, dual and complementarity checks.
`time_limit` is a total solve budget across all stages, default 20 seconds,
bounded to 60 seconds. Incomplete stages remain rejected.

Floating LP feasibility does not authorize negative probability. A disclosed
convex mixture with a fixed strictly convex, calendar-ordered reference may
correct small serialization errors. Its weight and maximum call-price shift
are reported; a required weight above `1e-5` is rejected. Strict constraints and
all price-fit gates are checked again after correction. The C++ evaluator
independently validates the exact serialized surface.

Default price gates require spread RMSE no greater than one and at least 80%
of prices inside their quoted spreads, separately for training and every supplied
holdout class. These are empirical gates, separate from global static validity.

## Observed expiry approval and interpolation checks

Saved-chain selection has two explicit modes. The default `expiry_holdout`
reserves entire interior expiries as well as individual strikes. A failed expiry
holdout remains a failed calibration and blocks accepted-fit-bound use.

`observed_expiries` calibrates all selected expiry nodes while retaining the same
fixed strike-holdout rule and price gates. It provides no whole-expiry validation.
Its receipt has `surface_approval.pricing_scope="calibrated_expiries"`; accepted
fit binding permits only the exact saved expiry maturities. Other maturities
are rejected. An explicit surface can still price a separately labelled model
scenario, carrying the interpolation assumptions without inheriting empirical
approval. The dashboard displays the approval scope and builds its query grid
from observed training-expiry forwards and discounts.

This distinction supports observed-market calibration without presenting failed
unseen-expiry predictions as validated prices. Current single-venue crypto
snapshots do not establish historical, cross-venue or other-asset coverage.

## Validation boundary

Run `python -m unittest discover -s tests -p test_convex_surface.py -v`. Exact dyadic fixtures check mass, first moment and direct payoff sums, put/call parity, one-sided strike/forward delta jumps and atomic gamma weights, zero ordinary gamma off atoms, origin and square-root interpolation, one-sided time derivatives, tail policies, short ATM implied-volatility limit, strict rejection of invalid or microscopically decreasing calendar inputs, and unknown-field handling. Grid checks supplement the algebraic proof.

Independent pricing/library validation, observed bid/ask calibration acceptance, provenance, held-out target isolation, and solver feasibility/repair are distinct checks performed by the surrounding calibration workflow. A global mathematical shape certificate never substitutes for those market-fit and operational gates.
