# Portfolio construction and multi-asset simulation

Four portfolio construction and multi-asset backtesting methods—`portfolio_optimize`, `black_litterman`, `hrp`, and `multi_asset_backtest`—execute natively in C++20 inside `quantlab-core.exe` as part of QuantLab2's 60 shipped quantitative methods. They are available from the **Research** canvas, the CLI, and the Python SDK, with no external optimization runtime required (among portfolio methods, only `cvar_optimize` delegates to pinned HiGHS through the solver adapter).

All expected returns, covariance matrices, views, and regularization inputs must share a single declared return horizon. Bundled examples and parameter templates represent hypothetical calculations rather than calibrated investment proposals.

## Constrained mean-variance allocation (`portfolio_optimize`)

`portfolio_optimize` minimizes the convex quadratic objective:

```text
0.5 * risk_aversion * w' Sigma w - expected_returns' w
  + 0.5 * turnover_penalty * ||w - prior_weights||^2
```

subject to `sum(w) = 1`, long-only box bounds `lower_bounds <= w <= upper_bounds` inside `[0, 1]`, and an optional minimum-return floor `expected_returns' w >= target_return`. The supplied covariance matrix `Sigma` must be symmetric positive semidefinite with at least one positive marginal variance. Before iterating, the solver checks both box-sum feasibility and whether the maximum achievable return meets `target_return`, rejecting infeasible specifications rather than silently dropping constraints.

Optimization uses projected gradient descent with a covariance row-sum Lipschitz step bound. Projection onto the bounded simplex resolves its equality multiplier directly, and an active minimum-return constraint is enforced through a second dual multiplier. Returned fields include optimal weights, expected return, portfolio variance and volatility, objective value, iteration count, `converged`, `projected_gradient_residual`, constraint residuals for sum/bounds/return, and actual L1 distance from `prior_weights`.

Note that `turnover_penalty` acts as **quadratic L2 regularization** toward prior weights—it is not a proportional transaction-cost model, an L1 turnover penalty, a hard turnover cap, or a sector-exposure constraint. Explicit `max_iterations` and `tolerance` parameters control stopping; if `converged` is false, the returned vector is an intermediate iterate and should not be treated as optimal.

Example:

```json
{"covariance": [[0.04, 0], [0, 0.16]], "upper_bounds": [0.6, 1]}
```

Without bounds, minimum-variance weights are `[0.8, 0.2]`; applying the `0.6` upper bound on the first asset shifts the solution to `[0.6, 0.4]`. Because covariance and expected-return inputs are researcher-supplied estimates, tight numerical convergence does not imply stable out-of-sample weights.

## Black-Litterman (`black_litterman`)

`black_litterman` derives an equilibrium expected **excess-return** prior `pi = risk_aversion * Sigma * market_weights`. Given picking matrix `P`, view means `Q`, prior-mean covariance `tau * Sigma`, and positive-definite view uncertainty `Omega`, the posterior is computed in the numerically stable view-space form:

```text
mu = pi + tau * Sigma * P' * solve(P * tau * Sigma * P' + Omega, Q - P * pi)
M  = tau * Sigma - tau * Sigma * P' * solve(P * tau * Sigma * P' + Omega, P * tau * Sigma)
posterior_predictive_covariance = Sigma + M
```

Linear systems are solved via Cholesky factorization rather than explicit matrix inversion. Outputs separate `posterior_mean_covariance` (`M`) from `posterior_predictive_covariance` (`Sigma + M`), alongside prior and posterior means and the resolved view-uncertainty matrix.

The `views` matrix is optional; omitting views returns the equilibrium prior unchanged. `view_uncertainty` accepts either a positive diagonal vector or a full positive-definite matrix and defaults to `diag(P * (tau * Sigma) * P')`. Zero view uncertainty and rank-deficient or degenerate views are rejected rather than treated as exact equality constraints. Market weights must be nonnegative and sum to one, and `Sigma` must be positive definite.

Black-Litterman produces Bayesian return and covariance estimates rather than constrained holdings; pass its outputs downstream to `portfolio_optimize` when allocation bounds are needed. Views and uncertainty matrices reflect researcher assertions and carry no claim of forecasting skill or commercial data entitlement.

## Hierarchical risk parity (`hrp`)

`hrp` takes a positive-definite covariance matrix, converts correlations into pairwise distances `sqrt((1 - rho) / 2)`, runs single-link hierarchical clustering, extracts the dendrogram leaf order, and allocates weights by recursive bisection along that order. At each split, cluster variance is evaluated with inverse-marginal-variance weights and capital is divided inversely to the left and right cluster variances. Outputs return portfolio weights, `leaf_order`, the complete `linkage` matrix, and portfolio variance and volatility.

This implements the standard single-link, recursive-bisection HRP convention rather than minimum-variance optimization or equal-risk-contribution solving. Because dendrogram orientation and tied pairwise distances can influence recursive bisection—ties break deterministically by input index—strict permutation invariance is not claimed for ambiguous or tied trees.

## Publication-aware multi-asset simulation (`multi_asset_backtest`)

`multi_asset_backtest` simulates a long-only cash-and-fractional-share portfolio from a `prices` matrix (time rows by asset columns) and a parallel `target_weights` schedule where any row may be `null` to indicate no rebalance signal. Target weights must be nonnegative and sum to at most one, with the remainder held in cash. Each signal row carries a publication close in `availability_indices` (defaulting to its own row index and disallowed from preceding it), and a positive `execution_lag` (default `1`) schedules execution at `availability_index + execution_lag`. If multiple targets become eligible at the same close, the most recently published target takes precedence, breaking simultaneous-publication ties by the highest signal-row index.

Between **distinct** target events, holdings drift naturally with prices so repeated observations never trigger free implicit rebalances. On each execution step, the simulator solves the exact post-fee equity equation:

```text
E_after + fee_rate * sum(abs(E_after * w_target - marked_holdings)) = E_before
```

and allocates resulting share quantities and residual cash accordingly. Solving directly for `E_after` prevents hidden cash borrowing and ensures proportional commission and slippage rates (in bps on gross traded notional) match the post-cost portfolio weights consistently. Setting `liquidate_final=true` exits all positions at the final close and charges exit fees; otherwise final equity reflects marked-to-market holdings.

Outputs include equity, cash, and asset-weight series, net returns, trade-level signal/publication/execution indices, traded notionals, fees, turnover, aggregate risk metrics, and terminal equity. Initial prices must be strictly positive. An explicit zero price is modeled as an absorbing total-loss delisting—any subsequent positive price for that asset is rejected, and missing prices are never interpolated. If portfolio equity reaches zero, `bankrupt` is set to `true` and all subsequent equity, weight, and return entries remain zero by convention. Funding consists solely of initial cash with zero interest earned on cash balances.

Publication timing guards apply strictly to the supplied **target signals**; they do not establish historical publication rights or timestamps for underlying prices, security-master records, or corporate actions. The researcher must provide an aligned, economically consistent price or total-return-index panel. Trading calendars, dividends, splits, partial fills, market impact, short borrow, leverage, order books, and volume capacity are not modeled, and explicit zero-price delisting tests do not constitute a survivorship-free dataset.

## Validation and references

Automated tests independently verify two-asset minimum-variance solutions, active box and return constraints, infeasibility detection, L2 regularization and nonconvergence reporting, one-asset Bayesian updating and no-view Black-Litterman limits, relative views, single/two/four-asset HRP decompositions, share-accounting drift, post-fee cash conservation, publication-delay enforcement, future-prefix causality, terminal liquidation, and absorbing delisting/no-resurrection behavior. Passing numerical verification does not imply strategy profitability or independent model approval.

Algorithmic and formula references checked during implementation:

- [PyPortfolioOpt Black-Litterman reference](https://pyportfolioopt.readthedocs.io/en/latest/BlackLitterman.html): equilibrium prior, posterior expected returns, and predictive covariance conventions.
- [Walters, The Black-Litterman Model in Detail](https://par.cse.nsysu.edu.tw/resource/paper/2011/110615/The%20Black-Litterman%20Model%20in%20Detail.pdf): numerically stable view-space posterior formulation.
- [PyPortfolioOpt HRP reference](https://pyportfolioopt.readthedocs.io/en/latest/OtherOptimizers.html): single-link clustering and HRP allocation convention, referencing López de Prado (2016).
- [HRP recursive-bisection reference](https://optimalportfolios.readthedocs.io/en/stable/hierarchical_risk_parity_and_cluster_budgets.html): cluster-variance and recursive-bisection formulation.

All four implementations are original C++20 source rather than copied third-party code. Local Meucci and Chan texts informed portfolio-construction, transaction-cost, and validation scope, but automated tests remain the verification baseline.
