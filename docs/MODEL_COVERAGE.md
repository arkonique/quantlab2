# QuantLab2 model coverage and institutional gaps

For current release readiness and source coverage limits, see the [limitations manual](manuals/LIMITATIONS.md). In **v2.11.1**, QuantLab2 ships **60 registered quantitative methods**, **140 catalog source entries**, **116 CLI commands**, **8 bundled real-data case studies** (5 supported out of sample, 3 not), and **7 PDF manuals**, backed by a native C++20 compute engine (`quantlab-core.exe`) that also powers high-throughput node operations on the visual **Research** canvas and background alerts in **Listeners**.

QuantLab2 is a local quantitative research workstation built from independently cross-checked numerical components. Neither method counts nor passing numerical verification suites establish independent model approval, live trading performance, or production operations.

## Registered quantitative methods (60 total)

All 60 callable quantitative methods share machine-readable schemas under `data/methods/` (plus the original ten baseline contracts in `quantlab/native.py`) and are discoverable across the CLI, SDK, authenticated API, and desktop workspace via `quantlab.native.definitions()`. Exactly **58** execute inside the standalone C++20 engine (`quantlab-core.exe`), while **`cvar_optimize`** and **`convex_calibrate`** execute native C++ HiGHS linear programming through the pinned SciPy solver adapter (`scipy-highs`).

| Discipline | Callable methods | Count | Material boundaries |
|---|---|---:|---|
| Vanilla derivatives | `pricing`, `implied_vol`, `binomial`, `monte_carlo` | 4 | Flat-rate GBM, European terminal simulation, CRR early exercise; no generic exotic payoff engine |
| Volatility and PDE | `option_models`, `sabr`, `heston`, `finite_difference` | 4 | Black76/Bachelier, supplied SABR/Heston parameters, European Heston Fourier integration, monotone implicit vanilla PDE with American PSOR; mesh/domain acceptance reported explicitly |
| Legacy rates and bonds | `rates_curve`, `bond`, `swap` | 3 | Explicit settlement-relative times and accruals, deposit/par-swap bootstrap, optional projection curve; narrower contracts than dated multicurve methods |
| Dated multicurve rates | `overnight_coupon`, `multicurve_swap`, `multicurve_bootstrap`, `multicurve_quote_risk` | 4 | USD/CAD/EUR/GBP/JPY/CHF/AUD/NZD single-currency fixed/term/overnight templates, fixing cutoffs, OIS and ordered projection/basis calibration, curve shifts, and full quote-refit PV01; quote-refit risk requires actual calibration instruments; cross-currency derivatives, FX basis, and XVA outside scope |
| Published curve loading | `published_rates_curve` | 1 | Full source discount grids or explicit continuous zeros, C++20 conversion/interpolation/frozen roll, same-currency dated parents, and zero-curve risk; loaded acceptance is not market-par calibration approval and does not authorize quote-refit risk |
| Credit | `credit_survival` | 1 | Piecewise-constant hazard survival, defaultable cashflows, exact recovery and default-premium integrals; not an ISDA-standard CDS pricer, no CVA/DVA/FVA or wrong-way risk |
| Estimation | `factor`, `factor_model`, `covariance_model` | 3 | Univariate OLS; pivoted-QR multifactor regression with Newey–West HAC inference; sample/EWMA/OAS covariance and Jacobi PCA; no automatic economic-factor alignment or cluster-robust panel inference |
| Conditional risk | `risk`, `risk_model`, `garch` | 3 | Historical empirical VaR/ES, Gaussian Euler component attribution, EWMA-filtered historical scenarios, explicit linear stress shocks, stationary Gaussian GARCH(1,1) filtering and QMLE; no regulatory capital approval |
| Allocation | `portfolio`, `portfolio_optimize`, `black_litterman`, `hrp` | 4 | Long-only baseline minimum-variance/risk-parity, convex box/return optimization with residuals, Gaussian views, single-link HRP; quadratic holding penalties are not hard turnover caps |
| Time series | `kalman_filter`, `stationarity`, `ou_model` | 3 | Local-level Kalman/RTS, ADF with MacKinnon calibration and AIC lags, exact-transition scalar OU calibration; RTS smoothing explicitly uses future observations and ADF is not a cointegration test |
| Strategy simulation | `backtest`, `walk_forward`, `multi_asset_backtest` | 3 | Lagged SMA crossover and rolling holdouts; drifting multi-asset cash/holdings, explicit publication indices, and post-fee target solving; fixed bps fees, no order book, volume cap, or borrow book |
| Inference and forecast validation | `event_study`, `purged_cv`, `performance`, `multiple_testing`, `linear_prediction`, `forecast_comparison` | 6 | AAR/CAR, interval-purged CV splits, block bootstrap/PSR/DSR, BH/BY/Holm corrections, frozen out-of-sample linear prediction with additive contributions, and HAC Clark–West / Diebold–Mariano forecast edge tests; statistical assumptions and unlogged search remain limitations |
| Risk validation | `risk_backtest` | 1 | Ex-ante one-period VaR exception coverage and independence tests; forecasts must already be causally aligned; no ES backtest certification |
| Attribution and execution | `attribution`, `execution_model` | 2 | Single-period Brinson–Fachler reconciliation, supplied square-root impact curves, and discrete Almgren–Chriss schedules; no fitted venue execution model or broker routing |
| Market calibration | `sabr_calibrate`, `heston_calibrate` | 2 | Bounded multi-start bid/ask optimization, explicit holdouts, Jacobian conditioning, pricing/fit/grid-arbitrage gates; current Deribit inverse-option normalization |
| Smooth volatility surface | `ssvi_surface`, `ssvi_calibrate` | 2 | Modified-power-law SSVI with global butterfly/calendar sufficient bounds, monotone ATM variance curve, explicit tail policies, and analytic Greeks; shared smile shape can reject tight market bands |
| Flexible option-price surface | `convex_surface`, `convex_calibrate` | 2 | Pinned HiGHS LP common-strike call grids (`convex_calibrate`) with global convexity/calendar guarantees, training-only construction, and strict holdout gates; native C++20 atomic bounded-support pricing and one-sided Greeks (`convex_surface`) |
| Signed constrained allocation | `constrained_portfolio`, `cvar_optimize` | 2 | Linear exposure bands, net budget, gross leverage, hard L1 turnover, and transaction costs via native C++20 ADMM QP (`constrained_portfolio`) and pinned HiGHS scenario CVaR LP with KKT residual checks (`cvar_optimize`) |
| Nested research | `nested_research` | 1 | Training-only standardization and ridge alpha selection across purged forward inner/outer folds with complete logs, explicit feature availability, and label maturity; not unrestricted strategy discovery |
| Capacity and corporate actions | `execution_backtest` | 1 | Lagged long-only cash/share replay, participation caps, carried partial orders, explicit splits/dividends, stale/halt masks, and costs; retrospective daily bar volume, no L2 book or borrow |
| Full scenario valuation | `portfolio_revalue` | 1 | Full position-level repricing across supported equity, option, rate, and credit models under explicit instantaneous shocks; no XVA or legal netting |
| Persistent paper portfolios | `paper_portfolio`, `paper_rebalance` | 2 | Long-only single-currency cash/share accounts, raw prices, average-cost P&L, unitized flows/returns, explicit actions, and frozen post-cost rebalances; no live order routing, leverage, implicit FX, margin, or tax lots |
| Local health monitoring | `paper_monitor` | 1 | Native drawdown, concentration, quote-age, and PSI/KS distribution diagnostics with persisted rules/alerts; heuristic input checks never certify predictive stability |
| Cash/share FX reporting | `currency_consolidation`, `fx_attribution` | 2 | CAD-pivot spot conversion, currency exposure totals, proportional FX stress, and fixed-holding local/FX/interaction attribution; no FX trade ledger, forwards/basis, cross-currency swaps, or XVA |
| Ledger FX money bridge | `fx_ledger_attribution` | 1 | Full shadow replay across committed cash/share revisions, converted funding excluded from P&L, signed local/FX/interaction totals, and common-date daily FX lineage; no reporting-currency TWR, intraday FX, or GIPS claim |
| Multi-period portfolio planning | `multi_period_portfolio` | 1 | Deterministic certainty-equivalent cash/share planning over 1–8 dated intervals, declared interval means/covariances/flows, proportional costs, fixed initial-NAV limits, and accepted first-step paper preview/commit; no stochastic scenario trees, integer/fixed-fee solvers, or margin |

## Native C++20 engine and Research canvas node operations (v2.11.1)

Beyond the 60 registered quantitative methods above, `quantlab-core.exe` compiles C++20 with **Eigen 3.4**, **Boost.Math 1.87**, **TA-Lib 0.6.4**, **OpenCV 4.12 C++**, **LightGBM 4.7**, **ONNX Runtime 1.32**, **OpenMP**, and **DirectCompute (D3D11) GPU shaders**. These native dispatchers back the visual **Research** canvas—supporting up to **100 nodes**, **500 edges**, and **4 MiB** finite JSON graphs with strict color-coded typed ports (`Table`, `Series`, `OHLCV`, `Float`, `Int`, `Bool`, `Text`, `Array`, `Image`, `Model`, `Plot`, `Signal`, `Object`), Interactive Display nodes, Typed Data/Variable nodes, and in-node sliders wired directly to typed parameter ports:

| Native dispatcher | C++20 libraries | Node operations and capabilities |
|---|---|---|
| `technical_indicator` | TA-Lib 0.6.4 + Eigen 3.4 (`core/talib_wrapper.hpp`, `core/technical_indicators.hpp`) | Official TA-Lib overlap, momentum, volatility, linear-regression, and Hilbert Transform indicators (SMA, EMA, WMA, DEMA, TEMA, TRIMA, KAMA, T3, RSI, MACD, Bollinger Bands, ATR, MOM, ROC/ROCP/ROCR, CMO, TRIX, APO, PPO, STDDEV/VAR, etc.) plus native C++20 extensions such as HMA and Donchian channels |
| `stats_compute` | Eigen 3.4 + Boost.Math 1.87 (`core/stats_engine.hpp`) | Descriptive moments/quantiles and Jarque–Bera; parametric and nonparametric hypothesis tests (1-sample, Welch/Student 2-sample, paired t-tests, one-way ANOVA, chi-square, Mann–Whitney U, 2-sample KS); Pearson/Spearman correlation matrices; OLS and Ridge regression; ACF/PACF with Ljung–Box; Granger causality; conditional-least-squares **ARIMA** and **SARIMA** forecasting; and seeded bootstrap CIs |
| `ml_train`, `ml_predict`, `ml_unsupervised`, `ml_evaluate`, `onnx_infer` | LightGBM 4.7 + OpenCV 4.12 `cv::ml` + Eigen 3.4 + ONNX Runtime 1.32 (`core/ml_engine.hpp`) | Supervised training and scoring for LightGBM gradient boosting (`lightgbm_regressor`, `lightgbm_classifier`), OpenCV `cv::ml` (random forests, decision trees, SVM, k-NN, Normal Bayes, AdaBoost, MLP), and Eigen linear models (Ridge, Lasso, ElasticNet, logistic regression); unsupervised PCA/SVD, k-means, EM/GMM, and Mahalanobis/k-NN anomaly detection; classification/regression metrics; and ONNX Runtime inference |
| `vision_compute` | OpenCV 4.12 C++ (`core/vision_engine.hpp`) | Image quality/entropy inspection, geometric and contrast transforms (resize, blur, bilateral, CLAHE), edge/contour extraction, morphology, segmentation, 2D feature extraction, object detection/auto-labeling, optical-flow change detection, and spectral indices (NDVI, SAVI) |
| `nlp_compute` | Eigen 3.4 + OpenCV 4.12 + C++20 regex (`core/nlp_engine.hpp`) | TF-IDF vectorization, cosine document similarity, SVD/NMF topic modeling, k-means document clustering, TextRank extractive summarization, and structured regex entity extraction |
| `logic_compute`, `table_transform`, `evaluate_signal_rule`, `text_polarity_batch`, `raster_ndvi`, `hardware_info`, `gpu_benchmark` | Eigen 3.4 + OpenMP + DirectCompute D3D11 (`core/logic_engine.hpp`, `core/engine_accelerators.hpp`, `core/hardware_runtime.hpp`) | Vectorized comparisons, series crossovers (`crosses_above`, `crosses_below`), boolean/arithmetic/math transforms, table filtering/aggregation, batch signal rule evaluation, OpenMP CPU threading, and DirectCompute GPU shader dispatch |

For continuous local alerting, the **Listeners** studio runs `quantlab-listener.exe` with native C++20 WinRT Windows Toast notifications (`QuantLab2.Desktop`, never PowerShell), supporting **Metric Notification** (numeric threshold and range conditions) and **Signal Notification** (`Bullish` / `Bearish` / `Hold`) with optional Windows sign-in startup configurable during installation or in Setup/Listeners. User-authored Python scripts remain isolated inside bounded Docker containers, while Python on the host prepares data, dated conventions, workflows, API/UI serving, and evidence archiving.

## Platform controls accompanying numerical methods

- Unknown parameter names fail immediately instead of falling back to defaults.
- Numerical nonconvergence is explicit: workflows halt downstream consumption of failed convergence or eigensolver flags while preserving partial receipts for inspection.
- Standalone runs archive exact `quantlab-core.exe` binary bytes and the full model contract; pinned HiGHS runs (`cvar_optimize`, `convex_calibrate`) archive the solver adapter and pinned native runtime identity.
- Dataset hashes, column ordering, timestamps, transformation identities, and resolved parameters remain bound across every workflow step.
- Economic publication time (`available_at`) and system receipt time are tracked separately so historical queries exclude records lacking known publication provenance and select revisions strictly by point-in-time visibility.
- Exact timestamp alignment does not infer exchange holidays or missing fill prices; split/dividend adjustments require explicit raw-price basis and block double-adjustment of already adjusted series.
- Raw array-based simulation methods enforce their own input contracts without certifying that caller-built features or universes are free of upstream look-ahead leakage.

## Historical milestone delivery context (v0.3–v0.11)

The summaries below retain the original milestone records and historical validation context from earlier development releases (noting that later work repaired CAD's public CORRA model curve and fourteen SARON historical corrections as documented in [RATES_DATA_REPAIR.md](RATES_DATA_REPAIR.md)):

### Committed-ledger FX P&L bridge (v0.11)

`fx_ledger_attribution` pairs paper-account receipts, verifies every intermediate revision, native event prefix, and sealed valuation checkpoint, and runs C++ shadow replay over fills, funding, fees, dividends, interest, splits, and boundary marks. Converted capital flows are excluded from P&L so local, FX, interaction, and signed local category totals reconcile the complete money bridge. Daily indicative FX rates use the latest common observed date on or before each checkpoint UTC day with an explicit carry lag checked at one retrospective cutoff (without claiming historical vintages, reporting-currency TWR, or unique intraday attribution). Limits cap runs at `20` accounts, `500` stages, and `20,000` shadow events. See [workflow and scope](FX_LEDGER_ATTRIBUTION.md) and [actual-source validation](FX_LEDGER_VALIDATION.md).

### Multi-period portfolio planning (v0.10)

`multi_period_portfolio` optimizes 1–8 dated decision intervals across 1–12 explicitly ordered assets under declared interval means, PSD covariances, proportional costs, cash floors/flows, and fixed initial-NAV holding, turnover, and linear constraints. Withdrawals settle prior to trading, borrowing/fixed fees/nonfractional lots are excluded, and stage covariance enters as a period risk penalty rather than terminal-wealth variance. Acceptance retains financial reconciliation and KKT diagnostics while freezing paper/source/forecast lineage, revision, and same-UTC-day execution expiry; only step 1 may be previewed and committed to a paper account. See [workflow and limits](PORTFOLIO_PLANNING.md) and [validation](VALIDATION.md).

### Spot-FX reporting (v0.9)

Source-bound currency consolidation freezes paper receipts together with a single common-date set of positive Bank of Canada indicative CAD-pivot rates, reconciling currency, account, and position totals in the target reporting currency with proportional FX sensitivities and hypothetical stress shocks. Fixed-holding attribution requires unchanged cash and share quantities across intervening marks so local-price, FX, and interaction components sum exactly to valuation change. See [workflow and limits](FX_PORTFOLIOS.md) and [validation](VALIDATION.md).

### Persistent paper accounts and local monitoring (v0.8)

Paper accounts record exact revisions, idempotent request IDs, hash-chained events, quote-availability checks, average-cost realized/unrealized P&L, income, flow-neutral unit NAV, and drawdown, with frozen rebalance previews re-verified on commit. Local monitoring persists account rules, frozen baseline distributions, periodic evaluations, and alert states using stored snapshots without issuing broker requests or live trades. See [exact cash/share scope](PAPER_PORTFOLIOS.md) and [validation](VALIDATION.md).

### Published rate curves (v0.7)

Free Eurex grids provide USD SOFR, EUR ESTR, GBP SONIA, JPY TONA, and CHF SARON discount curves alongside EURIBOR 1M/3M/6M/12M projection pseudo-discounts, while Bank of England whole and short fitted SONIA OIS spot grids retain published fractional-year coordinates without downsampling. `published_rates_curve` executes conversion, log-discount interpolation, and frozen-curve roll in C++ under strict receipt-time and role checks for dated valuation and zero-curve risk (never substituting for market-par instruments in quote-refit risk). At v0.7 release, free full CAD/AUD/NZD OIS publications remained unresolved and the received SNB H0 SARON series ended 2026-11-13 minus 14 correction dates; subsequent CAD CORRA and SARON repairs are tracked in [RATES_DATA_REPAIR.md](RATES_DATA_REPAIR.md). See [source guide](PUBLISHED_CURVES.md), [open gaps](OPEN_GAPS.md), and [validation evidence](VALIDATION.md).

### Eight-currency dated workflows (v0.6)

Explicit currency profiles and bounded calendars cover USD, CAD, EUR, GBP, JPY, CHF, AUD, and NZD—including Toronto CORRA (`ACT/365F`), NZIONA (RBNZ OCR), and current versus legacy NZBD holiday regimes—with calendar horizons running through 2100 (2099 for JPY, 2052 for NZD) and rejecting cross-currency benchmark mismatches. See [currency profiles](CURRENCY_RATES.md) and [validation evidence](VALIDATION.md).

### Dated multicurve rates delivery (v0.5)

Added full dated cashflow workflows across CLI, SDK, API, pipelines, and the **Rates** workspace: separate accrual/payment schedules, lookback, observation-shift weighting variants, lockout, fail-closed fixing cutoffs, dependent-curve quote-refit PV01, free Eris SOFR curves, official NYFed fixings/index, custom term-fixing imports, and masked REST feed credentials. That historical milestone recorded 555 tests and 46,212 independent numerical checks (synthetic QuantLib OIS/term/basis fixtures plus 24 live vendor SOFR instruments, 510 cashflows, 25 calibration/risk runs, 2,110 checks, and 35 exact replays). See [contracts](MULTICURVE_RATES.md), [workflow](RATES_WORKFLOW.md), [validation](RATES_VALIDATION.md), and [pipeline example](../examples/multicurve_pipeline.json).

### Core numerical and protocol gates (v0.3)

Delivered QuantLib-checked dated schedules, five day counts, and NYSE calendar snapshots; bid/ask-weighted SABR/Heston calibration with holdouts and rejection gates; native constrained QP and pinned HiGHS CVaR allocation; purged nested ridge research (`nested_research`); full-revaluation stress testing (`portfolio_revalue`) and participation-limited execution replay (`execution_backtest`); and bounded Docker script execution with durable local scheduling.

## Accepted historical data capability limits

By explicit scope decision, broad historical security and universe reconstruction is outside the open development gap list. Built-in historical listing queries cover dates after January 1, 2010 (with six exact-date pairs locally verified, most recently December 4, 2026) and do not imply continuous survivorship-free price or universe history. Numerical methods enforce only their own input contracts and impose no universal date cutoff. See [exact supported dates and limits](HISTORICAL_COVERAGE.md).

## Remaining external and research boundaries

Several institutional capabilities remain outside this local workstation's current scope: additional legal rate conventions and independently sourced term/basis markets; cross-currency derivatives and FX basis; calibrated stochastic-volatility surface dynamics and smooth flexible smile families beyond SSVI; stochastic-rate and path-dependent exotics with XVA; stochastic multi-period scenario-tree allocation; calibrated L2 order-book, queue-priority, borrow, and financing simulation; distributed storage and compute; multi-user identity and access control; and independent model, security, or regulatory approval. Surface modeling assumptions are detailed in [SURFACES.md](SURFACES.md) and [CONVEX_SURFACES.md](CONVEX_SURFACES.md). IBKR live validation requires your own authenticated local Gateway and market-data permissions (no orders or subscriptions are ever placed), and iOS delivery remains deferred.

## Method reference index

Detailed contracts, equations, units, sources, and tests are documented in [RATES_MODELS.md](RATES_MODELS.md), [ADVANCED_PRICING.md](ADVANCED_PRICING.md), [STATISTICAL_MODELS.md](STATISTICAL_MODELS.md), [TIME_SERIES_MODELS.md](TIME_SERIES_MODELS.md), [PORTFOLIO_MODELS.md](PORTFOLIO_MODELS.md), [RESEARCH_VALIDATION.md](RESEARCH_VALIDATION.md), [RISK_VALIDATION.md](RISK_VALIDATION.md), and [DATA_INTEGRITY.md](DATA_INTEGRITY.md).
