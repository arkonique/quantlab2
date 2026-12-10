# Global convex-call surfaces

`convex_surface` is a native C++20 evaluator in `quantlab-core.exe` for an explicitly bounded-support, atomic European option-price surface. Compared with the parametric SSVI family, it allows much more flexible strike-level fits without claiming a smooth continuous probability density. Its companion calibrator, `convex_calibrate`, fits the common-strike call grid via constrained linear programming using pinned native C++ HiGHS through the SciPy solver adapter (`scipy-highs` runtime—one of only two registered methods, alongside `cvar_optimize`, that execute via HiGHS instead of `quantlab-core.exe`). The calibrator's runtime, market-fit gates, and archived solver identity remain strictly separate from the C++ evaluator's algebraic validity checks.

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

Prices are expressed in normalized coordinates—strike ratio `x = K / F(T)` and normalized call price `c = C / (discount_factor * F)`—over a single strike grid shared across every maturity row. Strike knots must begin at exact `0`, include exact `1`, increase strictly, and terminate at an explicit finite support ceiling `X > 1` (at most `1e6`). Contract limits allow up to 256 strike knots, 32 strictly increasing positive maturity nodes (up to 100 years), and 8,192 stored call values.

Each maturity row must satisfy exact boundary values `c(0) = 1` and `c(X) = 0`, piecewise segment slopes in `[-1, 0]` that are nondecreasing across strikes, and call values bounded between intrinsic value and `1`. Across maturities, successive rows must be nondecreasing at every shared strike knot. Unknown JSON fields are rejected outright, and the native C++ validator enforces **strict checks on serialized inputs with no hidden feasibility repair**. Any tiny solver-side feasibility adjustment must be applied explicitly by `convex_calibrate`, recorded in its diagnostics, and followed by recalculated market-fit gates.

## Why the static-arbitrage certificate is global

Given strike knots `x_i` and piecewise segment slopes `s_i = (c_(i+1) - c_i) / (x_(i+1) - x_i)`, piecewise-linear normalized call prices define exact discrete atomic probabilities at every knot:

```text
p_0 = 1 + s_0
p_i = s_i - s_(i-1)         at interior knots
p_X = -s_last
```

The validated slope bounds and convexity guarantee that every atom mass is nonnegative. Telescoping the slopes proves total probability sums to `1`, and the exact boundary conditions `c(0) = 1` and `c(X) = 0` imply `sum(x_i * p_i) = 1`. Consequently, each maturity row corresponds to a valid risk-neutral probability law with mean `1` on `[0, X]` whose call expectation reproduces the piecewise-linear interpolated price for **every** nonnegative strike ratio (and zero beyond `X`). Vertical-spread and butterfly bounds therefore hold globally, not merely at sampled strikes.

Sharing one strike grid across maturities makes calendar control global as well. Between adjacent maturity nodes (and between the intrinsic origin and the first node), the interpolated call curve is a nonnegative convex combination of two valid node call functions. Because node values are nondecreasing at every shared knot and linear interpolation preserves ordering, normalized call prices are nondecreasing in maturity everywhere while preserving unit mass, unit mean, and convexity.

The returned `certificate` summarizes these algebraic invariants, the support interval `[0, X]`, node mass and first-moment diagnostics, and the supported maturity domain. Floating-point sums can differ from `1` in the last few ulps, so this certificate should be read as an exact algebraic guarantee for the interpolation family under strictly validated nodes—not a floating-point interval-arithmetic proof and not a statement about unobserved market prices.

Calendar ordering applies strictly to normalized calls at fixed `K / F(T)`; caller-supplied forward and discount curves require separate consistency checks. Likewise, the upper endpoint `X` is an explicit modeling assumption setting calls beyond `X` to zero, not a claim that the underlying asset has a real-world price ceiling.

## Maturity interpolation and extension

For maturities `T_low < T < T_high`, the evaluator blends adjacent nodes using square-root-time weights:

```text
weight = (sqrt(T) - sqrt(T_low)) / (sqrt(T_high) - sqrt(T_low))
```

At `T = 0`, the origin row is the intrinsic payoff `c(x, 0) = max(1 - x, 0)` with all probability concentrated at `x = 1`. Blending from the origin to the first positive maturity node uses the same formula, so short-dated at-the-money time value scales naturally as `sqrt(T)` rather than linearly in `T`. This is purely a static price-interpolation construction, not an underlying diffusion model.

Under `extrapolation = "none"`, queries beyond the final maturity node are rejected. Setting `extrapolation = "flat_call"` holds the final normalized call distribution constant beyond the last node, extending the mathematical certificate to all positive maturities while keeping numerical queries capped at 1,000 years. At interior maturity knots, the evaluator reports separate left- and right-sided maturity derivatives; at the final node under `"none"`, the unsupported right derivative is `null`. At `T = 0`, implied volatility and maturity derivatives are `null` because the right derivative can be singular and is never fabricated.

## Evaluation contract

```json
{
  "surface": {
    "maturities": [0.25, 1], "strike_ratios": [0, 0.5, 1, 1.5, 2],
    "normalized_calls": [[1, 0.53125, 0.125, 0.03125, 0], [1, 0.5625, 0.1875, 0.0625, 0]],
    "time_interpolation": "sqrt_time", "extrapolation": "none"
  },
  "queries": [{"maturity": 0.5625, "forward": 100, "discount_factor": 0.98, "strike": 100, "option": "call"}]
}
```

Queries follow the same contract as `ssvi_surface`: explicit `maturity`, `forward`, and `discount_factor`, exactly one of positive `strike` or `log_moneyness`, and optional `option` (`"call"` or `"put"`). Forward and discount inputs are never inferred or interpolated. Single requests accept at most 4,096 queries and 32,768 query-by-grid-knot output entries; larger workloads should be batched.

Each response returns `surface`, `certificate`, `evaluations`, `warnings`, and a model identifier. Per query, `evaluations` reports the currency option price (`discount_factor * forward * normalized_price`, with puts via put-call parity), normalized call price, implied Black volatility where numerically identifiable, term region, atom probability at the query strike, all nonzero atoms, mass/first-moment checks, and the one-sided derivatives detailed below. Implied volatility is strictly a price-inversion presentation—it does not convert an atomic law into a smooth distribution, evaluates to `0` at intrinsic value, returns `null` at zero maturity, and can be `null` if proximity to the numerical upper price bound prevents finite inversion.

## Atomic density and derivative conventions

Because every marginal distribution is purely atomic, the evaluator reports distributional quantities and Greeks explicitly without fabricating smooth densities:

- `terminal_density` is intentionally **`null` everywhere**, since no ordinary density function represents an atomic distribution.
- `continuous_density` is identically `0`; all probability resides in `atoms`, where each entry lists its strike ratio `x_i`, terminal underlying level `F * x_i`, atom probability `p_i`, and discounted strike-gamma measure mass.
- Ordinary `strike_gamma` is `0` between mass points and `null` directly on an atom. As a Radon measure, the second strike derivative places mass `discount_factor * p_i` at `K = F * x_i` (properly accounting for the Dirac-delta change-of-variable Jacobian rather than erroneously dividing by `F`).

At any strike knot, left and right call strike deltas are `D * s_left` and `D * s_right` with jump `D * p_i`, while put strike deltas add `D`. Strict (`S > K`) and inclusive (`S >= K`) digital call probabilities are reported separately as `-s_right` and `-s_left` because they differ by the atom mass `p_i` and must not be conflated.

Frozen-surface forward deltas hold the normalized call grid and discount factor fixed while varying `F` at constant strike `K`. Away from atoms, call forward delta equals `D * (c - x * s)` (subtracting `D` for a put). At a knot, decreasing `F` enters the right strike-ratio segment while increasing `F` enters the left segment; both one-sided values are returned explicitly. Ordinary forward gamma is `0` away from positive atoms and `null` at a positive atom, with measure mass `D * x_i * p_i` matching the jump between left and right forward deltas. All reported partial derivatives are static surface sensitivities—they do not model smile recalibration, dynamic hedging costs, or stochastic volatility.

To keep floating-point rounding in `K / F` from misclassifying an intended knot query as an interior smooth point, queries within eight machine epsilons of a grid knot snap to that knot and record the snapped location in `evaluated_strike`. Grid node validation itself never uses a tolerance to admit negative atom probabilities.

## Calibration, fixed objectives, and numerical feasibility

`convex_calibrate` solves for the normalized call grid using the native C++ HiGHS linear-programming solver accessed through the pinned SciPy adapter (`scipy-highs`). It shares the explicit bid/ask quote schema and holdout roles of `ssvi_calibrate`, archiving its adapter source, native runtime identity, original quote snapshot, selector metadata, and generated inputs for exact replay with no approximate solver fallback.

Only training quotes determine the maturity nodes and interior strike-ratio knots; the grid then appends `0`, `1`, and the fixed support endpoint `X = max(2, 2 * maximum_training_strike_ratio)`. Held-out prices, strike locations, forwards, and venue marks never influence grid construction. Calibration solves a fixed three-stage LP hierarchy:

1. Minimize the maximum training half-spread residual.
2. Minimize total absolute training half-spread residual within a disclosed tie tolerance of the stage-1 optimum.
3. Minimize weighted variation between adjacent curvature masses within both prior objective bounds.

Every stage must report optimal HiGHS status and pass primal, dual, and complementarity feasibility checks within the total `time_limit` solve budget (default `20` seconds, capped at `60` seconds); any incomplete or failed stage rejects the calibration.

Because floating-point LP tolerances can leave microscopic constraint violations on serialization, `convex_calibrate` may apply a disclosed convex mixture with a fixed, strictly convex, calendar-ordered reference surface to restore exact algebraic feasibility. The applied mixture weight and maximum call-price shift are reported explicitly, any required weight above `1e-5` triggers rejection, and both strict algebraic constraints and all price-fit gates are recomputed afterward—culminating in independent strict validation of the exact serialized surface by `quantlab-core.exe`.

Default empirical price gates require half-spread RMSE `<= 1.0` and at least `80%` of fitted quotes inside their bid/ask spreads, checked separately for training and every supplied holdout class. These market-fit gates are completely independent of the global static-arbitrage certificate.

## Observed-expiry approval and interpolation checks

Saved-chain selection supports two explicit calibration modes:

- `expiry_holdout` (default) excludes entire interior expiries in addition to individual held-out strikes. If whole-expiry holdout fails its price gates, the entire calibration is rejected and blocked from accepted-fit binding.
- `observed_expiries` includes all selected expiry nodes while retaining the same strike-holdout rule and price gates. Because it provides no whole-expiry out-of-sample test, its receipt records `surface_approval.pricing_scope = "calibrated_expiries"`, restricting accepted-fit binding strictly to those exact calibrated maturities and rejecting interpolated maturities.

Callers may still pass any explicit surface into `convex_surface` to price an explicitly labeled model scenario, carrying the square-root-time interpolation assumptions without inheriting empirical market approval. The desktop workspace surfaces the approval scope directly and builds its query grid from observed training-expiry forwards and discounts. Current validation snapshots cover single-venue BTC/ETH inverse options only and do not establish historical, cross-venue, or multi-asset coverage.

## Validation boundary

Run `python -m unittest discover -s tests -p test_convex_surface.py -v` to execute the native surface suite. Exact dyadic test fixtures verify total mass, first moment, direct atomic payoff sums, put-call parity, one-sided strike and forward delta jumps, atomic gamma weights, zero ordinary gamma off atoms, origin and square-root-time interpolation, one-sided maturity derivatives, extrapolation policies, the short-maturity ATM implied-volatility limit, strict rejection of invalid or microscopically non-monotone calendar inputs, and unknown-field rejection.

Independent numerical reference sweeps, live bid/ask quote calibration acceptance, data provenance, holdout leakage isolation, and LP solver feasibility checks are separate controls in the calibration workflow. Passing the algebraic surface certificate never substitutes for empirical quote-fit or operational approval.
