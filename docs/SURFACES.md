# Arbitrage-controlled volatility surfaces

QuantLab2 supplies two C++ methods: `ssvi_surface` evaluates an explicitly supplied and validated surface; `ssvi_calibrate` jointly fits a multi-expiry surface to two-sided European option quotes. The reusable `surface` object is identical in both contracts. Their inputs and parameter templates are registered in `data/methods/surface.json`, so terminal, SDK, API and dashboard clients share the same contracts.

The implemented family is deliberately narrower than arbitrary raw SVI or independent expiry-by-expiry smile fits. A fitted surface carries an algebraic static-arbitrage certificate. That certificate is independent of market-fit acceptance: a certified surface may fit observed quote bands badly and must then be rejected for approved downstream use. The separate [convex-call family](CONVEX_SURFACES.md) provides more flexible strike fits with explicit atomic distributions.

Saved-chain selection defaults to `mode="expiry_holdout"`, with entire interior
expiries excluded from calibration. Explicit `observed_expiries` mode uses all
selected expiry nodes and retains strike holdouts. It does not establish unseen
expiry accuracy: its accepted-fit binding is restricted to exact calibrated
maturities. Receipt approval scope, global model certificate and quote-fit gates
remain separate. Explicit model scenarios do not inherit market approval.

## Coordinates, formula and certificate

Let `k = log(K/F(T))`, let `theta(T)` be ATM total implied variance, and set

```text
phi(theta) = eta / [theta^gamma * (1+theta)^(1-gamma)]
w(k,T) = theta/2 * [1 + rho*phi*k + sqrt((phi*k+rho)^2 + 1-rho^2)]
```

Here `w = implied_volatility^2 * T`, `|rho| < 1`, `0 <= gamma <= 1/2` and `eta >= 0`. All expiries share the same three shape parameters. The following implementation derivation applies the sufficient conditions in Gatheral and Jacquier, [Theorems 4.1–4.2 and Remark 4.4](https://arxiv.org/html/1204.0646v4#S4).

Define `a = 1-2*gamma` and

```text
M_gamma = a^a / (1+a)^(1+a), with M_gamma=1 at a=0.
```

The validator requires

```text
eta * (1+abs(rho)) < 4
eta^2 * (1+abs(rho)) * M_gamma <= 4
```

These are global sufficient bounds, rather than strike-grid checks. Indeed, `theta*phi = eta*[theta/(1+theta)]^(1-gamma)` is bounded by `eta`. The supremum of `theta*phi^2/eta^2` is `M_gamma`; for positive `a` it is attained at `theta=a`, and at `gamma=1/2` its short-end limit is one. Thus the two butterfly inequalities hold for every positive ATM variance. The first bound also gives asymptotic wing slopes strictly below two.

For calendar control, `d(theta*phi)/dtheta / phi = (1-gamma)/(1+theta)`, between zero and one. Combining this property with nondecreasing `theta(T)` gives nondecreasing total variance at fixed `k`. Term knots need only be continuous and piecewise differentiable; one-sided slopes are reported. The implementation's strict global wing bound is a conservative subset of potentially admissible boundary cases.

The certificate covers **all real log-moneyness and every supported expiry**, including between nodes and outside the observed strike range. It is not a proof that arbitrary supplied forward or discount curves are mutually consistent. Calendar comparisons use normalized forward/moneyness coordinates. Raw currency call prices need not be monotone in maturity when arbitrary `F(T)` or discount factors change. Discrete dividends, currency conventions and forward construction require separate controls.

The mathematical certificate is not a floating-point interval-arithmetic proof. Numerical evaluation uses explicit domain guards and analytical derivatives; diagnostics on grids supplement, rather than establish, the certificate.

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

Maturity nodes must be strictly increasing, positive and no greater than 100 years. There are 1–32 nodes. ATM total variances must be positive, nondecreasing and no greater than 100. The curve is linear between nodes.

- Before the first node, `theta(T)=theta_first*T/T_first`, so the curve goes through the origin.
- `extrapolation="none"` rejects queries later than the final node. The certificate's supported expiry interval ends at that node.
- `extrapolation="flat_forward_variance"` extends the last ATM total-variance secant slope. With one node it uses `theta_last/T_last`. The nonnegative slope gives an all-positive-expiry mathematical extension. This policy makes the **ATM** forward variance constant in the tail; it does not make every smile ordinate linear in time.
- A plateau in ATM variance is permitted and has zero calendar slope over that segment.

At exactly zero maturity the method returns intrinsic payoff and zero total variance. Smooth density, implied volatility and Greeks are null: the limiting distribution contains an atom. At a term knot it reports separate left/right maturity derivatives. At the final node under `none`, the unsupported right derivative is null.

Numerical queries support maturities from zero to 1,000 years and `|k| <= 50`; interpolated/extrapolated ATM variance must remain below `1e6`. These are evaluation guards, not a finite-grid certificate. Forward/strike values must be positive and within the documented numerical range; discounts must be positive and no greater than 100.

## Evaluation, prices, density and Greeks

```json
{
  "surface": {"rho":-0.4,"eta":0.6,"gamma":0.3,
    "maturities":[0.25,1,2],"atm_total_variances":[0.015,0.045,0.085],
    "extrapolation":"none"},
  "queries": [{"maturity":0.5,"forward":100,"discount_factor":0.98,
    "strike":110,"option":"call"}]
}
```

Each query requires its own maturity, **explicit forward and discount factor**, and exactly one of `strike` or `log_moneyness`. Use forward and discount equal to one explicitly for normalized-only evaluation. There is no hidden carry-curve interpolation. European `option` is `call` or `put`, default call. At most 4,096 queries are accepted. Unknown nested keys are rejected.

The output contains `surface`, `certificate`, `warnings`, and `evaluations`. Each evaluation includes total variance, implied volatility, price, normalized call price, analytic `w_k`, `w_kk`, `w_theta`, the butterfly function `g`, and one-sided calendar derivatives. The strike density uses the required strike Jacobian:

```text
d1 = -k/sqrt(w) + sqrt(w)/2
d2 = d1 - sqrt(w)
g = (1-k*w_k/(2*w))^2 - (w_k^2/4)*(1/w+1/4) + w_kk/2
terminal_density = n(d2)*g/(K*sqrt(w))
strike_gamma = discount_factor * terminal_density
```

`terminal_density` is with respect to terminal underlying level/strike `K`; `normalized_density` multiplies it by `F`, and `log_moneyness_density` multiplies it by `K`. Confusing these measures omits a Jacobian and produces incorrect normalization. `digital_call_probability` and `strike_delta` use the full smile derivative, not a constant-volatility approximation.

The forward Greeks have two separate meanings:

- `forward_delta_frozen_surface` and `forward_gamma_frozen_surface` hold the SSVI parameters and ATM term curve fixed while `k=log(K/F)` moves with the forward. They include the smile response.
- `forward_delta_fixed_black_vol`, `forward_gamma_fixed_black_vol` and `vega_fixed_black_vol` freeze the evaluated local Black volatility. Vega is per unit 1.0 volatility change.

Discount/carry are frozen for these partial derivatives. Neither convention specifies a spot/volatility dynamic, recalibrated hedge, model-consistent stochastic evolution, or automatic hedge recommendation. `price_maturity_derivative_left_frozen_carry` and its right-sided companion hold forward, strike and discount fixed while advancing maturity through the ATM variance curve.

## Multi-expiry calibration and holdouts

`ssvi_calibrate` requires 8–1,000 quote records. Each record has `maturity`, `forward`, `discount_factor`, `strike`, `bid`, `ask`; optional fields are `option`, unique string `id`, and boolean `holdout`. Midpoints must satisfy European intrinsic/upper bounds and spreads must be uncrossed. All records at one expiry require consistent explicit carry. No premium-currency conversion is inferred by this numerical method.

`holdout=true` is a held-out strike. The top-level `holdout_expiries` array designates entire held-out expiries and overrides the per-quote training flag. Every requested held-out expiry must exist in the supplied records. Validation of the quote schema/carry still applies to held-out records; their targets do not affect construction or fitting.

There must be 2–32 training expiries, at least three distinct training strikes per training expiry, and more training quotes than the three shape plus ATM-node parameters. Training expiries alone become nodes. A whole-expiry holdout between training nodes is predicted by interpolation. A held-out expiry beyond the training maximum requires explicit `flat_forward_variance`; the method never silently adds a held-out knot to make evaluation possible.

The optimizer jointly fits `rho`, `eta`, `gamma` and ATM nodes. It uses bounded multistart Levenberg-Marquardt. Positive log-transformed ATM increments enforce monotonicity. Each increment lies in `[1e-8,4]`; rho stays in `[-0.999,0.999]`; gamma stays in `[0,0.5]`; eta is constrained by the joint rho/gamma-dependent global cap with a small strict-bound margin. These numerical search bounds are a conservative calibration subset, so a permissible evaluation surface need not be reachable exactly by calibration.

Initial ATM estimates use implied volatility from the nearest-to-ATM **training** strike only, then enforce monotonic increments. Shape starts are deterministic and do not depend on held-out targets. The objective is the sum of squared training midpoint errors divided by `max(half_spread, price_floor)^2`. Held-out quotes contribute to neither the objective, nodes, initial estimates, parameter dimensions, nor shape seeds.

Controls and defaults:

| Parameter | Default | Limit / meaning |
|---|---:|---|
| `starts` | 4 | 1–12 deterministic shape starts |
| `max_iterations` | 100 | 1–400 per start |
| `max_evaluations` | 20,000 | 50–100,000 total training residual evaluations, including final Jacobian |
| `tolerance` | `1e-6` | `1e-10`–`1e-2` |
| `price_floor` | `1e-5` | Positive premium-unit residual scale floor |
| `max_train_spread_rmse` | 1 | Positive training acceptance ceiling |
| `min_train_within_bid_ask_fraction` | 0.8 | Training acceptance fraction in `[0,1]` |
| `max_holdout_spread_rmse` | train limit | Holdout acceptance ceiling |
| `min_holdout_within_bid_ask_fraction` | train fraction | Holdout acceptance fraction |

The result has top-level `accepted`, `converged`, `surface`, `certificate`, `fit`, `quote_fits`, and warnings. `fit` separates training, aggregate holdout, strike holdout, and whole-expiry holdout metrics. Each scope reports count, price RMSE, half-spread-normalized RMSE, maximum spread residual, and fraction inside bid/ask. Each original quote is retained with its role and prediction in `quote_fits`.

Acceptance requires successful optimization, valid global conditions, training gates, and the gates for **every present holdout scope**. Strong training fit cannot hide poor whole-expiry predictions. A nonconverged or resource-limited fit is not accepted. Changing held-out targets changes validation results but leaves the fitted surface bit-for-bit unchanged when the training inputs and controls are unchanged.

Local finite-difference Jacobian diagnostics are under `fit.conditioning`. They normalize columns before estimating rank/condition and warn about weak identification. They do not supply statistical confidence intervals or prove global parameter uniqueness. At `eta=0`, rho/gamma are unidentified; evaluation explicitly warns about that flat-smile case. The solver can fail to fit arbitrary bands even when those bands are individually plausible; this is a reported rejection, not a promise that every market smile lies in this family.

## Verification

Run `python -m unittest discover -s tests -p test_surface_native.py -v`. The suite checks direct defining-formula prices and put/call parity, strike and frozen-surface Greeks against numerical repricing, density mass/first moment with the correct integration Jacobian, origin/interpolation/tail/knot behavior, the `M(1/2)=1` boundary, rejection of globally unsafe parameters, joint synthetic-parameter recovery, original-quote diagnostics, target/carry holdout leakage invariance, bad-fit rejection, and honest iteration/evaluation limits. Synthetic fixtures are labeled mathematical tests, not live market evidence. Independent pricing/library and genuine observed-quote validation are separate gates.
