# Nested research, execution accounting and full portfolio revaluation

These C++ methods close specific research and simulation gaps. They do not certify a strategy for production trading. The method catalog in `data/methods/protocols.json` exposes the same contracts to the CLI, API and dashboard; each method can run through `quantlab.native.run` and produce an archived research run.

## `nested_research`: an automated predictive research experiment

The input is a chronological `features[observation][feature]` matrix and a matching `targets` vector. No predictor is inferred from its name or filled with future values. This method fits ridge regression, selects regularization automatically on earlier validation outcomes, refits and predicts successive untouched outer windows.

The ridge objective is sum of squared residuals plus `alpha * sum(beta_standardized**2)` with an unpenalized intercept. Each fit calculates its own population means and standard deviations from its eligible training rows. A constant feature uses scale one. The augmented system `[X_standardized; sqrt(alpha) I]` is solved with Householder QR; the method does not invert normal equations. It returns coefficients in original feature units, preprocessing statistics and a QR diagonal ratio. Positive regularization is required. Extreme ill-conditioning raises an explicit error or disqualifies an inner candidate.

For each outer window:

1. Take the immediately preceding `outer_train_size` raw observations. Split that window into successive forward inner validation blocks; the first block supplies initial training history.
2. Fit each value in `ridge_alphas` on each usable inner split. Means, scales and regression parameters are fitted separately on that split's training rows.
3. Pool validation squared errors across usable inner splits and choose the smallest MSE. Sorted smaller alpha wins an absolute MSE tie within `1e-15`. Every candidate, validation count, per-fold score, preprocessing fit and numerical failure is retained. An unusable split is flagged in the split log; a candidate needs at least one usable split and no failed fitted split. No eligible candidate is an error.
4. Refit the selected alpha on the eligible outer training rows. Predict the next `outer_test_size` observations once. Outer windows are contiguous and non-overlapping; training windows roll. Later folds may use earlier outer outcomes once those outcomes have matured, as in a sequential retraining process.

`label_end[i]` is the inclusive information endpoint for observation `i`'s target, measured in row indices. It defaults to `i + 1`, suitable only when that is the true target horizon. A training row is eligible only when its label ends **strictly before** the validation or outer-test start minus `gap`. Thus touching endpoints are purged. Inner validation targets must also mature strictly before the outer test start minus `gap`; this prevents hyperparameter selection from seeing outer-period outcomes. Raw split boundaries and exclusive information cutoffs are in the output.

`feature_available_indices[i]` defaults to `i`. A feature vector available after its observation row is excluded from training, validation and prediction. If a released feature is meant to be used later, the caller must align it to the later decision row explicitly. The method cannot detect a feature column already contaminated by a whole-sample transform or revised historical data.

Outer targets are scored only if `label_end[i] < len(features)`. Unmatured targets can receive predictions but do not enter the reported MSE, MAE or R-squared. `predictions` contains null before the first outer test and for unavailable feature rows. `evaluated_indices` lists exactly the scored observations. The last partial outer test is supported.

The default windows are 120 training observations, 30 outer test observations and three inner splits, with alphas `[0.01, 0.1, 1]`. Supply larger windows for larger feature sets or long label horizons. Limits include 16 features, 20 candidate alphas, 100 outer folds and an explicit operation budget. Limits are errors, not silent truncation.

This is a target-prediction protocol. It reports no Sharpe, return or automatic trading-profit claim. To assess a forecast strategy, define the forecast-to-position rule and its publication timestamps, then pass the resulting targets to an execution simulation. Feature engineering, the full set of experiments attempted, point-in-time universe membership, cross-entity leakage and economic interpretation remain separate research controls. The existing `walk_forward` SMA selector remains a separate simpler model; this method does not relabel its training performance as inner validation.

## `execution_backtest`: explicit shares, cash and executable capacity

The required arrays are `prices[bar][asset]`, `volumes[bar][asset]` in shares and `target_weights[bar]`. A target row is either an asset-weight vector or null. Null means no new order; it does not rebalance daily. Weights are long-only, each within `[0,1]`, and their sum cannot exceed one. Holdings are fractional shares and cash cannot be borrowed. All prices, cashflows and initial cash must use compatible currency and split conventions.

Signals become eligible at `availability_indices[i] + execution_lag`, with default availability `i` and a strictly positive lag (default one). The latest published eligible target supersedes unfinished orders. At activation, target weights are converted to desired shares using current pre-trade equity and current supplied mid prices. Those share orders carry unchanged until filled, canceled by a newer target, or split-adjusted. This distinguishes a slowly executing order from daily target-weight rebalancing.

For each bar after the initial row:

1. Accrue `cash_return_per_period` on opening cash. Apply splits to held and desired shares. Pay the supplied `dividends` amount per post-split held share. The dividend row represents its modeled cash-payment bar, rather than an inferred exchange-calendar ex-date.
2. Mark positions using supplied prices and activate newly published targets.
3. Block fills for a false `tradable` mask, `quote_age > max_quote_age`, zero volume or zero price. No missing price is silently filled. Supply a valid mark plus the mask for an untradable asset. Stale supplied marks continue to value held positions and are counted.
4. Sell up to the open order, available holdings and `max_participation * volume`. Then proportionally scale proposed buys together to available cash, including nonlinear trading costs. A common bisection scaling factor avoids consuming the buy budget in asset-column order.
5. Save the cash/share/equity ledger, open orders, returns, fills and action events.

For an absolute fill `q`, price `P`, realized bar volume `V` and supplied fractional `daily_volatility` sigma:

```
commission = q * P * commission_bps / 10000
spread     = q * P * spread_bps / 20000
impact     = q * P * impact_coefficient * sigma * sqrt(q / V)
```

`spread_bps` is the full spread, so a single fill pays half. Cost is charged on actual executed shares rather than full desired weights. Spread and impact worsen a buy/sell effective price; commission is separate. Excessive costs that imply a nonpositive sell price are rejected. The coefficient and sigma are user inputs, not a fitted institutional transaction-cost model. The square-root size relationship is a practical phenomenological assumption whose coefficient and domain require instrument-specific validation.

`price_basis="raw"` permits explicit `split_ratios` and `dividends` arrays. `price_basis="adjusted"` rejects either action array to prevent applying the same adjustment twice. First-row actions are disallowed because the simulation starts with cash. A zero-price total-loss delisting is absorbing. A later recovery or reinstatement requires a different explicit model; it is not fabricated here.

`liquidate_final=true` submits zero desired holdings on the final bar. This respects liquidity and fill masks; it may leave shares. `terminal_liquidation_complete` states the result. No implicit terminal liquidation cost or forced fill is inserted.

Defaults are 10% participation, one basis point commission, five basis points full spread and impact coefficient 0.1 with 2% supplied daily volatility. These are hypothetical template parameters, not market observations or recommended estimates. This is a **daily-bar retrospective simulation**: its capacity uses realized bar volume, rather than a forecast of volume available to a live order. It has no permanent impact, queue priority, random fill probability, endogenous volume, short borrow, securities financing or limit-order book. Risk summaries inherit the specified `periods_per_year` (default 252) and confidence. Calibrate and stress costs, availability and capacity before economic interpretation.

## `portfolio_revalue`: full model repricing under explicit shocks

Supply `positions=[{"model": ..., "params": {...}, "quantity": ...}]` and `scenarios=[{"name": ..., "shocks": {...}}]`. The supported model IDs are `pricing`, `heston`, `option_models`, `bond`, `swap` and `credit_survival`. Quantities multiply each model's own unit/notional valuation. Negative quantities are permitted. Nested instrument parameter names are validated against their model contracts; unknown models, position fields and shock names are errors.

The method values every position at baseline and again under each scenario. It returns per-position values/PnL and portfolio values/PnL; this is full repricing rather than a delta-gamma approximation. Relative PnL is null for a zero-net-value baseline. Heston numerical nonacceptance propagates through `converged`; no accepted value is silently substituted.

Supported scenario keys and their units:

| Shock | Effect |
|---|---|
| `spot_relative` | Multiply supplied equity spot or forward by `1 + shock`; must exceed -1. |
| `rate_shift` | Add to continuously compounded flat equity/credit rates. Multiply supplied discount factors by `exp(-shift * time)`. Jointly shift swap projection curves. For forward options, shift discounting while the supplied forward is independently shocked. |
| `volatility_shift` | Add to BSM/Black relative volatility or Bachelier absolute normal volatility, in that model's existing units. For Heston add to square roots of initial and long-run variances and square the results; leave volatility of variance unchanged. Negative resulting volatilities are rejected. |
| `hazard_multiplier` | Multiply credit hazard rates by a nonnegative scalar. |

Global spot/volatility shocks leave pure bond/swap/credit instruments unchanged; hazard multipliers leave non-credit models unchanged. This supports mixed portfolios without inventing exposure to irrelevant factors. All positions must already use the same currency. Scenarios are instantaneous; there is no time roll, FX translation, scenario probability, funding, collateral/netting, closeout or XVA. Repricing budget limits are 200 positions, 100 scenarios, 5,000 position-scenarios and 100 Heston instrument-valuations including baseline.

## Validation evidence

`tests/test_protocol_models.py` contains 23 tests covering an independent one-feature ridge solution, collinear/constant features, candidate score aggregation and selection, train-only transforms, purged information endpoints, unavailable features, immature labels and future-data perturbations. Execution checks independently reconcile cash plus shares to equity, actual-fill costs, volume caps, partial-order cancellation/carry, asset-column symmetry, published signal lag, blocked fills, split/dividend cashflows, cash interest, total loss and incomplete terminal liquidation. Repricing checks use an independent BSM formula, explicit discounted bond cashflows, credit stress direction and offsetting positions.

Run the normal suite after rebuilding the integrated engine:

```
python -m unittest discover -s tests -p test_protocol_models.py -v
```

An optional `QUANTLAB_PROTOCOL_ENGINE` environment variable selects an isolated test executable for development. The tests exercise real C++ responses; there is no Python numerical fallback. Passing these checks establishes the tested numerical/accounting invariants, not live execution, calibrated transaction costs, real-time data entitlements or strategy profitability.

## Method references

- [scikit-learn Ridge objective](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.Ridge.html): the stated penalized least-squares objective. This implementation uses native C++ augmented QR and does not depend on scikit-learn.
- [Preprocessing and data leakage](https://scikit-learn.org/stable/common_pitfalls.html): why fitting preprocessing only on training observations matters.
- [Nested versus non-nested model selection](https://scikit-learn.org/0.22/auto_examples/model_selection/plot_nested_cross_validation_iris.html): inner selection and outer evaluation are distinct operations. Chronological label-end purging is an additional explicit rule in this implementation.
- [CME discussion of liquidity and square-root impact](https://www.cmegroup.com/articles/2025/reassessing-liquidity-beyond-order-book-depth.hideRightRail.hideHeader.hideSubnav.hideFooter.hideAddThisExt.html): motivation and practical limits of size/volatility impact approximations. The formula above is a declared simulation assumption and is not claimed as a venue-certified execution rule.
- [Deutsche Bank trading-cost-model paper](https://static.autobahn.db.com/microSite/docs/DBTradingCostModels-v1.1.pdf): background on normalized size, volatility and participation in transaction-cost modeling.
