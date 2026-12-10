# QuantLab2 C++ numerical core

## Numerical registry

The registry exposes 60 methods: 58 execute in the standalone C++20 engine;
`cvar_optimize` and `convex_calibrate` execute native C++ HiGHS through the
pinned NumPy/SciPy adapter. The data catalog records individual adapter states.
Contracts under `data/methods/` and `quantlab/native.py` define accepted
inputs, units, diagnostics and numerical acceptance gates.

Four standalone methods support the dated single-currency rate workflows:

| Method | Purpose |
|---|---|
| `overnight_coupon` | Fixing-aware overnight compounding with explicit observation weights and payment convention inputs |
| `multicurve_swap` | Fixed/term/overnight legs with separate discount/projection curves, historical fixing cutoffs and payment lags |
| `multicurve_bootstrap` | Discount and ordered projection/basis calibration from explicit deposit, zero and swap instruments |
| `multicurve_quote_risk` | Separate market-quote PV01 through complete dependent-curve refits, preserving known fixings |

Dated rates support USD, CAD, EUR, GBP, JPY, CHF, AUD, and NZD coupons with
explicit currency, local index/basis, and bounded calendars. Native valuation is
in the declared currency; no FX conversion is inferred. Supplied OIS, term, and
basis quotes are required to calibrate non-USD forward curves.
See [currency profiles and bounds](../docs/CURRENCY_RATES.md),
[numerical contracts](../docs/MULTICURVE_RATES.md),
[dated workflow and source binding](../docs/RATES_WORKFLOW.md),
[rates evidence](../docs/RATES_VALIDATION.md), and the
[example pipeline](../examples/multicurve_pipeline.json). The CLI, SDK,
authenticated API, and desktop app share these contracts.

## Extended method contracts

The original methods below remain supported. New method contracts and templates
are discovered from `data/methods/*.json` and exposed by `python -m quantlab methods`
and the dashboard **Model library**. See [model coverage](../docs/MODEL_COVERAGE.md)
for the complete inventory and acceptance boundaries. Implementations are grouped
in rates, advanced pricing, statistical, time-series, portfolio, research-validation,
and risk-validation headers. Standalone methods share the strict JSON transport
and C++20 numerical primitives. The two pinned HiGHS contracts use their separate
native solver runtime and explicit adapter identity.

The platform rejects unknown parameter names. New runs archive their executable
and full model contract, so later builds need not invalidate historical replay.
HiGHS runs archive the loaded adapter source and record Python/NumPy/SciPy/HiGHS
versions and native-extension hash; replay requires that matching runtime.

The C++20 compute engine (`build/quantlab-core.exe`) is compiled with `/O2 /openmp /arch:AVX2` and DirectCompute D3D11 HLSL GPU support, linking **Eigen 3.4**, **Boost.Math 1.87**, **TA-Lib 0.6.4**, **OpenCV 4.12 C++**, **Microsoft LightGBM 4.7**, and **Microsoft ONNX Runtime 1.32**. In addition to the 60 quantitative finance methods below (58 inside `quantlab-core.exe`, plus `cvar_optimize` and `convex_calibrate` via the pinned native HiGHS adapter), the engine executes all 112 technical indicators, statistics, ML, computer-vision, NLP, and data-engineering nodes. Python handles source connectors, graph orchestration, plotting, and immutable receipt storage. Build on Windows with `powershell -File scripts/build-core.ps1` (which copies the required runtime DLLs into `build/`), or build via CMake with `cmake -S . -B build -DCMAKE_BUILD_TYPE=Release` followed by `cmake --build build`. Run core tests with `python -m unittest discover -s tests -p test_native.py -v` and `python -m unittest tests.test_v2_cpp_workbench -v`.

The executable reads one JSON object from stdin and writes one JSON object to stdout. Request: `{"method":"pricing","params":{"spot":100,"strike":100,"rate":0.05,"volatility":0.2,"maturity":1}}`. Errors return `{"error":"..."}` with exit status 2. Numbers must be finite. Request size is capped at 32 MiB. The Python wrapper imposes a 90 second timeout. Binary identity is available through `quantlab.native.engine_path()` for experiment receipts.

## Original methods and units

Rates, returns, volatility and weights are fractions, not percentages. Maturity is in years. The original flat-rate pricing methods use continuously compounded interest/dividend rates; dated overnight/term methods instead use their declared accrual and fixing conventions. These initial methods are building blocks, not a complete institutional library. Numerical overflow is rejected rather than silently persisted. A valid zero-variance portfolio has zero volatility and null fractional risk contributions because those fractions are undefined.

| Method | Parameters | Main outputs and assumptions |
|---|---|---|
| `pricing` | `spot=100`, `strike=100`, `rate=.05`, `dividend=0`, `volatility=.2`, `maturity=1`, `option="call"` or `"put"` | Black-Scholes-Merton European price and analytical delta, gamma, vega, theta, rho. Constant volatility, flat continuous rates/yield, frictionless GBM. Vega and rho per unit 1.0 change; theta per calendar year. At expiry/zero volatility price uses the exact limit and Greeks are null. |
| `implied_vol` | Pricing parameters plus required `price` | Bracketed bisection for European implied volatility, no-arbitrage bounds, repriced value and iterations. Upper bound is excluded; lower-bound price gives zero volatility. |
| `binomial` | Pricing parameters plus `steps=500` (1–5000), `american=true` | CRR price with early-exercise maximization if American. Rejects risk-neutral probabilities outside [0,1]. Supports the deterministic zero-volatility limit. |
| `monte_carlo` | Pricing parameters plus `paths=100000` (even, 100–2,000,000), `seed=42` (0–2,147,483,647) | Exact GBM terminal European payoff with antithetic sampling. Price, standard error, normal asymptotic 95% interval, independent-pair count, analytical comparator. SE is calculated across independent antithetic pairs. Reproducible with the same binary/toolchain; C++ normal distribution algorithms can differ by standard library. |
| `risk` | Required `returns` (2–1,000,000 simple returns >= -1), `confidence=.95`, `periods_per_year=252` | Sample variance, annualized arithmetic mean/volatility, zero-risk-free Sharpe (null at zero variance), compounded total return, negative max drawdown, one-period historical loss VaR and ES. VaR is inverse empirical CDF; ES integrates exactly the worst `(1-confidence)*n` observations with fractional boundary mass. Negative loss means gain; VaR is not forcibly floored at zero. Annualization assumes equally spaced observations. |
| `portfolio` | Required `returns` (3–100,000 time rows, 1–100 assets), `method="minimum_variance"` or `"risk_parity"`, `shrinkage=.1`, `periods_per_year=252` | Long-only, fully invested allocation. Sample covariance shrunk toward scaled identity, projected-gradient minimum variance or log-barrier coordinate-descent equal-risk contribution. Weights, fractional risk contributions, covariance per observation, annualized mean/volatility, iterations and convergence flag. Zero sample variance rejected. No return forecasting, transaction costs or dynamic constraints inferred. Results must be checked for `converged=true`. |
| `backtest` | Required `prices` (>0), `fast=5`, `slow=20` with `fast < slow < n`, `commission_bps=1`, `slippage_bps=1`, `initial_cash=100000`, `periods_per_year=252` | Long/cash SMA crossover. Signal at close t executes at close t+1, then earns subsequent close returns. Proportional fees on turnover, charged at execution. Equity/benchmark/position arrays match input price count; returns length n-1. Trade records include signal index, execution index, from/to weights and cost. No fractional execution, spreads varying with size, terminal liquidation, borrow, market impact or delisting recovery model. Prices must be consistently adjusted. |
| `factor` | Required equal-length `x`, `y` (>=3 observations) | Univariate OLS with intercept, beta and IID standard error/t statistic, R², Pearson IC, tie-aware Spearman IC and residuals. User is responsible for pairing predictor x with strictly subsequent target y. Not an automatic predictive test: standard errors lack HAC/cluster corrections and no multiple-test correction is applied. |
| `event_study` | Required `abnormal_returns` matrix (2–10,000 independent event rows, 1–1,000 equal offset columns; at most 1,000,000 values), `event_offset` (column corresponding to event day, default middle), `confidence=.95` | `offsets`, arithmetic `aar` and `car`, `aar_standard_errors`, `car_standard_errors`, corresponding t statistics and pointwise normal confidence intervals, `event_count`. CAR accumulates from the first window column. CAR standard error uses each event's cumulative returns, retaining within-event temporal covariance. Zero sample SE gives null t statistic. User must supply ex-ante benchmark-adjusted abnormal returns; the method does not estimate a benchmark model. Overlap/common shocks invalidate independent-event inference; no cluster correction, multiple-window correction or automatic independence check is provided. |
| `walk_forward` | Required `prices`, `train_size=120`, `test_size=30` (>=2), `fast_windows=[5,10]`, `slow_windows=[20,40]`, costs and annualization as backtest, `initial_cash=100000` | Rolling training windows select the fast/slow pair maximizing after-cost training zero-risk-free sample Sharpe. Tests are contiguous and nonoverlapping. Returns aggregate exclusively OOS observations; `folds` contains selected windows, training scores and exclusive train/test index boundaries. `equity_curve`, `positions`, `price_indices`, `returns`, `trades`, `total_cost` and aggregate risk included. Explicit forced liquidation at each fold's last close; cash equity carries forward. First OOS execution is at the first test close using a signal from the preceding training close; no return on that first interval before entry. Warmup is from training history only. |

## Walk-forward protocol

`train_size` counts price closes. Initial training uses indices `[0, train_size)` and the first test starts at `train_size`. Each next training window rolls forward by `test_size`. The final test can be shorter. The reported `price_indices` starts with the cash valuation at `train_size-1`; each following index is one held-out test close. `equity_curve` and `positions` have one more element than OOS `returns`.

Training simulation starts cash, uses only that training window, includes warmup periods as cash returns, executes prior-close signals and liquidates at the final training close. Selection includes both entry and terminal exit costs. Test simulation independently starts cash, uses the training tail for signal warmup and liquidates at the final test close. At that last close, an existing position exits; a fresh signal is not entered and immediately liquidated. A one-close terminal test remains cash. This explicit boundary policy prevents free position resets or uncharged fold liquidation.

Candidate pairs require `fast < slow < train_size`. At most 100 valid pairs and 50 million candidate training bars are allowed; the request timeout remains 90 seconds. Sorted fast/slow pairs give deterministic lexicographic tie breaks. A candidate with zero training return variance has undefined Sharpe and is excluded when estimable candidates exist. If every candidate is unestimable, the first valid pair is selected and `train_sharpe_zero_rf` is null with `training_score_estimable=false`; no fabricated score is reported. Chronological holdouts do not eliminate repeated-research or multiple-testing bias.

## Mathematical references and validation boundary

The current surface contracts are `ssvi_surface`, `ssvi_calibrate`, and
`convex_surface` in the standalone C++ executable. `convex_calibrate` uses the
native C++ HiGHS solver through the pinned adapter, like `cvar_optimize`.
See [SSVI](../docs/SURFACES.md), [convex calls](../docs/CONVEX_SURFACES.md) and
[independent/market evidence](../docs/SURFACE_VALIDATION.md). The shared contracts
under `data/methods/` are the complete callable registry.

Automated tests validate Black-Scholes values and put-call parity, finite-difference Greeks, deterministic limits, CRR convergence and early exercise, implied-volatility round trips, Monte Carlo reproducibility and uncertainty, exact fractional-tail ES, known diagonal-covariance allocation, rank-deficient/zero-risk portfolio cases, execution lag/cost accounting and future-prefix causality, OLS/rank correlation, event-study cross-sectional means/cumulative covariance, fold boundary accounting, training selection scores, and invariance of first-fold model selection to changed test observations.
