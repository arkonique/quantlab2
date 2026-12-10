# Arbitrage-controlled volatility surfaces

QuantLab2 exposes two native C++20 SSVI methods inside `quantlab-core.exe`: `ssvi_surface` evaluates an explicitly supplied and strictly validated volatility surface, while `ssvi_calibrate` jointly calibrates a multi-expiry SSVI surface to two-sided European option quotes. Both share the exact same reusable `surface` JSON schema registered in `data/methods/surface.json`, ensuring uniform contracts across the CLI, SDK, authenticated API, and desktop workspace.

The implemented modified-power-law SSVI family is intentionally narrower than unconstrained raw SVI or independent expiry-by-expiry smile fits because every accepted surface carries a global algebraic static-arbitrage certificate. That mathematical certificate is strictly separate from empirical market-fit approval: a certified surface can still miss observed bid/ask bands badly and must then be rejected for approved downstream pricing. When greater strike-level flexibility is needed, the companion [convex-call family](CONVEX_SURFACES.md) provides arbitrary piecewise-linear convex call grids with explicit atomic distributions.

Saved-chain selection defaults to `mode = "expiry_holdout"`, holding out complete interior expiries from calibration. Selecting `mode = "observed_expiries"` calibrates all eligible expiry nodes while keeping strike holdouts, but because it does not test unseen maturities, its accepted-fit binding is restricted strictly to the exact calibrated maturities. Approval scope, algebraic arbitrage certification, and empirical quote-fit gates remain independent controls; manually supplied model scenarios never inherit market approval.

## Coordinates, parameterization, and global certificate

Using log-forward moneyness `k = log(K / F(T))` and at-the-money total implied variance `theta(T)`, the surface defines total implied variance `w(k, T) = implied_volatility^2 * T` via:

```text
phi(theta) = eta / [theta^gamma * (1 + theta)^(1 - gamma)]
w(k, T) = (theta / 2) * [1 + rho * phi * k + sqrt((phi * k + rho)^2 + 1 - rho^2)]
```

All expiries share three global shape parameters satisfying `|rho| < 1`, `0 <= gamma <= 1/2`, and `eta >= 0`. The validator enforces sufficient static-arbitrage conditions derived from Gatheral and Jacquier, [Theorems 4.1–4.2 and Remark 4.4](https://arxiv.org/html/1204.0646v4#S4). Setting `a = 1 - 2 * gamma` and:

```text
M_gamma = a^a / (1 + a)^(1 + a), with M_gamma = 1 at a = 0
```

the validator requires both global inequalities to hold:

```text
eta * (1 + abs(rho)) < 4
eta^2 * (1 + abs(rho)) * M_gamma <= 4
```

These are global analytical bounds rather than discrete strike-grid checks. Because `theta * phi = eta * [theta / (1 + theta)]^(1 - gamma)` is bounded above by `eta` and the supremum of `theta * phi^2 / eta^2` over all positive `theta` equals `M_gamma` (attained at `theta = a` for `a > 0`, with short-end limit `1` at `gamma = 1/2`), both butterfly conditions hold for every positive ATM total variance while keeping asymptotic wing slopes strictly below `2`.

Calendar arbitrage is controlled similarly: `d(theta * phi)/dtheta / phi = (1 - gamma) / (1 + theta)` always lies in `(0, 1]`, so any nondecreasing piecewise-linear ATM variance curve `theta(T)` guarantees nondecreasing total variance `w(k, T)` at every fixed `k`. Term knots only need to be continuous and piecewise differentiable, with one-sided maturity slopes reported directly. Note that enforcing the strict global wing bound is slightly conservative relative to certain admissible boundary cases.

The resulting certificate holds across **all real log-moneyness and every supported expiry**, including between maturity knots and outside observed strike ranges. However, it does not verify that caller-supplied forward or discount curves are internally arbitrage-free: calendar monotonicity applies in normalized forward/moneyness coordinates, whereas raw currency call prices can still move non-monotonically across maturities under arbitrary `F(T)` or discount schedules. Discrete dividends, settlement-currency conventions, and forward construction require separate controls. Likewise, this algebraic certificate is backed by analytical derivatives and explicit domain guards rather than floating-point interval arithmetic; discrete grid checks serve as diagnostics rather than proof.

## Surface object and maturity policies

```json
{
  "rho": -0.4,
  "eta": 0.6,
  "gamma": 0.3,
  "maturities": [0.25, 1.0, 2.0],
  "atm_total_variances": [0.015, 0.045, 0.085],
  "extrapolation": "none"
}
```

Maturity nodes must be strictly increasing, positive, and at most `100` years (1–32 nodes), with positive, nondecreasing ATM total variances capped at `100`. Between nodes, `theta(T)` is linearly interpolated:

- Before the first node, `theta(T) = theta_first * (T / T_first)` so the variance curve passes linearly through the origin.
- With `extrapolation = "none"`, queries beyond the final maturity node are rejected and the certificate's supported domain terminates at that node.
- With `extrapolation = "flat_forward_variance"`, the curve extends past the final node using the last ATM total-variance secant slope (or `theta_last / T_last` for a single node). Because that slope is nonnegative, the mathematical certificate extends to all positive maturities. Keep in mind that this keeps **ATM** forward variance constant in the tail without forcing every off-ATM smile point to grow linearly in time.
- Flat plateaus in `atm_total_variances` are permitted and yield zero calendar slope across the plateau segment.

At exactly zero maturity, `ssvi_surface` returns the intrinsic payoff and zero total variance while setting smooth density, implied volatility, and Greeks to `null` because the limiting law is atomic. At maturity knots, separate left- and right-sided maturity derivatives are reported (with the right derivative set to `null` at the final knot under `"none"`). Numerical evaluation guards enforce maturities in `[0, 1000]` years, `|k| <= 50`, interpolated/extrapolated ATM total variance below `1e6`, positive forwards and strikes within declared numerical bounds, and positive discount factors up to `100`.

## Evaluation, densities, and Greeks

```json
{
  "surface": {
    "rho": -0.4, "eta": 0.6, "gamma": 0.3,
    "maturities": [0.25, 1, 2], "atm_total_variances": [0.015, 0.045, 0.085],
    "extrapolation": "none"
  },
  "queries": [
    {"maturity": 0.5, "forward": 100, "discount_factor": 0.98, "strike": 110, "option": "call"}
  ]
}
```

Each query supplies its own `maturity`, **explicit `forward` and `discount_factor`**, exactly one of `strike` or `log_moneyness`, and optional European `option` (`"call"` default, or `"put"`). Set both `forward` and `discount_factor` to `1` explicitly for normalized-only pricing—no hidden carry interpolation occurs. Single requests accept up to 4,096 queries and reject unknown nested keys.

The response returns `surface`, `certificate`, `warnings`, and `evaluations`. Each evaluation provides total variance `w`, implied volatility, currency option price, normalized call price, analytical derivatives `w_k`, `w_kk`, `w_theta`, the butterfly function `g`, and one-sided calendar derivatives. The risk-neutral terminal density incorporates the exact strike Jacobian:

```text
d1 = -k / sqrt(w) + sqrt(w) / 2
d2 = d1 - sqrt(w)
g = (1 - k * w_k / (2 * w))^2 - (w_k^2 / 4) * (1 / w + 1 / 4) + w_kk / 2
terminal_density = n(d2) * g / (K * sqrt(w))
strike_gamma = discount_factor * terminal_density
```

Here `terminal_density` is measured with respect to terminal underlying price/strike `K`; `normalized_density` multiplies by `F` (measure in `K / F`), and `log_moneyness_density` multiplies by `K` (measure in `k`). Mixing these measures drops a Jacobian factor and breaks density normalization. Both `digital_call_probability` and `strike_delta` account for the full smile slope `w_k` rather than using a flat-volatility approximation.

Forward Greeks are returned under two explicit conventions so callers never confuse sticky-moneyness with sticky-vol sensitivities:

- `forward_delta_frozen_surface` and `forward_gamma_frozen_surface` hold the SSVI shape parameters and ATM term curve fixed as `k = log(K / F)` shifts with `F`, capturing the implied-vol slide along the frozen smile.
- `forward_delta_fixed_black_vol`, `forward_gamma_fixed_black_vol`, and `vega_fixed_black_vol` freeze the evaluated local Black volatility, with vega quoted per unit `1.0` volatility change.

Both conventions freeze discount and carry inputs and represent static partial derivatives rather than a calibrated spot/vol dynamic, recalibrated hedge ratio, or stochastic-volatility hedge recommendation. Similarly, `price_maturity_derivative_left_frozen_carry` and its right-sided companion hold forward, strike, and discount constant while stepping maturity along the ATM total-variance curve.

## Multi-expiry calibration and holdouts

`ssvi_calibrate` accepts 8–1,000 quote records containing `maturity`, `forward`, `discount_factor`, `strike`, `bid`, and `ask`, plus optional `option`, unique string `id`, and boolean `holdout`. Spreads must be uncrossed, midpoints must lie within European no-arbitrage bounds, and all quotes sharing an expiry must have consistent carry inputs; no implicit premium-currency conversion is performed.

Setting `holdout = true` designates an individual held-out strike, while the top-level `holdout_expiries` array holds out entire expiries and takes precedence over per-quote flags (every listed expiry must appear in `quotes`). Held-out quotes still undergo full schema and carry validation, but their prices never influence node placement, initial guesses, parameter counts, or optimization.

Calibration requires 2–32 training expiries, at least three distinct training strikes per training expiry, and strictly more training quotes than total parameters (`3` shape parameters plus one ATM variance per training expiry). Only training expiries form surface knots: interior held-out expiries are priced by interpolation, while held-out expiries beyond the final training maturity require `extrapolation = "flat_forward_variance"` (the calibrator never inserts a hidden knot for a held-out expiry).

Optimization jointly fits `rho`, `eta`, `gamma`, and the ATM variance nodes using bounded multi-start Levenberg–Marquardt. Monotonicity of `theta(T)` is enforced by optimizing positive log-transformed ATM increments bounded in `[1e-8, 4]`, with `rho` in `[-0.999, 0.999]`, `gamma` in `[0, 0.5]`, and `eta` capped by the joint `(rho, gamma)` global no-arbitrage limit with a small strict interior margin. Because these search bounds define a conservative subset of valid SSVI surfaces, certain extreme evaluation surfaces may not be hit exactly by the calibrator. Initial ATM estimates come solely from the implied volatility of the nearest-to-ATM **training** quote per expiry (enforced monotonic), paired with deterministic shape starts. The objective sums squared training midpoint errors weighted by `1 / max(half_spread, price_floor)^2`.

| Parameter | Default | Limit / meaning |
|---|---:|---|
| `starts` | 4 | 1–12 deterministic shape starts |
| `max_iterations` | 100 | 1–400 per start |
| `max_evaluations` | 20,000 | 50–100,000 total training residual evaluations, including final Jacobian |
| `tolerance` | `1e-6` | `1e-10`–`1e-2` |
| `price_floor` | `1e-5` | Positive premium-unit residual scale floor |
| `max_train_spread_rmse` | 1 | Positive training acceptance ceiling |
| `min_train_within_bid_ask_fraction` | 0.8 | Training acceptance fraction in `[0, 1]` |
| `max_holdout_spread_rmse` | train limit | Holdout acceptance ceiling |
| `min_holdout_within_bid_ask_fraction` | train fraction | Holdout acceptance fraction |

Outputs include top-level `accepted`, `converged`, `surface`, `certificate`, `fit`, `quote_fits`, and `warnings`. The `fit` section reports count, currency RMSE, half-spread RMSE, maximum half-spread residual, and in-spread fraction separately for training, aggregate holdout, strike holdout, and whole-expiry holdout scopes, while `quote_fits` retains every input quote alongside its role and predicted price.

Setting `accepted = true` requires converged optimization, a valid global certificate, passing training gates, and passing holdout gates across **every present holdout scope**—strong training accuracy never masks poor whole-expiry generalization, and iteration/evaluation exhaustion is never accepted. Perturbing held-out prices changes holdout metrics while leaving the calibrated surface bit-for-bit identical whenever training quotes and controls are unchanged.

Local finite-difference Jacobian diagnostics under `fit.conditioning` column-normalize the Jacobian before reporting rank and condition number and warn on weak identification, without claiming statistical confidence intervals or global uniqueness. At `eta = 0`, `rho` and `gamma` are unidentified and evaluation emits a flat-smile warning. Because SSVI enforces a single shared smile shape across all maturities, valid market quote bands can legitimately fail to fit—those rejections are honest model-family diagnostics rather than solver errors.

## Verification

Run `python -m unittest discover -s tests -p test_surface_native.py -v` to verify direct formula prices and put-call parity, strike and frozen-surface Greeks against numerical bumping, density mass and first moment with exact integration Jacobians, origin/interpolation/extrapolation/knot derivatives, the `M(1/2) = 1` boundary, rejection of unsafe shape parameters, joint synthetic parameter recovery, holdout leakage invariance, bad-fit rejection, and strict iteration/evaluation caps. Synthetic fixtures test mathematical correctness only; independent numerical sweeps and live observed-quote validation are separate gates documented in [SURFACE_VALIDATION.md](SURFACE_VALIDATION.md).
