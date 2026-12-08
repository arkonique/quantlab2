# Statistical and risk models

These C++ methods extend the initial workbench with explicit estimators and
diagnostics. Their inputs must be aligned observations. A supplied return matrix
does not establish point-in-time availability, exchange-calendar alignment, or an
investable universe. All numerical outputs are per observation unless a field
explicitly says otherwise.

## Multifactor regression: `factor_model`

Parameters:

- `factors`: rectangular time-by-factor matrix, 3–20,000 rows and 1–32 factors.
- `y`: equally sized response vector.
- `intercept=true`: prepend a constant column.
- `hac_lags=0`: Bartlett kernel bandwidth; 0 is heteroskedasticity-robust White
  covariance rather than IID inference. Maximum 1,000, further bounded by data.
- `small_sample=true`: multiply robust covariance by `n/(n-k)`.

The implementation scales columns by their Euclidean norms and estimates
coefficients with column-pivoted Householder QR. It rejects zero columns and
rank-deficient or severely ill-conditioned designs. The reported scaled QR
diagonal ratio is a diagnostic, not an exact matrix condition number. Coefficients
and covariance are mapped back into the original units and factor order.

Coefficient covariance uses a Bartlett-weighted Newey–West sandwich with scores
`x_t * residual_t`. The lag-zero score product and symmetric lag products are
enclosed by the inverse design cross-product. Reported robust standard errors,
t statistics, and two-sided asymptotic normal p values use this covariance. An
IID residual-variance covariance is returned separately for comparison.

Results include coefficient vectors (intercept first when enabled), fitted values,
residuals, R², adjusted R², residual variance, HAC covariance, IID covariance,
bandwidth, and finite-sample factor. Without an intercept, R² uses the uncentered
sum of response squares; a constant centered response gives null centered R².
Zero standard errors yield null t statistics/p values.

Rows are assumed consecutive and equally spaced. HAC does not resolve overlapping
issuer/event clusters, nonstationarity, endogenous predictors, data snooping,
multiple testing, or incorrectly aligned future targets. Resource budgets bound
large factor/lag combinations before quadratic work begins.

References: [statsmodels HAC API](https://www.statsmodels.org/stable/generated/statsmodels.stats.sandwich_covariance.cov_hac.html)
and [sandwich implementation](https://github.com/statsmodels/statsmodels/blob/main/statsmodels/stats/sandwich_covariance.py).
The implementation here is original C++ and does not call statsmodels.

## Covariance and PCA: `covariance_model`

Parameters: `returns` is time-by-asset data (2–20,000 rows, 1–50 columns, at most one
million values); `method` is `sample`, `ewma`, or `oas` (default); `center=true`;
`decay=.94`; optional `components` requests 1 through all PCA loading columns.

Estimator conventions are explicit:

| Method | Center and normalization |
|---|---|
| `sample` | Arithmetic mean and `n-1` denominator when centered. With `center=false`, return the uncentered second moment with denominator `n`. |
| `ewma` | Finite-history weights proportional to `decay^(age)`, normalized to sum to one. Subtract the weighted mean when centered. Return the weighted population moment, without an unbiased correction. |
| `oas` | Arithmetic centering if requested; ML covariance with denominator `n`. Shrink toward trace-scaled identity using the simplified scikit-learn OAS intensity, omitting the original paper's `2/p` terms. |

EWMA returns effective sample size `1/sum(weights²)`. OAS returns its shrinkage
intensity; it is a Gaussian-moment regularization model, not a robust heavy-tail
estimator. In one dimension OAS intensity is zero. Spherical/zero cases avoid
division by a vanishing intensity denominator.

A symmetric Jacobi eigensolver returns nonnegative covariance eigenvalues in
descending order and deterministically oriented eigenvectors as columns. Tiny
negative roundoff eigenvalues are set to zero; materially negative ones are
rejected. The convergence flag must be checked. Explained-variance ratios cover
all eigenvalues, while `components` truncates loading columns only. Correlations
involving zero-variance assets are null. Singular/near-singular covariance has a
null condition number rather than a fabricated finite number.

No annualization, return forecasting, factor selection, or market-calendar
adjustment is inferred. PCA eigenvectors depend on input scale and may be unstable
when eigenvalues are close.

References: [scikit-learn OAS documentation](https://scikit-learn.org/stable/modules/generated/oas-function.html),
[OAS estimator source](https://github.com/scikit-learn/scikit-learn/blob/main/sklearn/covariance/_shrunk_covariance.py),
and [Chen et al., 2010](https://arxiv.org/abs/0907.4698).

## Conditional volatility: `garch`

The model is `return_t = mean + residual_t` and
`h_t = omega + alpha*residual_(t-1)^2 + beta*h_(t-1)`.
`omega > 0`, `alpha,beta >= 0`, and `alpha+beta < 1` are required.

Parameters:

- `returns`: 2–5,000 finite observations. Fitting requires at least 30.
- `fit=true`: estimate variance parameters using Gaussian QMLE. With `fit=false`,
  filter the supplied `omega`, `alpha`, and `beta` without fitting.
- `mean`: optional supplied constant; otherwise use the full-sample arithmetic
  mean as a plug-in estimate. The mean is not jointly optimized.
- `omega`, `alpha=.1`, `beta=.85`: fixed parameters or fitting start. Default
  omega is 5% of the residual second moment.
- `forecast_steps=10` (1–1,000), `max_iterations=1000` (1–3,000 per start).

The initial variance is the full-sample residual second moment. The fitting code
rescales residuals to stabilize variance optimization, uses three deterministic
Nelder–Mead starts, and transforms positive omega and persistence/share parameters.
Fitted persistence is below `.999`; scaled omega is bounded to `exp(-20)..exp(5)`.
The best attained likelihood is retained along with its local convergence flag.
Exhausting the iteration budget remains `converged=false`. Fixed filtering is
identified by `fit=false`; a successful filter is not a fitted-model approval.

Outputs include variance parameters, persistence, initial/unconditional variance,
conditional variance history, standardized residuals, Gaussian log likelihood,
starting likelihood, iteration count, and multi-step conditional variance forecasts.
The first forecast uses the final realized residual; later forecasts use the
expected variance recursion. There are no claimed parameter standard errors,
global optimum guarantees, or automatic distributional model acceptance.

Both initialization and a default mean use the full calibration sample. This is
a present-time fitted volatility model, not a historical out-of-sample replay.
Gaussian QMLE does not make actual innovations Gaussian; residual dependence,
tail diagnostics, and model stability remain research requirements.

References: [ARCH model equations](https://arch.readthedocs.io/en/latest/univariate/univariate_volatility_modeling.html)
and [arch documentation](https://arch.readthedocs.io/_/downloads/en/stable/pdf/).

## Portfolio loss models: `risk_model`

Parameters:

- `returns`: time-by-asset matrix with the same limits as covariance.
- `weights`: linear exposures as fractions of `portfolio_value`, default equal
  weights. Shorts and cash are supported; weights need not sum to one. Gross
  absolute exposure must be positive and at most 100.
- `method`: `gaussian` (default) or `filtered_historical`.
- `covariance_method`: `sample` (default), `ewma`, or `oas`.
- `confidence=.99`, `decay=.94`, `center=true`, `portfolio_value=1`.
- `scenarios`: optional matrix of explicit one-period asset return shocks.

The Gaussian method computes linear portfolio mean and variance, normal loss VaR,
and normal expected shortfall. It reports component variance and Euler volatility/
expected-shortfall contributions. Gaussian ES component contributions include
the component mean term and add to Gaussian portfolio ES when volatility is
positive. At zero volatility, fractional volatility/ES risk decomposition is
omitted as null. Losses can be negative when the modeled loss quantile is a gain.

Filtered historical simulation centers by the full-sample arithmetic mean when
requested. Each asset starts from its calibration residual second moment. For
each observed row, the simultaneous residual vector is standardized using the
preceding EWMA variance state, then the state is updated. Historical standardized
vectors are rescaled using next-step asset volatilities and assigned equal
scenario probabilities. This preserves empirical simultaneous dependence rather
than drawing independent marginal shocks. Every asset must have nonzero variance.
Empirical VaR uses the inverse empirical CDF; ES integrates fractional mass at the
tail boundary. It is a present-time risk estimator with full-sample initialization,
not a causal historical backtest.

Gaussian covariance and component fields remain explicitly labeled Gaussian even
when filtered historical tails are selected. Do not interpret those diagnostics
as an Euler attribution of filtered historical ES.

User stress scenarios produce linear currency P&L with no assigned probability.
This does not infer option gamma/vega, market impact, liquidation constraints,
credit transitions, historical event matching, or regulatory capital. No automatic
square-root-of-time horizon scaling is applied.

## Validation evidence

Eleven dedicated automated tests independently verify:

- Known multifactor coefficients and large differences in factor units.
- HAC covariance against a separately computed normal-equation sandwich.
- Rank-deficiency rejection and regression without an intercept.
- Known sample covariance, PCA reconstruction, and zero-variance diagnostics.
- Finite EWMA weighting/centering and an algebraic OAS reference.
- Fixed GARCH variance/forecast recursion, including small return scales.
- Seeded GARCH calibration likelihood improvement, positive/stationary parameters,
  and explicit nonconvergence at a one-iteration budget.
- Closed-form Gaussian VaR/ES, component additivity, and linear stress P&L.
- Filtered historical results against a separate direct recursion and tail integral.
- Rejection of invalid dimensions, confidence levels, and degenerate volatility.

These tests establish implementation behavior and unit conventions. They do not
replace independent model validation on representative market data.
