# QuantLab2 research manual

This manual defines the quantitative research methodology enforced across QuantLab2: how to formulate falsifiable hypotheses, prevent lookahead and publication-clock leakage, structure cross-sectional and time-series transformations, run statistically valid out-of-sample tests, and preserve reproducible evidence. For software controls see the [user manual](USER_MANUAL.md); for the eight bundled empirical studies see [case studies](CASE_STUDIES.md); for hands-on workflow exercises see the [tutorial workbook](TUTORIAL_WORKBOOK.md).

## 1. Research design and falsifiable hypotheses

Before inspecting any holdout sample, record the complete experimental specification in the **Project** tab:

- **Economic or statistical mechanism:** Why the predictor should relate to the target (for example, forced speculative crowding unwinds, behavioral anchoring near 52-week highs, or duration mechanics).
- **Eligible universe and date range:** Exact instrument identifiers, listing currency, and sample boundaries. Current index constituents are not a survivorship-free historical universe; document any constituent constraints explicitly.
- **Null baseline:** A minimal, honest benchmark (such as an autoregressive lagged return or contemporaneous rate control) that any proposed signal must beat on identical held-out targets.
- **Decision rule, timestamps, costs, and rejection threshold:** Precommit the evaluation metric (out-of-sample RMSE/MSE, Clark-West $p$-value, Information Coefficient, net Sharpe) and record every discarded trial alongside surviving specifications.

Separate three distinct verification layers:

| Verification layer | Question answered | What QuantLab2 enforces |
| --- | --- | --- |
| **Implementation** | Does the computation match its mathematical specification and replay identically? | Content-hashed inputs, frozen graph revisions, C++20 deterministic kernels, exact workflow replay |
| **Statistical** | Does unseen, properly aligned out-of-sample data reject the stated null hypothesis? | Chronological holdouts, Newey-West HAC standard errors, Clark-West nested tests, purged nested CV |
| **Economic** | Does the relationship survive realistic costs, liquidity, regime shifts, and decision-time availability? | Explicit transaction costs, lagged execution, split-year stability checks, strict `as_of` clock checks |

Exact computational replay establishes the first check only; a reproducible calculation does not prove statistical or economic edge.

## 2. Point-in-time clocks and leakage prevention

QuantLab2 tracks four distinct clocks and never invents a missing timestamp:

1. **`event_time` (observation time):** When the underlying market or economic event occurred (for example, a trading session close, week anchor, or survey period).
2. **`available_at` (publication time):** When the figure first became publicly observable to a decision-maker; if a vendor archive lacks release logs, this field stays explicitly unknown.
3. **`retrieved_at` / `fetched_at` (download time):** When QuantLab2 locally fetched the record (`retrieved_at` on individual feature rows, `fetched_at` on the dataset snapshot receipt).
4. **`known_from` (assertion clock):** When a user-curated label or metadata assertion was recorded as known.

When historical feeds lack verified original publication timestamps (common in revised macroeconomic series, reanalysis weather grids, and adjusted price tables), `available_at` remains explicitly **unknown**. QuantLab2 never invents or backdates missing publication clocks.

![Native model field and clock mapping in a multi-source workflow](images/workflow-native-mapping.png)

Research-bound native models support two explicit clock modes:

- **`strict` mode (point-in-time):** Requires `available_at <= decision_time` for every feature and requires `label_end <= holdout_start` for every training target. Observations with unknown or post-decision availability are rejected visibly rather than silently forward-filled.
- **`retrospective` mode (descriptive / historical):** Permitted for descriptive analysis and retrospective evaluation when revised historical datasets lack vintage publication logs. Retrospective outputs are clearly labelled and cannot be represented as point-in-time trading backtests.

![Intentional rejection of observations with unknown feature publication time in strict mode](images/workflow-failure.png)

## 3. Data alignment, transformations and cross-sectional scaling

### Exact joins vs. availability joins

- **`observation_join` (Match observation date):** Joins tables on an exact observation key (`event_time`) without filling missing dates or asserting historical availability.
- **`asof_join` (Time-aware as-of join):** Matches each decision timestamp only against records whose `available_at` clock is strictly at or before the decision cutoff.

### Leakage-free feature engineering

- **Lagged rolling features:** Always lag rolling means, standard deviations, and z-scores by at least one observation (`lag >= 1`) so target-period observations never enter feature standardization.
- **Cross-sectional standardization:** On multi-asset panels (such as a 30-stock equity cross-section), standardize each continuous indicator across active assets on day $t$ using *only* day-$t$ values. This removes time-varying market-wide volatility drift without introducing future-sample statistics.
- **Equal-weight targets:** Subtracting the equal-weight cross-sectional mean return on each rebalance date strips out the common equal-weight market move (equivalent to imposing a unit beta of `1` against the cross-section rather than estimating a noisy rolling regression beta).
- **Continuous vs. discretized signals:** Collapsing continuous technical indicators into binary `±1` threshold triggers discards magnitude, volatility scale, and cross-sectional rank. Prefer continuous volatility-scaled ratios unless a step threshold is the explicit hypothesis under test.

## 4. Out-of-sample evaluation and Clark-West hypothesis testing

### Frozen-coefficient holdout comparison

In a chronological holdout test, the baseline model and augmented model are estimated strictly on training rows whose `label_end` matures before the first holdout date. Frozen coefficients are then scored unchanged on the untouched holdout sample (`forecast_comparison`), reporting:

- **Holdout RMSE & MSE** on identical targets for baseline and augmented models.
- **Out-of-Sample $R^2$ versus the baseline:** $R^2_{\text{OOS}} = 1 - \text{MSE}_{\text{aug}} / \text{MSE}_{\text{base}}$, measuring relative error reduction over the baseline—which by itself does not prove the forecast is accurate on a standalone basis.
- **Standalone skill versus a zero forecast:** $1 - \text{MSE} / \text{mean}(y^2)$ for each model, comparing forecasts directly against a natural "no change" zero benchmark.
- **Standalone skill versus the holdout mean:** $1 - \text{MSE} / \text{mean}((y-\bar y)^2)$, a diagnostic comparison against the holdout sample's own average (which is unknown ex ante).
- **Information Coefficient (IC):** Pearson and Spearman correlation between frozen predictions and realized holdout outcomes, reported for both models whenever variance is nonzero.
- **Directional accuracy:** Sign agreement rate between predicted and realized outcomes (used as a secondary diagnostic rather than overriding prespecified MSE/RMSE tests, since rates near 50% carry no directional edge).

### Why Clark-West (2007) is required for nested models

When an augmented model nests the baseline (for example, adding predictors to a lagged-return baseline), the augmented model estimates extra parameters that are zero under the null hypothesis. Estimation noise inflates the augmented model's sample MSPE even when both models are identical in population, biasing ordinary Diebold-Mariano MSE tests against rejecting a false null.

The **Clark-West (2007)** adjustment accounts for this estimation-noise term:

$$f_t = (y_t - \hat{y}_{1,t})^2 - \left[(y_t - \hat{y}_{2,t})^2 - (\hat{y}_{1,t} - \hat{y}_{2,t})^2\right]$$

QuantLab2's C++20 `forecast_comparison` computes Newey-West HAC standard errors on $f_t$ (with lag length matched to label overlap, e.g., `hac_lags = 4` for weekly 4-week overlapping returns) and sets `edge_supported = true` only when the augmented model has lower holdout MSE, the augmented Pearson correlation with the outcome is positive, and the Clark-West one-sided p-value is at or below the prespecified alpha.

## 5. Purged nested walk-forward cross-validation

A single train/holdout split can still reflect one lucky regime. QuantLab2's C++20 `nested_research` engine implements **chronological purged nested walk-forward cross-validation**:

1. **Outer chronological folds:** Expanding or rolling training windows score strictly subsequent out-of-sample test windows.
2. **Purge & embargo gap:** Any training row whose label maturity (`label_end`) overlaps the start of the test window is purged from training so multi-period overlapping returns cannot leak across fold boundaries.
3. **Inner hyperparameter selection:** Ridge regularization penalties ($\alpha$) are chosen strictly inside each outer training fold using inner chronological splits—never tuned on the outer test fold.
4. **Strict non-overlapping check:** For multi-period horizons (such as 60-day equity returns), pair overlapping monthly rebalances with a strictly non-overlapping companion sample (`step = horizon`) to verify that statistical significance is not an artifact of overlapping observations.

## 6. Negative controls, ablations and human text review

### Ablations and negative controls

Never accept a complex signal without testing simpler controls on the exact same sample:

- **Sign/segregation ablations:** When testing directional news or text polarity, run an unsegregated volume/keyword-count control on the identical corpus and dates to confirm directional polarity—not headline volume—produces the forecast gain (see Chapter 4 of [case studies](CASE_STUDIES.md)).
- **Contemporaneous vs. predictive separation:** Keep same-session attribution fits (such as yield changes vs. same-day bond ETF returns) strictly separate from next-session forecasting graphs (see Chapter 2 of [case studies](CASE_STUDIES.md)).
- **Retaining failed experiments:** Log negative results honestly rather than scanning alternative lags, windows, or sub-periods until a holdout turns positive.

### Human-in-the-loop text evidence review

Literal keyword counts are deterministic text features, not calibrated financial sentiment or causal policy shocks. When extracting numeric spans from filings, central-bank statements, or news articles (`text_features`), QuantLab2 enforces an explicit two-stage preview-and-publish contract:

1. **Preview:** Extracts exact document spans, context sentences, and candidate numbers without publishing.
2. **Human review & publish:** You explicitly confirm feature names, units, range bounds (for example, confirming `"0 to 1/4 percent"` means `0.25 percent`, not `4 percent`), and entity/date assignments. Publication binds the exact preview hash so a refreshed feed can never auto-approve unseen text.

![Federal Reserve fractional-rate passage with numeric candidate](images/study-tlt-news-source.jpg)

![Reviewed 0.25 percent upper range with unassigned entity and date evidence](images/study-tlt-news.jpg)

## 7. Multi-asset instrument contracts, risk and backtesting

QuantLab2 maintains explicit instrument conventions across asset classes—connecting a price table does not turn equity closes into option quotes, yield curves, or futures rolls:

| Asset class | Contract & data checks required before empirical claims |
| --- | --- |
| **Equities & ETFs** | Distinguish raw vs. split/dividend-adjusted prices; verify listing currency and survivorship scope |
| **Options** | Record exact contract ID, expiry, strike, put/call, American vs. European exercise, and quote timestamp |
| **Foreign Exchange** | Preserve explicit quote direction (e.g., CAD per USD), indicative vs. executable basis, and exact FX arithmetic $r_{\text{CAD}} = r_{\text{USD}} + r_{\text{FX}} + r_{\text{USD}} r_{\text{FX}}$ |
| **Futures** | Track contract-specific expiry, multiplier, tick size, margin, and roll calendar; avoid unadjusted stitched charts |
| **Fixed Income & Rates** | Reconstruct actual coupon schedules, day-count conventions, settlement accrued interest, and curve fixing calendars |

For strategy simulations (`backtest`, `multi_asset_backtest`, `execution_backtest`), enforce lagged signal availability (`signal_lag >= 1`), explicit proportional/fixed transaction costs, slippage assumptions, and training-only covariance estimation.

## 8. Archival lineage, reproducibility and exports

Every graph save, dataset snapshot, model run, plot, and custom-node execution is sealed by SHA-256 content hashes in the local SQLite and content-addressed blob store:

- **Immutable revisions:** Editing a node or wire creates a new draft revision; prior saved runs remain visibly tagged with their original graph revision hash.
- **Cold replay (`Reproduce`):** Re-executes deterministic preparations, C++20 models, and custom nodes against frozen retained snapshots without making network calls and verifies exact output hash agreement.
- **Project packaging:** Link datasets, graph revisions, experiment receipts, and plots into a **Project** to compare trials side by side, generate structured reports, or export verified rule specifications and signal packages. See [limitations](LIMITATIONS.md) for the exact boundaries of verified scope.
