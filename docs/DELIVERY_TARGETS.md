# QuantLab2 delivery targets

The [current limitations manual](manuals/LIMITATIONS.md) describes what is ready
to use now. Release sections and baseline package statuses below are historical
scope records, separate from the closed focused E1–E6 repair audit.

The fixed [delivery contract](DELIVERY_CONTRACT.md) defines completion against
the original plan and accepted exclusions. The release sections below are
historical evidence and do not add new mandatory scope.

The supplied architecture is the product specification. This document separates
implemented acceptance targets from later capabilities. A successful local build
does not establish readiness for institutional deployment.

Current scope decision, December 6, 2026: historical security/universe data is
an accepted reduced capability and has been removed from the open development
gaps. [Exact history limits](HISTORICAL_COVERAGE.md) and
[next open gap](OPEN_GAPS.md) define the current priorities. Data-level integrity
and unsupported-coverage checks remain active.

## Release 0.1: local research workbench

- Compile the numerical engine as C++20; every exposed quantitative calculation
  must execute that engine, with input validation and numerical benchmark tests.
- Price European options with Greeks, American/European binomial options, seeded
  Monte Carlo with confidence intervals, and invert implied volatility.
- Measure historical tail risk and portfolio risk; optimize constrained long-only
  allocations; run lagged moving-average backtests including trading costs;
  estimate a single-factor regression; aggregate event studies and run rolling
  walk-forward parameter selection with explicit holdout and fold-boundary costs.
- Register the plan's data sources with explicit integration states, provider
  documentation, credentials, entitlement declarations, and access limitations.
- Prompt for keys, including free-tier keys, in terminal and GUI setup. Allow
  skipping providers without claiming those providers are connected.
- Retain immutable, hashed raw responses and normalized records; retain event,
  availability, and receipt timestamps. Unknown publication times stay unknown.
- Persist experiment input/output, engine hash, data hash, parameters, assumptions,
  warnings, and reproducibility receipts in a local SQLite registry.
- Supply a terminal CLI and interactive research shell plus a usable dashboard.
- Supply a native SwiftUI iOS client using the same API. Build, signing, simulator,
  and physical-device acceptance require macOS/Xcode and are separate gates.
- Keep the service loopback-only by default, require client authentication, check
  browser origins, encrypt credentials with Windows DPAPI, and never print keys.
- Verify offline end-to-end flows and real public feeds where networking permits.

## Release 0.2: implemented research-depth expansion

The model library now exposes extended C++ pricing, rates/credit, robust estimation,
conditional risk, portfolio construction, time-series inference, validation,
attribution and execution research. See [MODEL_COVERAGE.md](MODEL_COVERAGE.md) for
the complete callable inventory and exact limits.

Implemented workflow controls include saved sequential model pipelines,
nonconvergence gates, archived executable/model-contract replay, typed data imports,
publication/revision-safe historical reads, exact multi-asset alignment, diagnostics,
and explicit corporate-action wealth transformations. Multi-asset simulation tracks
cash/shares and publication-delayed targets. Purged CV generates fold indices;
it does not automatically train arbitrary estimators within those folds.

The 0.2 review identified authoritative instrument/calendar data, calibrated
arbitrage-controlled volatility surfaces, convention-complete rates instruments,
broader portfolio/execution constraints, and automated nested research protocols.
Subsequent releases expanded these methods. Historical data is now an accepted
scope limitation rather than an open delivery requirement.

## Release 0.11: transaction-aware FX money P&L bridge

- 58 numerical contracts: 56 standalone C++ contracts plus two pinned native
  HiGHS contracts; the source catalog retains 96 individually scoped definitions.
- Paired committed paper endpoints, a complete verified revision path and native
  shadow replay for trades, funding, fees, dividends, interest, splits and marks.
- Reconciled reporting-currency start/end wealth, converted funding excluded
  from P&L, local/FX/interaction terms and signed local event categories.
- Existing free indicative Bank of Canada daily data, common observed dates on
  or before checkpoint UTC days, explicit carry lags/report-age limits and frozen
  raw-source/receipt lineage. Retrospective availability is not original vintage.
- Compact ledger/fixed-holding method choice, account/checkpoint totals, collapsed
  events and archived replay through the existing FX CLI/SDK/API/pipeline paths.
- Bounded to 20 accounts, 500 total stages and 20,000 total shadow events; one
  currency per paper account, eight supported reporting currencies and no orders.

Reporting-currency TWR, benchmark/regulatory attribution, intraday FX execution,
FX swaps/basis, collateral, XVA and multi-currency settlement remain separate.
Free full CAD/AUD/NZD OIS and current SARON coverage retain their existing limits.
[Workflow and examples](FX_LEDGER_ATTRIBUTION.md),
[actual-source validation](FX_LEDGER_VALIDATION.md).

## Release 0.10: multi-period planning and reviewed first-step execution

- 57 numerical contracts: 55 standalone C++ contracts plus two pinned native
  HiGHS contracts; 96 individually scoped source definitions remain.
- Deterministic certainty-equivalent planning for 1–12 ordered assets and 1–8
  dated intervals in one fractional long-only paper account, with nonnegative
  cash, proportional costs, explicit forecasts and no fixed fee.
- Fixed initial-NAV holding/turnover/linear limits, account-currency cash floors,
  known flow assumptions and interval cash returns. Withdrawals precede trades;
  forecasts and stage covariance penalties do not imply terminal variance or
  validated future returns.
- Immutable plan/source/forecast/paper lineage with financial/KKT acceptance,
  archived replay and rejected-plan execution gates. Only the first step has a
  separate frozen preview/commit, enforcing revision, quote age, same UTC day
  and bounded expiry. Future flows and orders are never scheduled.
- Compact Portfolio planner with basic mean/volatility and dated interval tables,
  optional advanced constraints, shared CLI/SDK/API and pipeline/job selection.

Stochastic scenario trees, contingent controls, integer/fixed-fee optimization,
multi-currency trade ledgers, derivative margin and live routing remain separate.
[Workflow and examples](PORTFOLIO_PLANNING.md), [current validation](VALIDATION.md).

## Release 0.9: spot-FX consolidation and fixed-holding attribution

- 56 numerical contracts: 54 standalone C++ contracts plus two pinned native
  HiGHS contracts; 96 individually scoped source definitions remain.
- Reporting-currency consolidation of existing frozen cash/share paper receipts,
  CAD default across eight currencies, with reconciled account/position/currency
  exposures and proportional FX sensitivities/hypothetical stresses.
- Seven free Bank of Canada daily FX series, explicit provider setup, selected or
  latest saved inputs, common-date/positive/ambiguity/age/knowledge-cutoff gates.
  Indicative observations remain distinct from executable prices and original
  historical publication vintages.
- Strict paired-receipt attribution: unchanged cash/quantities, only intervening
  marks, exact local-price/FX/interaction reconciliation and archived replay.
- Compact Currencies dashboard, CLI/SDK/authenticated API and pipeline selection,
  retaining paper/source lineage and immutable source/native dependencies.

The extension reads existing accounts and creates no FX trades or cash conversion.
FX forwards/basis, cross-currency swaps, derivative collateral, XVA and general
transaction-aware FX attribution remain outside this defined spot reporting scope.
[Workflow and examples](FX_PORTFOLIOS.md), [current validation](VALIDATION.md).

## Release 0.8: persistent paper accounts and local monitoring

- 54 numerical contracts: 52 standalone C++ contracts plus two pinned native
  HiGHS contracts; source catalog remains 96 individually scoped definitions.
- Persistent long-only, one-currency cash/share accounts across the eight
  supported currencies, with CAD defaults. Native average-cost accounting,
  explicit fees/slippage/actions, unitized cash flows, P&L attribution, returns
  and drawdown history. No implicit FX, borrowing or broker order route.
- Declared manual scenarios or saved raw-price snapshots, exact source and
  instrument identity, event/availability/age limits, immutable quote receipts
  and complete native replay. Adjusted data cannot double-count share actions.
- Atomic revisions, idempotent mutation requests and a hash-chained ledger.
  Native post-cost rebalance preview/commit retains prices, costs and account
  state and rechecks source/revision validity before applying events.
- Local account and model/data-health rules, periodic checks, persisted alerts,
  acknowledgement distinct from resolution and frozen evaluation replay.
  Automatic marks consume newer stored snapshots only; the local worker must
  remain active and creates no provider requests or trades.
- Dashboard forms and shared terminal/SDK/authenticated API flows. Current
  orange themes, sans-serif body/serif headings and custom scrollbars are included.

[Paper workflow and exact limits](PAPER_PORTFOLIOS.md),
[current validation](VALIDATION.md). Institutional multi-user/operational
deployment, derivative margin books and live broker execution remain separate.

## Release 0.7: published grids, exact SARON history and compact UI

- 51 numerical contracts: 49 standalone C++ contracts plus two pinned native
  HiGHS contracts; 96 source catalog entries with individual validation states.
- C++ `published_rates_curve` keeps complete source grids and performs continuous
  zero conversion, log-discount interpolation, bounded queries and a declared
  frozen-curve roll. Loaded-curve acceptance is distinct from market-par fitting.
- Free Eurex USD/EUR/GBP/JPY/CHF OIS outputs and four exact EURIBOR projection
  identities; separate BoE short/whole fitted SONIA OIS spot curves. No silent
  segment stitching, benchmark substitution or dense-grid downsampling.
- Same-currency source/role/date checks, actual receipt cutoffs, default seven-day
  source-age limit, full source hashes and archived native replay. Published
  parents permit valuation/zero-curve risk; quote-refit risk requires instruments.
- Exact SNB H0 SARON history at supplied precision: 6,903 received observations,
  1999-06-30–2026-11-13. Current completeness is not achieved: 14 known correction
  dates are missing and current SIX acquisition remains research.
- Free-only coverage decision: no paid or trial feed used. No verified usable
  free complete CAD/AUD/NZD OIS publication found; the actual DTCC candidate
  audit does not establish full curves or all required conventions.
- Compact dashboard navigation, table-based sources/setup, primary results,
  collapsed assumptions/receipts and bounded first/last-20 curve previews.
- The earlier 0.6 bundle and its checksums/validation records remain intact.

[Published curve sources and limits](PUBLISHED_CURVES.md),
[current gaps](OPEN_GAPS.md) and [validation evidence](VALIDATION.md) define the
actual release scope. Eris access continuity requires separate transport
validation; see the source guide. No new regression or independent-check total
is inferred here.

## Retained release 0.6: major currencies and Canadian rates

- USD, CAD, EUR, GBP, JPY, CHF, AUD and NZD profiles with explicit benchmark,
  observation/coupon day counts, dated calendars and research-template defaults.
- Dated trade currency and supplied calibration currency/date/knowledge anchors;
  same-currency parent binding, recognizable foreign-index rejection and exact
  fixing/tenor identity controls.
- Versioned projected calendars with sourced exceptions. Coverage is 2018–2100,
  except JPY through 2099 and NZD through 2052. No future emergency closure or
  unpublished Matariki date is invented.
- CAD-first dashboard currency selection, supplied native quote calibration,
  dated valuation and full quote-refit risk, with shared terminal/SDK/API support.
- Official fixing adapters and typed provider imports, retaining observed receipt
  times and numeric precision. The provider report records actual live fetches;
  official historic fixings do not constitute a full forward curve.

At the 0.6 release, the four rates methods were C++20 and the numerical registry
contained 50 methods. That release required supplied non-USD forward quotes;
examples and numerical calibration targets remain explicitly hypothetical.
Cross-currency swaps, FX conversion, collateral switching and XVA remain separate
capabilities. See [currencies and CAD](CURRENCY_RATES.md),
[workflow](RATES_WORKFLOW.md) and [current evidence](VALIDATION.md).

## Release 0.5: dated multicurve rates

- Four standalone C++ methods: `overnight_coupon`, `multicurve_swap`,
  `multicurve_bootstrap` and `multicurve_quote_risk`.
- Defined USD fixed, term-floating and compounded overnight instruments with
  explicit accrual/payment dates, day counts, stubs, lookback, observation shift,
  lockout and payment lag. Required past fixings must be available at valuation.
- OIS discount curves and ordered projection/basis groups with quote repricing
  gates; separate zero-curve sensitivities and complete quote-bump refits that
  rebuild dependent curves while preserving known fixings.
- Free Eris SOFR model quotes/cashflows/discounts and official NYFed fixings/index;
  exact snapshot and curve-epoch binding, conservative receipt-time availability
  and archived executable/adapter replay.
- Typed own term-fixing imports with declared index/tenor/source/availability
  semantics; authorized custom REST sources with masked credential setup.
- Shared CLI, SDK, authenticated API, pipelines and **Rates**
  dashboard. The [example pipeline](../examples/multicurve_pipeline.json) is a
  hypothetical calibration/valuation/risk workflow.

The 0.5 registry recorded 50 numerical methods: 48 standalone C++ methods and two
pinned native HiGHS methods (`cvar_optimize`, `convex_calibrate`), with 83 source
definitions. The release records 555 tests, 46,212 independent checks and 2,110
public rates checks with 35 exact experiment replays. Independent term/basis
comparisons are synthetic; actual rates acceptance validates SOFR OIS. Further
legal conventions, cross-currency instruments, XVA and external deployment
approval remain separate boundaries. See [contracts](MULTICURVE_RATES.md),
[workflow](RATES_WORKFLOW.md) and [rates evidence](RATES_VALIDATION.md).

## Release 0.4: controlled volatility surfaces

- C++ SSVI calibration/evaluation with algebraic static-arbitrage sufficient
  conditions and explicit variance-curve/wing/extrapolation policies.
- Native HiGHS flexible call-grid calibration and C++ evaluation with globally
  convex, calendar-ordered calls, explicit finite support and atomic Greeks.
- Frozen quote selection, training-only structure, strike/whole-expiry holdouts,
  separate acceptance gates, archived runtime/input replay and approval scopes.
- Terminal, SDK, authenticated API, pipelines and a dedicated dashboard workbench.
  Fresh BTC/ETH observed-expiry fits pass; failed interpolation validation remains
  rejected. Approved observed-expiry pricing is limited to exact calibrated nodes.

See [surface validation](SURFACE_VALIDATION.md) for actual accepted/rejected fits.
Static model validity does not establish stochastic hedge dynamics or predictive
accuracy at an unseen expiry.

## Release 0.3: implemented market checks and controlled research

- Seven additional model contracts: SABR/Heston calibration; signed general
  constrained allocation; native HiGHS CVaR; nested purged feature/ridge selection;
  participation-limited execution accounting; supported-model portfolio revaluation.
- Dated schedules, five day counts and bounded official NYSE sessions, independently
  compared against QuantLib; current reference/listing and typed fundamentals feeds.
- Real API validation with immutable raw snapshots, quality diagnostics and dated
  per-provider evidence. Keys, missing entitlements and provider errors stay explicit.
- API/CLI/dashboard calibration from stored Deribit snapshots, retaining quote
  selection, holdouts, source hash and engine identity. Rejected fits block pipelines.
- Docker-only scripts with pinned image, CPU/memory/process/output/time limits,
  no egress, read-only inputs and actual isolation tests. There is no host fallback.
- Durable jobs, future due times, bounded retries, renewable leases, independently
  retained attempts and fenced late results; bounded metadata-only polling.
- CLI and dashboard flows checked against real local state, plus fresh extraction
  and exact artifact verification for the portable release.

SQL/columnar lakehouse, general notebooks, geospatial/text/imagery feature processing
and distributed deployment remain
future architecture work. Current release boundaries are in [MODEL_COVERAGE.md](MODEL_COVERAGE.md).

## Release 1.0: production deployment gate

Historical instrument data has a tested, bounded free-feed workflow, quarantine
and archived replay. Its reduced coverage is accepted product scope;
[the capability limits](HISTORICAL_COVERAGE.md) remain visible to researchers.

External authentication/MFA, tenant isolation, TLS deployment, scoped runtime
secret injection, role-based permissions, backups and restore drills, observability,
quotas, operational alert delivery, load/security review, and operational runbooks.
The local cash/share paper accounts and health monitoring in 0.8 do not imply
these externally deployed multi-user operations are complete.
Live trading remains outside the initial research product.

## Reference discipline

Books under `books/` are local user-supplied references, not redistributable software
assets. The core documentation identifies assumptions and model families. These
references do not replace independent derivations, benchmark tests, or review.
