# QuantLab2 delivery targets

For what is ready to use today and where hard boundaries apply, see the
[current limitations manual](manuals/LIMITATIONS.md). Completion against the
original specification and user-accepted exclusions is governed by the fixed
[delivery contract](DELIVERY_CONTRACT.md); the historical release sections below
document milestone progression rather than adding new mandatory scope.

The original architecture plan remains the product specification, while this
document separates delivered capabilities from deferred or out-of-scope
enterprise gates. A passing local build establishes single-user workstation
readiness, not institutional multi-user deployment approval. Under the December
6, 2026 scope decision, historical security-master coverage is an accepted
reduced capability rather than an open development gap; exact boundaries are
recorded in [HISTORICAL_COVERAGE.md](HISTORICAL_COVERAGE.md) and current
priorities are tracked in [OPEN_GAPS.md](OPEN_GAPS.md). Data-level integrity and
unsupported-coverage gates remain enforced across all releases.

## Current platform target: QuantLab2 v2.11.1

QuantLab2 v2.11.1 targets a self-contained, local single-user Windows research
workstation spanning desktop GUI, terminal CLI, background alerting, and Python
SDK over a shared immutable state store:

- **Native C++20 compute engine (`quantlab-core.exe`)**: Executes quantitative,
  statistical, technical-analysis, machine-learning, computer-vision, and text
  workloads using **Eigen 3.4**, **Boost.Math 1.87**, **TA-Lib 0.6.4**,
  **OpenCV 4.12 C++**, **LightGBM 4.7**, and **ONNX Runtime 1.32**, with OpenMP
  parallelism and DirectCompute GPU shaders. Only `cvar_optimize` and
  `convex_calibrate` invoke pinned native HiGHS through the solver adapter.
- **Visual Research canvas**: Node-based research workspace supporting up to
  **100 nodes**, **500 edges**, and **4 MiB** finite JSON with strict color-coded
  typed ports (`Table`, `Series`, `OHLCV`, `Float`, `Int`, `Bool`, `Text`,
  `Array`, `Image`, `Model`, `Plot`, `Signal`, `Object`), Interactive Display
  nodes, Typed Data/Variable nodes, and in-node sliders wired directly to typed
  parameter ports.
- **Listeners studio (`quantlab-listener.exe`)**: Evaluates scheduled node graphs
  for two dedicated notification types—**Metric Notification** (value/range
  thresholds) and **Signal Notification** (`Bullish` / `Bearish` / `Hold`)—and
  dispatches alerts via native C++20 WinRT Windows Toast notifications
  (`QuantLab2.Desktop`, never PowerShell), with optional Windows sign-in startup
  configurable during installation or in Setup/Listeners.
- **Shipped registry, studies, and documentation**: **60 quantitative methods**,
  **140 catalog source entries**, **116 CLI commands**, **8 bundled real-data
  case studies** (5 supported out of sample, 3 not), and **7 PDF manuals**.
- **Boundaries retained**: Read-only broker integrations with no order routing,
  deferred iOS delivery, single-user Windows deployment without external
  multi-tenant infrastructure, and explicit acceptance of documented free-data
  and historical coverage limits.

---

## Historical release milestones (v0.1–v0.11)

The milestones below are preserved as historical scope records showing how the
numerical engine, rates, volatility surfaces, paper ledgers, FX reporting, and
multi-period planning matured prior to the v2.x desktop workstation architecture.

### Release 0.11: transaction-aware FX money P&L bridge

- Expanded the registry to 58 numerical contracts (56 standalone C++ contracts
  plus two pinned native HiGHS contracts) while retaining 96 individually scoped
  source definitions.
- Walked every committed paper-account revision between paired endpoints with
  native shadow replay across trades, funding flows, fees, dividends, interest,
  splits, and marks.
- Reconciled reporting-currency starting and ending wealth while excluding
  converted funding flows from P&L, decomposing results into local, FX, and
  interaction terms alongside signed local event categories.
- Used existing free Bank of Canada indicative daily series on common observed
  dates on or before checkpoint UTC days, enforcing explicit carry-lag and
  report-age bounds with frozen raw-source and receipt lineage (retaining the
  distinction between retrospective availability and original publication
  vintages).
- Exposed ledger and fixed-holding choices, account/checkpoint totals, collapsed
  event breakdowns, and archived replay across CLI, SDK, API, and pipelines,
  bounded to 20 accounts, 500 total stages, and 20,000 shadow events across eight
  reporting currencies with one currency per paper account and no order routing.
- Kept reporting-currency TWR, benchmark/regulatory attribution, intraday FX
  execution, FX swaps/basis, collateral, XVA, and multi-currency settlement out
  of scope. Full free CAD/AUD/NZD OIS and current SARON limits remained active at
  0.11.0 (CAD CORRA and historical SARON corrections were later added in
  0.11.1–0.11.2). See [FX_LEDGER_ATTRIBUTION.md](FX_LEDGER_ATTRIBUTION.md) and
  [FX_LEDGER_VALIDATION.md](FX_LEDGER_VALIDATION.md).

### Release 0.10: multi-period planning and reviewed first-step execution

- Shipped 57 numerical contracts (55 standalone C++ plus two pinned native HiGHS)
  and 96 source definitions.
- Added deterministic certainty-equivalent planning for 1–12 ordered assets over
  1–8 dated intervals in a single fractional, long-only paper account with
  nonnegative cash, proportional costs, explicit return/covariance forecasts, and
  zero fixed fees.
- Enforced fixed initial-NAV holding, turnover, and linear limits,
  account-currency cash floors, known cash-flow assumptions (withdrawals before
  trades), and interval cash returns, treating stage covariance penalties as a
  planning proxy rather than terminal wealth variance or validated forecasts.
- Bound immutable plan, forecast, source, and paper lineage to financial/KKT
  acceptance gates and archived replay; only the accepted first rebalance could
  advance to a separate frozen preview and commit guarded by account revision,
  quote age, same-UTC-day validity, and expiry (never scheduling future flows or
  orders).
- Kept stochastic scenario trees, contingent policies, integer/fixed-fee
  optimization, multi-currency ledgers, derivative margin, and live routing out
  of scope. See [PORTFOLIO_PLANNING.md](PORTFOLIO_PLANNING.md) and
  [VALIDATION.md](VALIDATION.md).

### Release 0.9: spot-FX consolidation and fixed-holding attribution

- Shipped 56 numerical contracts (54 standalone C++ plus two pinned native HiGHS)
  and 96 source definitions.
- Added reporting-currency consolidation for frozen single-currency cash/share
  paper receipts (defaulting to CAD across eight supported currencies), producing
  reconciled account, position, and currency exposures plus proportional FX
  sensitivities and hypothetical stresses.
- Connected seven free Bank of Canada daily FX series with explicit setup and
  strict common-date, positivity, ambiguity, age, and knowledge-cutoff gates,
  distinguishing indicative daily marks from executable quotes and original
  publication vintages.
- Added strict paired-receipt attribution for unchanged holdings and cash with
  intervening marks only, reconciling local-price, FX, and interaction terms with
  archived replay across the dashboard, CLI, SDK, API, and pipelines without
  creating FX trades or balance conversions.
- Kept FX forwards/basis, cross-currency swaps, derivative collateral, XVA, and
  transaction-aware FX attribution separate. See
  [FX_PORTFOLIOS.md](FX_PORTFOLIOS.md) and [VALIDATION.md](VALIDATION.md).

### Release 0.8: persistent paper accounts and local monitoring

- Shipped 54 numerical contracts (52 standalone C++ plus two pinned native HiGHS)
  and 96 source definitions.
- Added persistent long-only, single-currency cash/share paper accounts across
  eight currencies (CAD default) with native average-cost accounting, explicit
  fees, slippage, corporate actions, unitized external flows, P&L attribution,
  returns, and drawdown history—without implicit FX, borrowing, or broker
  routing.
- Supported declared manual scenarios and saved raw-price snapshots with exact
  source/instrument identity, event/availability/age bounds, immutable quote
  receipts, full native replay, and guards preventing adjusted prices from
  double-counting share actions.
- Enforced atomic revisions, idempotent mutations, a hash-chained event ledger,
  and native post-cost rebalance preview/commit with source and revision
  revalidation before commit.
- Added local account and model/data-health monitoring rules, periodic checks,
  persisted alerts separating acknowledgement from resolution, and frozen
  evaluation replay; automatic marks consumed newer saved snapshots only while
  the local worker remained active and initiated no provider requests or trades.
- Kept institutional multi-user deployment, derivative margin books, and live
  broker execution separate. See [PAPER_PORTFOLIOS.md](PAPER_PORTFOLIOS.md) and
  [VALIDATION.md](VALIDATION.md).

### Release 0.7: published grids, exact SARON history, and compact UI

- Shipped 51 numerical contracts (49 standalone C++ plus two pinned native HiGHS)
  and 96 individually validated source catalog entries.
- Added C++ `published_rates_curve` to retain full source grids without
  downsampling, performing continuous zero conversion, log-discount
  interpolation, bounded queries, and a declared frozen-curve roll while keeping
  loaded-curve acceptance distinct from par-quote fitting.
- Integrated free Eurex USD/EUR/GBP/JPY/CHF OIS curves, four exact EURIBOR
  projection curves, and separate Bank of England short and whole fitted SONIA
  OIS spot curves without silent segment stitching or benchmark substitution.
- Enforced same-currency source/role/date checks, receipt cutoffs, a default
  seven-day age limit, full source hashes, and archived native replay; published
  parents enabled valuation and zero-curve risk, while quote-refit risk still
  required calibrated market instruments.
- Imported exact SNB H0 SARON history at supplied precision (6,903 observations,
  1999-06-30 through 2026-11-13), documenting the 14 missing historical
  correction dates (later supplied in 0.11.1) and unresolved current SIX
  acquisition.
- Recorded the free-only curve check showing no verified usable free full
  CAD/AUD/NZD OIS curve at 0.7 (the public CAD CORRA model curve was later added
  in 0.11.2), noting that the December 2026 DTCC candidate audit lacked full
  maturities and conventions.
- Compacted dashboard navigation, source/setup tables, primary outputs, collapsed
  receipts, and bounded first/last-20 curve previews while preserving the 0.6
  archive intact. See [PUBLISHED_CURVES.md](PUBLISHED_CURVES.md),
  [OPEN_GAPS.md](OPEN_GAPS.md), and [VALIDATION.md](VALIDATION.md).

### Retained release 0.6: major currencies and Canadian rates

- Added explicit USD, CAD, EUR, GBP, JPY, CHF, AUD, and NZD currency profiles
  defining benchmarks, observation and coupon day counts, dated calendars, and
  research templates.
- Enforced dated trade currency and calibration currency/date/knowledge anchors,
  same-currency parent binding, foreign-index rejection, and exact fixing/tenor
  identities.
- Shipped versioned projected holiday calendars with sourced exceptions covering
  2018–2100 (through 2099 for JPY and 2052 for NZD) without inventing emergency
  closures or unpublished Matariki dates.
- Enabled CAD-first currency selection, supplied native quote calibration, dated
  valuation, and full quote-refit risk across UI, CLI, SDK, and API, alongside
  official fixing adapters and typed imports retaining receipt timestamps and
  exact precision.
- At release 0.6, the registry held 50 methods (including the four C++20 rates
  methods), required supplied non-USD forward quotes, and kept cross-currency
  swaps, FX conversion, collateral switching, and XVA separate. See
  [CURRENCY_RATES.md](CURRENCY_RATES.md), [RATES_WORKFLOW.md](RATES_WORKFLOW.md),
  and [VALIDATION.md](VALIDATION.md).

### Release 0.5: dated multicurve rates

- Introduced four standalone C++ methods: `overnight_coupon`, `multicurve_swap`,
  `multicurve_bootstrap`, and `multicurve_quote_risk`.
- Modeled USD fixed, term-floating, and compounded overnight instruments with
  explicit accrual/payment schedules, day counts, stubs, lookbacks, observation
  shifts, lockouts, payment lags, and availability gates for required past
  fixings.
- Supported OIS discount curves and ordered projection/basis groups with quote
  repricing gates, zero-curve sensitivities, and complete quote-bump refits that
  rebuild dependent curves while holding known fixings constant.
- Connected free Eris SOFR model quotes/cashflows/discounts and official NYFed
  fixings/index with snapshot and curve-epoch binding, receipt-time availability,
  archived replay, typed own term-fixing imports, and authorized custom REST
  sources with masked credentials across CLI, SDK, API, pipelines, and the
  **Rates** view (see [examples/multicurve_pipeline.json](../examples/multicurve_pipeline.json)).
- Recorded 50 numerical methods (48 standalone C++ and two pinned native HiGHS:
  `cvar_optimize`, `convex_calibrate`), 83 source definitions, 555 tests, 46,212
  independent checks, and 2,110 public rates checks with 35 exact replays;
  term/basis checks used synthetic targets while actual public-data acceptance
  covered SOFR OIS. See [MULTICURVE_RATES.md](MULTICURVE_RATES.md),
  [RATES_WORKFLOW.md](RATES_WORKFLOW.md), and
  [RATES_VALIDATION.md](RATES_VALIDATION.md).

### Release 0.4: controlled volatility surfaces

- Added C++ SSVI calibration and evaluation with algebraic static-arbitrage
  sufficient conditions and explicit variance-curve, wing, and extrapolation
  policies.
- Added native HiGHS calibration and C++ evaluation for flexible normalized-call
  grids enforcing global convexity, calendar ordering, explicit finite support,
  and atomic Greeks.
- Enforced frozen quote selection, training-only grid construction, strike and
  whole-expiry holdouts, separate acceptance gates, archived runtime/input
  replay, and approval scopes across CLI, SDK, API, pipelines, and UI.
- Verified fresh BTC and ETH observed-expiry fits at exact calibrated nodes while
  keeping failed whole-expiry interpolation fits explicitly rejected. See
  [SURFACE_VALIDATION.md](SURFACE_VALIDATION.md); static arbitrage control does
  not establish stochastic hedge dynamics or unseen-expiry prediction accuracy.

### Release 0.3: market checks and controlled research

- Added seven model contracts covering SABR and Heston calibration, signed
  general constrained allocation, native HiGHS CVaR, nested purged feature/ridge
  selection, participation-limited execution accounting, and supported-model
  portfolio revaluation.
- Implemented dated schedules, five day counts, and bounded official NYSE
  sessions independently checked against QuantLib, alongside current reference
  listing and typed fundamentals feeds.
- Introduced live API validation with immutable raw snapshots, quality
  diagnostics, and dated per-provider evidence keeping missing keys,
  entitlements, and provider errors explicit, plus Deribit-bound option
  calibration that blocks downstream pipelines on rejected fits.
- Added Docker-only isolated scripts using a pinned image with CPU, memory,
  process, output, and time bounds, no egress, read-only inputs, and zero host
  fallback; added durable SQLite jobs with future due times, bounded retries,
  renewable leases, retained attempts, and fenced late results.
- Verified CLI, dashboard, and fresh portable-release extraction checks while
  noting that lakehouse, general notebooks, geospatial/text/imagery processing,
  and distributed deployment remained future work at 0.3 (later addressed on the
  local workstation in v2.x; current model boundaries are in
  [MODEL_COVERAGE.md](MODEL_COVERAGE.md)).

### Release 0.2: research-depth expansion

- Expanded the C++ library across pricing, rates/credit, robust estimation,
  conditional risk, portfolio construction, time-series inference, validation,
  attribution, and execution research (see [MODEL_COVERAGE.md](MODEL_COVERAGE.md)).
- Added saved sequential model pipelines, nonconvergence gates, archived
  executable/model-contract replay, typed imports, publication/revision-safe
  historical reads, exact multi-asset alignment, diagnostics, explicit
  corporate-action wealth transforms, multi-asset simulation tracking cash/shares
  and publication-delayed targets, and purged CV fold index generation.
- Identified follow-on priorities (instrument/calendar data, arbitrage-controlled
  surfaces, convention-complete rates, broader portfolio/execution constraints,
  and automated nested protocols) that shaped subsequent releases, with
  historical security-master data later settled as an accepted scope boundary.

### Release 0.1: initial local research workbench

- Established the C++20 numerical engine with input validation and benchmark
  tests covering European options and Greeks, American/European binomial trees,
  seeded Monte Carlo with confidence intervals, implied-volatility inversion,
  historical tail/portfolio risk, constrained long-only allocation, lagged
  moving-average backtests with costs, single-factor regression, event studies,
  and rolling walk-forward selection with holdout and fold-boundary costs.
- Built the initial source catalog with integration states, entitlement
  declarations, masked terminal/GUI setup allowing providers to be skipped,
  immutable hashed raw/normalized snapshots preserving event, availability, and
  receipt timestamps (leaving unknown publication times unknown), and a local
  SQLite experiment registry recording full reproducibility receipts.
- Shipped the loopback-authenticated service with origin checks and Windows DPAPI
  credential encryption, terminal CLI/shell, web dashboard, and deferred SwiftUI
  iOS source pending macOS/Xcode build and device gates.

---

## External production deployment gate (outside local workstation scope)

Historical instrument data retains its tested, bounded free-feed workflow,
quarantine, and archived replay as accepted scope ([HISTORICAL_COVERAGE.md](HISTORICAL_COVERAGE.md)).

Full multi-user production hosting—covering external identity/MFA, tenant
isolation, TLS server deployment, scoped runtime secret injection, role-based
permissions, centralized observability, quotas, external operational alert
routing, load/security audits, and institutional runbooks—remains separate from
the local single-user Windows workstation. Neither the local paper-account
monitoring introduced in 0.8 nor the local desktop Listener daemon introduced in
v2.x implies external multi-user operational readiness, and live broker order
execution remains outside the research product.

## Reference discipline

Books stored under `books/` are user-supplied local references rather than
redistributable software assets. Platform documentation identifies model families
and explicit assumptions, but reference texts never substitute for independent
mathematical derivations, numerical benchmark suites, or formal review.
