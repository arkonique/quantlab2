# Nested research, execution accounting, and full portfolio revaluation

The three native C++20 methods documented here (`core/protocol_models.hpp`, executing in `quantlab-core.exe`) close specific predictive-validation, execution-accounting, and scenario-repricing gaps without certifying any strategy for live trading. Their schemas live in `data/methods/protocols.json` and are shared across the CLI, SDK, authenticated API, and desktop workspace; every method can be called directly through `quantlab.native.run` and produces an archived, replayable experiment receipt.

## `nested_research`: purged nested predictive validation

`nested_research` runs a chronological ridge-regression protocol over a `features[observation][feature]` matrix and matching `targets` vector. No predictor is inferred from column names or backfilled with future information: for each outer window, the method selects ridge regularization strictly on earlier inner validation blocks, refits on eligible outer training rows, and predicts untouched forward outer windows.

The penalized objective minimizes the sum of squared residuals plus `alpha * sum(beta_standardized**2)` with an unpenalized intercept. Each fit computes its own population feature means and standard deviations strictly from its eligible training rows (holding constant features at scale `1`) and solves the augmented system `[X_standardized; sqrt(alpha) I]` via Householder QR instead of forming normal equations. Outputs map coefficients back into original feature units alongside preprocessing statistics and the QR diagonal ratio. Regularization `alpha` must be strictly positive; severe ill-conditioning either disqualifies an inner candidate or raises an explicit error.

Each rolling outer fold executes four steps:

1. Take the preceding `outer_train_size` raw observations and partition them into consecutive forward inner validation blocks, reserving the first block as initial inner training history.
2. Evaluate every value in `ridge_alphas` across each usable inner split, refitting feature means, standard deviations, and ridge coefficients inside each split's training rows alone.
3. Pool validation squared errors across usable inner splits and choose the lowest MSE, breaking absolute MSE ties within `1e-15` in favor of the smaller sorted `alpha`. Every candidate's per-fold scores, validation counts, preprocessing fits, and numerical failures remain in the log; an eligible candidate must have at least one usable split and zero failed fitted splits, and zero eligible candidates raises an error.
4. Refit the chosen `alpha` on all eligible outer training rows and predict the next `outer_test_size` observations once. Outer test windows are contiguous and non-overlapping as training windows roll forward; subsequent folds may incorporate earlier outer targets only once those targets have matured.

Information-timing leakage is controlled through two explicit index arrays:

- `label_end[i]` marks the inclusive row index at which target `i` becomes fully known (defaulting to `i + 1`, which is valid only for single-step horizons). A training row is eligible only if its `label_end` falls **strictly before** the validation or outer-test start minus `gap`, purging touching endpoints automatically. Inner validation targets must likewise mature strictly before the outer-test start minus `gap` so hyperparameter selection never peeks at outer-period outcomes. Raw boundaries and exclusive information cutoffs are recorded in the response.
- `feature_available_indices[i]` defaults to `i`. Any feature row whose availability index exceeds its observation row is excluded from training, validation, and prediction—callers intending to act on delayed releases must align them explicitly to the later decision row. Note that this check cannot detect feature columns already contaminated upstream by whole-sample normalization or unversioned historical revisions.

Outer predictions are scored only where `label_end[i] < len(features)`: immature tail targets still receive predictions in `predictions` but are excluded from reported MSE, MAE, and R². `predictions` holds `null` prior to the first outer test and on unavailable feature rows, `evaluated_indices` lists the exact scored rows, and shorter final outer windows are supported cleanly.

Defaults are `outer_train_size = 120`, `outer_test_size = 30`, three inner splits, and `ridge_alphas = [0.01, 0.1, 1]`. Hard limits cap requests at `16` features, `20` candidate alphas, `100` outer folds, and an explicit operation budget, failing loudly rather than truncating inputs. Because `nested_research` is purely a target-prediction protocol, it emits no Sharpe ratio or trading-profit claim: turning forecasts into an economic strategy requires defining an explicit forecast-to-position rule with publication timestamps and evaluating it through an execution simulator. Feature design, total experiments attempted, point-in-time universe construction, and cross-entity leakage remain separate research responsibilities. The simpler `walk_forward` SMA selector remains independent and never relabels in-sample training scores as inner validation.

## `execution_backtest`: explicit shares, cash, and capacity constraints

`execution_backtest` replays a long-only cash-and-share portfolio over `prices[bar][asset]`, share `volumes[bar][asset]`, and `target_weights[bar]`. Each entry in `target_weights` is either a long-only asset-weight vector (each weight in `[0, 1]`, summing to at most `1`) or `null` (indicating no new order rather than daily rebalancing). Shares may be fractional, cash cannot go negative, and all prices, corporate-action cashflows, and initial cash must share consistent currency and split conventions.

A target published on bar `i` activates at `availability_indices[i] + execution_lag`, where availability defaults to `i` and `execution_lag` must be strictly positive (default `1`). Whenever a newer eligible target activates, it replaces any open unfilled orders. Upon activation, target weights translate into desired share counts using pre-trade equity and current supplied mid prices, and those desired share orders persist unchanged across bars until filled, split-adjusted, or superseded—cleanly separating multi-day partial fills from daily target-weight resets.

Every bar after the initial row follows a deterministic five-step ledger cycle:

1. Accrue `cash_return_per_period` on opening cash, apply any `split_ratios` to both held and desired shares, and credit `dividends` per post-split held share (representing the modeled cash-payment bar rather than an inferred exchange ex-date).
2. Mark holdings at current supplied prices and activate any newly eligible target weights.
3. Block fills whenever `tradable` is `false`, `quote_age > max_quote_age`, volume is zero, or price is zero. Missing prices are never forward-filled—supply an explicit mark together with `tradable = false` for halted assets. Stale supplied marks still value open holdings and are counted explicitly.
4. Execute sells up to open sell orders, available shares, and `max_participation * volume`. Then scale all proposed buys together via a common bisection factor so total buy cost (including nonlinear impact) fits within available cash without favoring assets by column order.
5. Record the cash, share, and equity ledger alongside open orders, returns, fills, and corporate-action events.

For executed share quantity `q = |fill|`, bar price `P`, realized bar volume `V`, and caller-supplied fractional `daily_volatility` (`sigma`), per-fill trading costs are:

```text
commission = q * P * commission_bps / 10000
spread     = q * P * spread_bps / 20000
impact     = q * P * impact_coefficient * sigma * sqrt(q / V)
```

Because `spread_bps` quotes the full bid/ask spread, each one-way fill pays half; costs apply solely to actually executed shares rather than unexecuted target weights. Spread and market impact worsen effective execution price while commission is deducted separately, and excessive costs that imply a nonpositive effective sell price are rejected. Both `impact_coefficient` and `sigma` are declared caller assumptions rather than a fitted institutional transaction-cost model, so the phenomenological square-root impact rule requires instrument-specific calibration and stress testing.

Setting `price_basis = "raw"` enables explicit `split_ratios` and `dividends` arrays, whereas `price_basis = "adjusted"` rejects both arrays to prevent double-adjusting returns. Corporate actions on the initial bar are disallowed since the portfolio starts in cash. A zero-price delisting is treated as an absorbing total loss rather than fabricating recovery mechanics. Enabling `liquidate_final = true` submits zero target holdings on the final bar while still respecting liquidity and tradability constraints, reporting `terminal_liquidation_complete` honestly without forcing illegal fills or inventing liquidation charges.

Template defaults (`10%` participation, `1` bps commission, `5` bps full spread, `0.1` impact coefficient, `2%` daily volatility, `periods_per_year = 252`) are illustrative placeholders, not market observations. Because capacity uses realized daily bar volume retrospectively, this simulator does not model permanent impact, limit-order-book queue priority, stochastic fills, endogenous volume response, short borrow, or financing costs.

## `portfolio_revalue`: full model repricing under explicit shocks

`portfolio_revalue` performs full instrument-level revaluation across `positions = [{"model": ..., "params": {...}, "quantity": ...}]` and `scenarios = [{"name": ..., "shocks": {...}}]`. Supported models are `pricing`, `heston`, `option_models`, `bond`, `swap`, and `credit_survival`. Quantities scale each model's unit or notional valuation (negative quantities represent short positions), nested instrument payloads are strictly validated against their native contracts, and unknown models, position keys, or shock names fail closed.

Every position is priced at baseline and re-evaluated under every scenario to return per-position and portfolio-level values and P&L—true full revaluation rather than a Taylor-series delta-gamma approximation. Relative P&L returns `null` when baseline net portfolio value is zero, and any Heston numerical nonconvergence propagates directly into `converged` without substituting an unaccepted price.

| Shock key | Applied transformation |
|---|---|
| `spot_relative` | Multiplies equity spot or option forward by `1 + shock` (must exceed `-1`). |
| `rate_shift` | Adds directly to flat continuous equity/credit rates, multiplies supplied discount factors by `exp(-shift * time)`, and shifts swap projection curves jointly. For forward options, shifts discounting while `spot_relative` shocks the supplied forward independently. |
| `volatility_shift` | Adds to BSM/Black lognormal volatility or Bachelier normal volatility in that model's native units. For Heston, adds to `sqrt(initial_variance)` and `sqrt(theta)` and squares both while leaving `vol_of_vol` unchanged. Negative resulting volatilities are rejected. |
| `hazard_multiplier` | Multiplies credit hazard rates by a nonnegative scalar. |

Irrelevant shocks leave unaffected asset classes untouched—equity spot and volatility shocks leave pure bonds, swaps, and credit instruments invariant, while hazard multipliers do not alter non-credit models—allowing mixed-book stress tests without inventing spurious cross-exposures. All positions must already be denominated in a single currency, and scenarios represent instantaneous shifts with no time roll, FX conversion, scenario probabilities, funding, collateral/netting, closeout rules, or XVA. Resource caps limit requests to `200` positions, `100` scenarios, `5,000` position-scenario evaluations, and `100` total Heston valuations including baseline.

## Validation evidence

`tests/test_protocol_models.py` runs 23 automated checks against the native C++20 engine (with no Python numerical fallback):

- **Nested research**: analytical one-feature ridge agreement, collinear and constant features, inner score aggregation and tie-breaking, training-only standardization, purged label endpoints, unavailable feature exclusion, immature target handling, and future-data perturbation invariance.
- **Execution backtest**: independent cash-plus-shares equity reconciliation, fill-based cost accounting, participation caps, partial-fill carry and superseding cancellation, asset-column buy-scaling symmetry, signal publication lag, blocked/stale fills, split and dividend cashflows, cash interest, absorbing total loss, and incomplete terminal liquidation.
- **Portfolio revaluation**: independent Black–Scholes verification, discounted bond cashflow repricing, credit-stress monotonicity, and offsetting long/short cancellation.

Run the suite after rebuilding `quantlab-core.exe`:

```powershell
python -m unittest discover -s tests -p test_protocol_models.py -v
```

During development, `QUANTLAB_PROTOCOL_ENGINE` can point the test harness at an isolated native binary. Passing these tests establishes numerical and accounting invariants rather than live execution fidelity, calibrated transaction costs, market-data entitlements, or strategy profitability.

## References

- [scikit-learn Ridge objective](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.Ridge.html): penalized least-squares objective (implemented natively in C++20 augmented QR without depending on scikit-learn).
- [Preprocessing and data leakage](https://scikit-learn.org/stable/common_pitfalls.html): training-only preprocessing isolation.
- [Nested versus non-nested model selection](https://scikit-learn.org/0.22/auto_examples/model_selection/plot_nested_cross_validation_iris.html): separation of inner hyperparameter selection from outer evaluation, extended here with explicit chronological label-end purging.
- [CME discussion of liquidity and square-root impact](https://www.cmegroup.com/articles/2025/reassessing-liquidity-beyond-order-book-depth.hideRightRail.hideHeader.hideSubnav.hideFooter.hideAddThisExt.html): background and limitations of square-root participation impact approximations.
- [Deutsche Bank trading-cost-model paper](https://static.autobahn.db.com/microSite/docs/DBTradingCostModels-v1.1.pdf): normalized trade size, volatility, and participation in transaction-cost modeling.
