# Time-series estimation, forecasting, and diagnostics

QuantLab2 executes all time-series filtering, unit-root testing, mean-reversion calibration, conditional volatility modeling, and ARIMA/SARIMA forecasting inside the native C++20 engine (`quantlab-core.exe`). Four registered catalog methods (`kalman_filter`, `stationarity`, `ou_model` in `core/time_series_models.hpp`, plus `garch` in `core/statistical_models.hpp`) share strict JSON contracts across the CLI, SDK, API, and desktop workspace, while `stats_compute` (`core/stats_engine.hpp`) adds **Eigen 3.4 + Boost.Math 1.87** ARIMA, SARIMA, ACF/PACF, and Granger causality operations wired directly to **Research** canvas nodes.

A fitted latent state, stationary diagnostic, or conditional forecast is never an automatic investment thesis or trading rule; observation spacing, structural breaks, and point-in-time information availability remain explicit research controls.

## `kalman_filter`: Gaussian local-level filter and RTS smoother

The latent state follows a Gaussian random walk with process variance `Q`, observed through additive independent Gaussian measurement noise of variance `R`:

- `observations`: `1`–`100,000` finite values or JSON `null` entries (at least one non-null value required; `null` represents a missing measurement, never zero).
- `process_variance = 0.01`: nonnegative state innovation variance `Q`.
- `observation_variance = 1`: strictly positive measurement variance `R`.
- `initial_mean = 0`, `initial_variance = 1`: prior distribution for the **first state** prior to the first measurement (no process variance is added ahead of that first update).
- `smooth = false`: enables an optional retrospective Rauch–Tung–Striebel (RTS) backward smoothing pass.

At each observed timestamp, the filter records the predicted state and variance, innovation, innovation variance, standardized innovation, Kalman gain, and updated posterior state and variance, using the Joseph-form variance update to guarantee numerical nonnegativity. Missing observations carry the predicted state forward while continuing to accumulate process uncertainty across gaps. The returned Gaussian innovation log-likelihood sums over observed measurements only; `Q` and `R` are caller-supplied rather than estimated here.

Causal ordering is explicit: `predicted_states[t]` depends only on measurements strictly before `t`, whereas `filtered_states[t]` incorporates measurement `t` and becomes available only when that observation arrives. Next-step predicted state mean/variance and observation variance are reported separately. Setting `initial_variance = 0` is supported—a deterministic prior with `Q = 0` remains exact regardless of noisy subsequent readings.

When `smooth = true`, the scalar RTS backward pass computes `smoothed_states` and `smoothed_variances` using future observations, sets `smoother_uses_future = true`, and attaches an explicit warning against inserting smoothed outputs into causal historical features. At the final index, smoothed and filtered estimates coincide; earlier indices reflect reduced uncertainty from later observations.

References: [statsmodels local-level specification](https://www.statsmodels.org/stable/generated/statsmodels.tsa.statespace.structural.UnobservedComponents.html) and the [RTS smoothing equations, section 8.5](https://eden.dei.uc.pt/~tbohnert/math/ap-cp.pdf).

## `stationarity`: Augmented Dickey–Fuller unit-root test

`stationarity` regresses first differences against the lagged level, an intercept, an optional linear deterministic trend, and lagged first differences to test the unit-root null hypothesis against stationarity around the chosen deterministic component (constant-only and constant-plus-trend specifications follow distinct null distributions):

- `series`: `25`–`5,000` finite, equally spaced observations.
- `regression`: `"constant"` or `"trend"` (both include an intercept).
- `lags = 0`: fixed nonnegative lag count, or `"aic"` for automatic lag selection.
- `max_lags`: optional upper bound for AIC search (rejected if paired with a fixed numeric `lags` value).

At least `20` regression observations are always retained, and lag counts are constrained by sample length, maximum design width (`28`), and an operation budget; requests exceeding these caps fail immediately. Regression estimation uses column-scaled, column-pivoted Householder QR, forming the conventional ADF test statistic by dividing the lagged-level coefficient by its **IID OLS** standard error (substituting HAC standard errors would invalidate the tabulated ADF distribution).

Under `"aic"`, all candidate lag orders are evaluated over a common sample trimmed to the largest candidate lag using Gaussian OLS AIC (including the parameter-count penalty), and the selected lag is then refitted over all observations available at that order. Degenerate candidates are disqualified, and an unestimable final design raises an error instead of returning a spurious rejection.

Asymptotic p-values come from the MacKinnon (1994) **N = 1 ADF** response-surface approximation, while 1%, 5%, and 10% critical values use the MacKinnon (2010) finite-sample polynomial evaluated at the final regression observation count. Because asymptotic p-values and finite-sample critical values can diverge slightly near decision thresholds, `reject_unit_root_5pct` is evaluated against the finite-sample 5% critical value (ordinary normal or Student-t p-values are never used).

This is strictly a univariate test: its `N = 1` critical values are **invalid for residuals from an estimated cointegration regression**, and no cointegration claim is made. Deterministic specification, structural breaks, repeated hypothesis testing, short samples, heteroskedasticity, and unmodeled serial correlation all affect inference. Failing to reject does not prove a unit root, and rejecting a unit root does not prove a tradable spread.

References: [statsmodels ADF contract and references](https://www.statsmodels.org/stable/generated/statsmodels.tsa.stattools.adfuller.html) and [MacKinnon response-surface tables](https://github.com/statsmodels/statsmodels/blob/main/statsmodels/tsa/adfvalues.py). Regression, lag search, and polynomial evaluation are original C++20 implementations referencing the cited MacKinnon tables explicitly in `core/time_series_models.hpp`.

## `ou_model`: exact-transition Ornstein–Uhlenbeck calibration

`ou_model` takes `series` (`4`–`20,000` finite observations), `dt = 1` (positive equal observation spacing in caller-chosen time units), and `forecast_steps = 10` (`1`–`1,000` future intervals).

Conditioned on the initial value, discrete observations of a scalar Gaussian Ornstein–Uhlenbeck diffusion obey an exact AR(1) transition. The engine estimates that AR(1) transition with intercept via OLS and maximum-likelihood innovation variance (`SSE / transitions`), mapping discrete coefficients directly to continuous-time parameters through the exact exponential identity rather than an Euler approximation.

When the estimated AR(1) slope `phi` lies strictly inside `(0, 1)`, the output supplies positive mean-reversion speed (per `dt` unit), long-run mean, half-life (in `dt` units), diffusion volatility (level units per square root of `dt` unit), stationary variance, and multi-step conditional forecast means and variances (representing process uncertainty only, excluding parameter-estimation uncertainty).

Two explicit status flags separate discrete stationarity from continuous-time OU admissibility:

- `stationary_ar1`: true when `|phi| < 1`.
- `valid_ou`: true only when `0 < phi < 1` (a negative `phi` yields an oscillatory stationary discrete AR(1) process that cannot arise from a scalar continuous-time OU diffusion).

Whenever `valid_ou` is `false`, all continuous-time OU fields return `null` and OU forecast arrays are empty while the fitted AR(1) coefficients and residuals remain inspectable. Constant lagged series are rejected, zero-innovation fits set log-likelihood to `null` rather than infinity, and the reported IID slope standard error is descriptive—not a unit-root test. Finite-sample OU estimates carry well-known upward mean-reversion bias near a unit root and establish nothing about cointegration, jumps, regime stability, borrow costs, or transaction costs.

References: [Hansen/Aït-Sahalia exact OU discretization](https://home.uchicago.edu/lhansen/newchap0405.pdf) and [Aït-Sahalia and Mykland transition-law analysis](https://projecteuclid.org/journals/annals-of-statistics/volume-32/issue-5/Estimators-of-diffusions-with-randomly-spaced-discrete-observations--A/10.1214/009053604000000427.pdf).

## `garch`: conditional volatility dynamics

For time-varying return variance, QuantLab2 includes the registered `garch` method (`core/statistical_models.hpp`), implementing stationary Gaussian GARCH(1,1):

```text
return_t = mean + residual_t
h_t = omega + alpha * residual_(t-1)^2 + beta * h_(t-1)
```

With `fit = true` (requiring at least `30` returns, up to `5,000`), `garch` rescales residuals and runs three deterministic Nelder–Mead starts for Gaussian QMLE under `omega > 0`, `alpha, beta >= 0`, and `alpha + beta < 0.999`; with `fit = false`, it filters caller-supplied parameters directly. Step-1 forecasts incorporate the final realized squared residual and subsequent steps recurse toward unconditional variance. Because initialization and the default plug-in sample mean use the full sample, treat `garch` as a present-time conditional volatility model rather than a causal backtest filter. Full parameter limits, outputs, and references are documented in [STATISTICAL_MODELS.md](STATISTICAL_MODELS.md#conditional-volatility-garch).

## ARIMA and SARIMA forecasting (`stats_compute`)

Autoregressive integrated moving-average (`arima`) and multiplicative seasonal ARIMA (`sarima`) forecasting execute in native C++20 inside `core/stats_engine.hpp` (backed by **Eigen 3.4** and **Boost.Math 1.87**), invoked via `stats_compute` (`operation = "arima"` or `"sarima"`) and exposed directly as typed **Research** canvas nodes through `quantlab/stats_nodes.py`.

### Inputs and supported orders

| Parameter | ARIMA default | SARIMA default | Valid range |
|---|---:|---:|---|
| `x` (or `series` port) | required | required | `>= 4` finite observations |
| `p` (AR order) | `2` | `1` | `0`–`12` |
| `d` (regular differencing) | `1` | `1` | `0`–`2` |
| `q` (MA order) | `0` | `1` | `0`–`6` |
| `P` (seasonal AR order) | `0` (fixed) | `1` | `0`–`2` |
| `D` (seasonal differencing) | `0` (fixed) | `0` | `0`–`2` |
| `Q` (seasonal MA order) | `0` (fixed) | `1` | `0`–`2` |
| `seasonal_period` (`s`) | n/a | `5` | `2`–`366` |
| `horizon` | `10` | `10` | `1`–`252` |
| `intercept` | `true` | `true` | boolean |

For SARIMA models, the design matrix includes regular lags (`ar1..arp`, `ma1..maq`), seasonal lags (`sar1..sarP` at `j * s`, `sma1..smaQ` at `j * s`), and the explicit multiplicative cross-lag terms (`ar{i}_sar{j}` and `ma{i}_sma{j}` at lag `i + j * s`), deduplicating overlapping lag indices automatically.

### Estimation, forecasting, and honesty boundaries

1. **Differencing**: The engine applies regular differencing `d` times and seasonal differencing `D` times at lag `seasonal_period`, storing the terminal level anchors and seasonal tails needed to integrate forecasts back to original units.
2. **Conditional least squares (CSS)**: Estimation uses **conditional least squares** solved via Eigen `ColPivHouseholderQR`—explicitly **not** exact state-space maximum likelihood. Pure AR models (`q = 0` and `Q = 0`) solve in a single QR pass. When moving-average terms are present, initial residuals are seeded from an auxiliary long-AR regression (up to lag `min(max(max_lag, 10), min(n / 4, 24))`, falling back to demeaned differenced values on short samples) and refined iteratively for up to `12` CSS passes until the maximum coefficient change falls below `1e-8`.
3. **Forecasts and 95% intervals**: Multi-step forecasts iterate on the differenced series with future innovations set to `0` and integrate back through seasonal tails and regular levels; non-finite forecasts raise an explicit error asking to reduce orders or horizon. Forecast intervals (`ci95_lower`, `ci95_upper`) propagate the residual scale `sigma` through the undifferenced psi-weights (`±1.959963984540054 * sigma * sqrt(variance[h])`). As recorded verbatim in the response's `interval_note`, these intervals reflect conditional innovation variance only and ignore parameter-estimation uncertainty.
4. **Outputs**: Responses return `model` (e.g., `ARIMA(1,1,1)` or `SARIMA(0,0,0)(0,1,0)[5]`), `estimator` (`"conditional least squares"`), `interval_note`, all orders, `include_intercept`, `intercept`, `regression_coefficients`, `coefficient_names`, `ar_coefficients`, `ma_coefficients`, `residual_std`, `css_iterations`, `aic`, `bic`, `observations`, `fitted` (leading undefined points are `null` in raw JSON and filtered to finite values on typed Research canvas `Series` ports), `forecast`, `ci95_lower`, `ci95_upper`, and `engine` (`"C++20/Eigen+Boost.Math"`).

### Companion time-series diagnostics in `stats_compute`

Two additional native C++20 operations in `core/stats_engine.hpp` complement order selection and lead-lag analysis on the Research canvas:

- `acf_pacf`: computes sample autocorrelations up to `nlags` (default `min(20, n / 2)`), partial autocorrelations via Durbin–Levinson recursion, the `±1.96 / sqrt(n)` white-noise reference bound (`conf_bound`), and the Ljung–Box `Q` statistic with exact `boost::math::chi_squared(nlags)` p-value.
- `granger`: tests whether lagged `x` improves linear prediction of `y` over lagged `y` alone up to `max_lag` (`1`–`min(12, n / 4)`, default `2`) via restricted/unrestricted Eigen QR regressions and an exact `boost::math::fisher_f` p-value (`granger_causes_at_5pct`). Granger predictability is a linear lead-lag diagnostic, not causal identification.

## Validation

Ten dedicated unit tests verify hand-calculated Kalman updates, innovation log-likelihood, and RTS smoothing; causal filtered prefixes versus future-dependent smoothers; missing measurements and deterministic priors; ADF statistics against an independent normal-equation regression; MacKinnon finite-sample critical values and asymptotic p-values; common-sample AIC lag selection and refitting; stationary AR(1) and random-walk fixtures; exact OU conversion, forecasting, and `dt` scaling; and invalid-conversion or degenerate-input rejection.

In addition, `tests/test_v2_cpp_workbench.py` tests the Eigen 3.4 + Boost.Math 1.87 ARIMA and SARIMA implementation—including exact AR(1) geometric-decay parameter and forecast recovery, exact `SARIMA(0,0,0)(0,1,0)[5]` seasonal differencing forecasts, `ARIMA(1,1,1)` moving-average CSS convergence, and finite `Series` port wrapping. These checks establish numerical fidelity and contract compliance rather than out-of-sample forecasting skill on any specific market dataset.
