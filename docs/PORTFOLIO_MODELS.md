# Portfolio construction and multi-asset simulation

These C++20 methods extend the original workbench. All returns, covariance
matrices, views, and regularization parameters must use a consistent horizon.
Templates are hypothetical calculations, not calibrated investment proposals.

## Constrained mean-variance allocation

`portfolio_optimize` solves the convex objective

`0.5 * risk_aversion * w' Sigma w - expected_returns' w
 + 0.5 * turnover_penalty * ||w-prior_weights||^2`

subject to `sum(w)=1`, `lower_bounds <= w <= upper_bounds`, and optionally
`expected_returns' w >= target_return`. Bounds are long-only fractions in `[0,1]`.
The covariance must be symmetric positive semidefinite, with at least one positive
marginal variance. Box-sum and maximum-achievable-return feasibility are checked
before optimization. A projected-gradient solver uses a covariance row-sum
Lipschitz bound. The projection onto a bounded simplex is solved by its equality
multiplier; an active minimum-return constraint is handled by a second dual
multiplier. No constraint is silently dropped.

Outputs include weights, expected return, variance/volatility, objective,
iterations, `converged`, `projected_gradient_residual`, sum/bound/return constraint
residuals, and actual L1 distance from prior holdings. `turnover_penalty` is
**quadratic L2 regularization**; it is not a transaction-cost estimate, L1 penalty,
hard turnover cap, or constraint on sector exposures. Nonconverged output is an
intermediate iterate. `max_iterations` and `tolerance` are explicit controls.

Example:

```json
{"covariance":[[0.04,0],[0,0.16]],"upper_bounds":[0.6,1]}
```

The unconstrained minimum-variance weights are `[0.8,0.2]`; the specified upper
bound changes the answer to `[0.6,0.4]`. Covariance is an estimate supplied by the
researcher; optimizer precision does not imply stable expected returns or weights.

## Black-Litterman

`black_litterman` uses `pi = risk_aversion * Sigma * market_weights` as the
equilibrium expected **excess-return** prior. With picking matrix `P`, view means
`Q`, prior mean uncertainty `tau*Sigma`, and positive-definite view uncertainty
`Omega`, the posterior is evaluated in the stable view-space form:

`mu = pi + tau*Sigma*P' * solve(P*tau*Sigma*P' + Omega, Q-P*pi)`

`M = tau*Sigma - tau*Sigma*P' * solve(P*tau*Sigma*P' + Omega, P*tau*Sigma)`

`posterior_predictive_covariance = Sigma + M`.

The implementation uses Cholesky solves, not explicit matrix inversion. It returns
the prior/posterior means, `posterior_mean_covariance=M` separately from predictive
return covariance, and the actual view-uncertainty matrix. `views` is an optional
matrix; no views recovers the equilibrium prior. `view_uncertainty` accepts a
positive diagonal vector or full positive-definite covariance matrix. If omitted,
it is the diagonal of `P*(tau*Sigma)*P'`. Zero uncertainty and degenerate views are
rejected rather than treated as exact observations. Market weights must be
nonnegative and sum to one; covariance must be positive definite.

This method supplies Bayesian estimates, not final constrained holdings. Its
outputs can be passed to `portfolio_optimize`. The views and their uncertainty are
researcher assertions; no forecasting skill or commercial data entitlement is
inferred.

## Hierarchical risk parity

`hrp` accepts a positive-definite covariance matrix. It forms correlation distance
`sqrt((1-rho)/2)`, performs single-link clustering on the pairwise distances,
extracts the dendrogram leaf order, then recursively bisects that order. Each
cluster's variance uses inverse-marginal-variance weights; capital is split
inversely to the left/right cluster variances. Outputs expose the weights,
`leaf_order`, and full `linkage` matrix along with portfolio variance/volatility.

This is the standard single-link/recursive-bisection HRP convention, not a
minimum-variance optimizer or an equal-component-risk solver. Dendrogram leaf
orientations and tied distances can affect recursive bisection; ties resolve by
input index. Permutation invariance is not claimed for all tied/ambiguous trees.

## Publication-aware multi-asset simulation

`multi_asset_backtest` accepts a `prices` matrix (time rows, asset columns) and a
`target_weights` row for every price close. A target row can be `null`, meaning no
new target. Weights are long-only and sum to at most one; the remainder is cash.
Each signal row has an `availability_indices` publication close, defaulting to
its own row. Availability cannot precede the signal row. A positive
`execution_lag`, default one, makes execution occur at publication index plus lag.
When several targets have become eligible, the most recently published target
wins; simultaneous publications use the greatest signal-row index.

The engine holds fractional shares and cash. Holdings drift with prices between
**distinct** target events, so a repeated price observation does not create a
free rebalance. At an execution, it solves the post-fee equity equation

`E_after + fee_rate * sum(abs(E_after*w_target - marked_holdings)) = E_before`

then assigns shares and residual cash. This avoids hidden cash borrowing or fees
calculated on inconsistent pre-/post-cost targets. Commission and slippage bps are
charged on gross traded notional as proportional fees. `liquidate_final=true`
explicitly closes holdings at the final observed close and charges exit fees.
Otherwise the final result is marked-to-market wealth with positions retained.

Outputs include equity/cash/asset-weight series, net returns, trade-level signal,
publication and execution indices, traded notionals, fees, turnover, aggregate
risk, and final equity. Asset initial prices must be positive. An explicitly zero
price is an absorbing total-loss delisting; a later positive value is rejected.
There is no missing-price interpolation. Total bankruptcy leaves subsequent
equity and weights at zero and subsequent returns at zero by convention, with
`bankrupt=true`. Initial cash is the only funding; cash interest is zero.

Publication constraints apply to the supplied **target signals**. They do not
establish historical publication rights/times for every price, security-master
record, or corporate action. The researcher supplies an aligned economically
consistent price or total-return-index panel. No calendar, dividend/split,
partial fill, market impact, borrow, leverage, order book, or volume/capacity model
is inferred. Explicit delisting scenarios are not a survivorship-free dataset.

## Validation and references

The portfolio test suite independently checks two-asset minimum variance,
active box/return constraints and infeasibility, regularization and nonconvergence,
one-asset Black-Litterman Bayesian updating and no-view limits, relative views,
single/two/four-asset HRP, share-accounting drift, post-fee cash conservation,
publication delays, future-prefix causality, terminal liquidation, and total-loss
delisting/no-resurrection behavior. Tests do not establish profitable performance
or independent model approval.

Formula/algorithm references checked during implementation:

- [PyPortfolioOpt Black-Litterman reference](https://pyportfolioopt.readthedocs.io/en/latest/BlackLitterman.html): prior, posterior expected returns, and predictive covariance conventions.
- [Walters, The Black-Litterman Model in Detail](https://par.cse.nsysu.edu.tw/resource/paper/2011/110615/The%20Black-Litterman%20Model%20in%20Detail.pdf): stable view-space posterior representation.
- [PyPortfolioOpt HRP reference](https://pyportfolioopt.readthedocs.io/en/latest/OtherOptimizers.html): single-link clustering and HRP allocation convention, with reference to López de Prado (2016).
- [HRP recursive-bisection reference](https://optimalportfolios.readthedocs.io/en/stable/hierarchical_risk_parity_and_cluster_budgets.html): independent cluster-variance/bisection interpretation.

These are original implementations, not copied library source. Local Meucci/Chan
references inform portfolio/cost/validation scope but do not substitute for tests.
