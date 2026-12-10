# Statistical and risk models

All statistical, econometric, covariance, volatility, and portfolio-loss estimators in QuantLab2 execute inside the standalone native C++20 engine (`quantlab-core.exe`), combining self-contained numerical routines (`core/statistical_models.hpp`) with an Eigen 3.4 and standalone Boost.Math 1.87 statistics engine (`core/stats_engine.hpp`). None of the methods in this document relies on Python statistical libraries or external linear-programming solvers; across the entire 60-method registry, only `cvar_optimize` and `convex_calibrate` invoke pinned native C++ HiGHS through the separate SciPy solver adapter.

Every estimator assumes properly aligned observations. Passing a return or factor matrix does not verify point-in-time data availability, exchange-calendar alignment, or investable universe membership. Unless a field states otherwise, numerical outputs are expressed per observation period.

## Multifactor regression: `factor_model`

Registered in `data/methods/statistics.json` (`core/statistical_models.hpp`), `factor_model` runs linear regression with Newey–West heteroskedasticity- and autocorrelation-consistent (HAC) inference:

- `factors`: rectangular time-by-factor matrix (`3`–`20,000` rows, `1`–`32` factors).
- `y`: matching response vector of equal row length.
- `intercept = true`: prepends a constant column when enabled.
- `hac_lags = 0`: Bartlett kernel bandwidth (`0` produces heteroskedasticity-robust White covariance rather than IID errors; capped at `1,000` and bounded by sample length).
- `small_sample = true`: scales robust covariance by `n / (n - k)`.

Internally, the design columns are scaled by their Euclidean norms and solved via column-pivoted Householder QR, rejecting zero columns and rank-deficient or severely ill-conditioned matrices before transforming coefficients and covariance back to the original feature units and ordering. The reported scaled QR diagonal ratio acts as a numerical conditioning diagnostic rather than an exact matrix condition number.

Coefficient covariance forms the Bartlett-weighted Newey–West sandwich from score vectors `x_t * residual_t`, wrapping the lag-zero and symmetric lagged score cross-products in the inverse design cross-product. Robust standard errors, t-statistics, and two-sided asymptotic normal p-values derive from this matrix, while the conventional IID residual-variance covariance is returned separately for comparison. Outputs include coefficients (intercept first when enabled), fitted values, residuals, R², adjusted R², residual variance, HAC and IID covariance matrices, bandwidth, and the finite-sample multiplier. Without an intercept, R² uses the uncentered response sum of squares; a constant centered response sets centered R² to `null`, and zero standard errors yield `null` t-statistics and p-values.

Rows are treated as consecutive, equally spaced observations. HAC variance estimation does not correct overlapping issuer or event clustering, nonstationarity, endogenous predictors, data snooping, multiple testing, or look-ahead target alignment. Explicit operation budgets guard large factor-by-lag requests before quadratic work begins.

References: [statsmodels HAC API](https://www.statsmodels.org/stable/generated/statsmodels.stats.sandwich_covariance.cov_hac.html) and [sandwich implementation](https://github.com/statsmodels/statsmodels/blob/main/statsmodels/stats/sandwich_covariance.py). QuantLab2's routine is an original C++20 implementation and does not call `statsmodels`.

## Covariance and PCA: `covariance_model`

`covariance_model` accepts a rectangular `returns` matrix (`2`–`20,000` rows, `1`–`50` assets, at most one million values), `method` (`"sample"`, `"ewma"`, or `"oas"` default), `center = true`, `decay = 0.94`, and optional `components` selecting `1` through all PCA loading columns.

| Method | Centering and normalization convention |
|---|---|
| `sample` | Arithmetic mean with `n - 1` denominator when `center = true`; uncentered second moment with denominator `n` when `center = false`. |
| `ewma` | Finite-history exponential weights proportional to `decay^(age)` normalized to sum to `1`; subtracts the weighted mean when centered and returns the weighted population moment without an unbiased scaling factor. |
| `oas` | Arithmetic centering when enabled and maximum-likelihood covariance (`n` denominator), shrunk toward a trace-scaled identity using the simplified scikit-learn OAS intensity (omitting the original paper's `2 / p` terms). |

EWMA reports effective sample size `1 / sum(weights²)`. OAS reports its shrinkage intensity and should be treated as Gaussian-moment regularization rather than a heavy-tailed robust estimator; in one dimension its intensity is `0`, and spherical or zero matrices safely avoid division by a vanishing denominator.

A symmetric Jacobi eigensolver extracts nonnegative eigenvalues in descending order together with deterministically sign-oriented eigenvectors as columns. Tiny negative roundoff eigenvalues are clamped to `0`, materially negative ones are rejected, and callers must verify the returned convergence flag. Explained-variance ratios always span the full spectrum while `components` truncates only the returned loading columns. Correlations involving zero-variance assets return `null`, and singular or near-singular covariance matrices return a `null` condition number instead of a fabricated finite value. No annualization, return forecasting, factor selection, or calendar adjustment is performed; PCA eigenvectors remain scale-dependent and can rotate sharply when eigenvalues are closely spaced.

References: [scikit-learn OAS documentation](https://scikit-learn.org/stable/modules/generated/oas-function.html), [OAS estimator source](https://github.com/scikit-learn/scikit-learn/blob/main/sklearn/covariance/_shrunk_covariance.py), and [Chen et al., 2010](https://arxiv.org/abs/0907.4698).

## Conditional volatility: `garch`

`garch` implements a stationary Gaussian GARCH(1,1) process:

```text
return_t = mean + residual_t
h_t = omega + alpha * residual_(t-1)^2 + beta * h_(t-1)
```

with `omega > 0`, `alpha, beta >= 0`, and `alpha + beta < 1`.

- `returns`: `2`–`5,000` finite observations (estimation with `fit = true` requires at least `30`).
- `fit = true`: fits variance parameters via Gaussian QMLE; setting `fit = false` filters supplied `omega`, `alpha`, and `beta` directly without estimation.
- `mean`: optional constant mean; defaults to the full-sample arithmetic mean as a plug-in estimate and is not jointly optimized.
- `omega`, `alpha = 0.1`, `beta = 0.85`: fixed filter values or optimizer starting point (`omega` defaults to 5% of the residual second moment).
- `forecast_steps = 10` (`1`–`1,000`) and `max_iterations = 1000` (`1`–`3,000` per start).

Initial conditional variance equals the full-sample residual second moment. During fitting, residuals are rescaled for numerical stability and optimized across three deterministic Nelder–Mead starts in transformed positive-omega and persistence/share coordinates, bounding fitted persistence below `0.999` and scaled `omega` within `[exp(-20), exp(5)]`. The engine returns the highest attained log-likelihood alongside its local convergence flag; exhausting `max_iterations` always leaves `converged = false`, and fixed filtering (`fit = false`) is labeled explicitly so a clean filter pass is never mistaken for fitted-model approval.

Returned fields include fitted variance parameters, persistence, initial and unconditional variance, the conditional variance series, standardized residuals, Gaussian log-likelihood, starting log-likelihood, iteration count, and multi-step conditional variance forecasts (step 1 incorporates the final realized residual; subsequent steps iterate the expected variance recursion). Because both initialization and the default plug-in mean use the full calibration sample, `garch` is a present-time conditional volatility estimator rather than a causal historical replay. It does not claim parameter standard errors, global optimality, or Gaussian innovation adequacy—residual diagnostics and regime stability checks remain the researcher's responsibility.

References: [ARCH model equations](https://arch.readthedocs.io/en/latest/univariate/univariate_volatility_modeling.html) and [arch documentation](https://arch.readthedocs.io/_/downloads/en/stable/pdf/).

## Portfolio loss models: `risk_model`

`risk_model` estimates one-period linear portfolio losses and scenario P&L:

- `returns`: time-by-asset return matrix sharing the `covariance_model` limits.
- `weights`: linear capital exposures as fractions of `portfolio_value` (default equal weights; shorts and uninvested cash are permitted and weights need not sum to `1`, provided gross absolute exposure is positive and at most `100`).
- `method`: `"gaussian"` (default) or `"filtered_historical"`.
- `covariance_method`: `"sample"` (default), `"ewma"`, or `"oas"`.
- `confidence = 0.99`, `decay = 0.94`, `center = true`, `portfolio_value = 1`.
- `scenarios`: optional matrix of explicit one-period asset return shocks.

Under `"gaussian"`, the engine computes linear portfolio mean and variance, analytical normal loss VaR and Expected Shortfall (ES), component variance, and Euler volatility and ES contributions. Component ES contributions include each asset's mean contribution and sum exactly to portfolio Gaussian ES whenever portfolio volatility is positive (at zero volatility, fractional risk shares return `null`). Loss metrics can legitimately be negative when the tail quantile represents a gain.

Under `"filtered_historical"`, returns are optionally centered by their full-sample mean and initialized from each asset's calibration residual second moment. At every time step, the simultaneous residual vector is standardized by the prior EWMA volatility state before updating the variance state; historical standardized vectors are then rescaled by next-step asset volatilities with equal scenario weights. This preserves empirical cross-asset tail co-movement rather than sampling independent marginals (requiring positive variance for every asset). Empirical VaR uses the inverse empirical CDF while ES integrates exact fractional probability mass at the tail boundary. As with `garch`, full-sample initialization makes this a present-time risk estimator rather than a causal historical backtest.

Gaussian covariance and component attribution fields remain explicitly labeled Gaussian even when `method = "filtered_historical"` is chosen—do not read them as an Euler decomposition of filtered historical ES. Explicit user stress `scenarios` report unweighted linear currency P&L without assigning probabilities, inferring option convexity, liquidity or liquidation impact, credit migration, regulatory capital, or square-root-of-time horizon scaling.

## Native C++20 Eigen 3.4 + Boost.Math 1.87 statistical engine (`stats_compute`)

Alongside the standalone catalog methods above (and the companion frozen out-of-sample evaluation contracts `linear_prediction` and `forecast_comparison` in `data/methods/statistics.json`), `quantlab-core.exe` exposes `stats_compute` (`core/stats_engine.hpp`), powering statistical and econometric nodes on the **Research** visual canvas via `quantlab/stats_nodes.py`. Every matrix routine runs on **Eigen 3.4** (`Eigen::MatrixXd`, `ColPivHouseholderQR`, `LDLT`, `CompleteOrthogonalDecomposition`), and every exact parametric p-value and critical value is computed with standalone **Boost.Math 1.87** distributions (`students_t`, `fisher_f`, `chi_squared`, `normal`) with zero hand-rolled CDF approximations:

| Operation | Native C++20 implementation (`core/stats_engine.hpp`) |
|---|---|
| `descriptive` | Count, mean, sample variance/std, SEM, min/max, `q05`/`q25`/median/`q75`/`q95`, IQR, skewness, excess kurtosis, and Jarque–Bera normality test (`boost::math::chi_squared(2)`). |
| `hypothesis_test` | One-sample (`ttest_1sample`), two-sample Welch/Student (`ttest_2sample`, `ttest_welch`, `ttest_student` with Cohen's *d* and CI), and paired (`ttest_paired`) t-tests via `boost::math::students_t`; one-way ANOVA (`anova_oneway` via `boost::math::fisher_f` with `eta_squared`); contingency chi-square (`chi_square` via `boost::math::chi_squared` with Cramér's V); Mann–Whitney U (`mann_whitney` via `boost::math::normal`); and two-sample Kolmogorov–Smirnov (`ks_2sample`). |
| `correlation` | Pearson or tie-aware Spearman correlation matrix with pairwise two-sided `students_t` p-values. |
| `ols` / `ridge` / `regression` | Eigen column-pivoted Householder QR (OLS) or LDLT with unpenalized intercept (Ridge), Moore–Penrose covariance via complete orthogonal decomposition, exact `students_t` / `fisher_f` inference, R²/adjusted R², RMSE, Durbin–Watson, AIC, and BIC. |
| `bootstrap` | Seeded `std::mt19937_64` percentile confidence intervals (`100`–`20,000` draws) for `"mean"`, `"median"`, or `"std"`. |
| `acf_pacf`, `granger`, `arima`, `sarima` | Time-series autocorrelation, Granger causality, and conditional-least-squares ARIMA/SARIMA forecasting documented in [TIME_SERIES_MODELS.md](TIME_SERIES_MODELS.md). |

## Validation evidence

Eleven dedicated automated tests verify the standalone statistical methods (`core/statistical_models.hpp`):

- Known multifactor coefficients across widely differing factor scales.
- HAC covariance against an independently constructed normal-equation sandwich.
- Rank-deficiency rejection and no-intercept regression behavior.
- Sample covariance, PCA reconstruction, and zero-variance correlation diagnostics.
- Finite-history EWMA weighting/centering and an algebraic OAS reference check.
- Fixed GARCH variance and multi-step forecast recursion, including small return scales.
- Seeded GARCH QMLE likelihood improvement, stationarity bounds, and honest nonconvergence under a one-iteration cap.
- Closed-form Gaussian VaR/ES, Euler component additivity, and linear stress P&L.
- Filtered historical simulation against an independent step-by-step recursion and exact tail integral.
- Rejection of invalid dimensions, confidence levels, and degenerate volatility inputs.

In addition, `tests/test_v2_cpp_workbench.py` tests the Eigen 3.4 + Boost.Math 1.87 `stats_compute` engine across descriptive statistics, hypothesis tests, OLS regression, and ARIMA/SARIMA forecasting. Passing these numerical checks verifies implementation correctness and unit conventions; it does not replace domain-specific model validation on representative market data.
